"""Tests for tool routing, prompt injection integrity, and configuration loading.

These tests verify:
1. Base prompt template is NOT modified — knowledge_query_section is injected dynamically
2. Tool prioritization: bot_query is always mentioned first, web_search as fallback
3. web_search_enabled=False removes web_search instructions from prompt
4. Configuration flags flow correctly from configurable context
5. _build_knowledge_query_section produces correct output for each flag combination
"""

from __future__ import annotations

import re

import pytest

from deerflow.agents.lead_agent import prompt as prompt_module
from deerflow.agents.lead_agent.prompt import (
    SYSTEM_PROMPT_TEMPLATE,
    _build_knowledge_query_section,
    apply_prompt_template,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _stub_prompt_dependencies(monkeypatch):
    """Stub out all external dependencies so apply_prompt_template runs in isolation."""
    monkeypatch.setattr(prompt_module, "_get_memory_context", lambda agent_name=None: "")
    monkeypatch.setattr(prompt_module, "get_skills_prompt_section", lambda available_skills=None: "")
    monkeypatch.setattr(prompt_module, "get_deferred_tools_prompt_section", lambda: "")
    monkeypatch.setattr(prompt_module, "_build_acp_section", lambda: "")
    monkeypatch.setattr(prompt_module, "get_agent_soul", lambda agent_name: "")
    monkeypatch.setattr(prompt_module, "load_skills", lambda enabled_only=True: [])


# ---------------------------------------------------------------------------
# 1. Base Prompt Integrity
# ---------------------------------------------------------------------------


class TestBasePromptIntegrity:
    """Ensure the base SYSTEM_PROMPT_TEMPLATE is never modified."""

    def test_template_contains_knowledge_query_placeholder(self):
        """The base template must have {knowledge_query_section} placeholder."""
        assert "{knowledge_query_section}" in SYSTEM_PROMPT_TEMPLATE

    def test_template_does_not_contain_hardcoded_knowledge_query(self):
        """The base template must NOT contain the old hardcoded <knowledge_query_workflow> block."""
        assert "<knowledge_query_workflow>" not in SYSTEM_PROMPT_TEMPLATE
        assert "ALWAYS use the `bot_query` tool FIRST" not in SYSTEM_PROMPT_TEMPLATE

    def test_template_preserves_all_other_placeholders(self):
        """All expected placeholders must still exist in the base template."""
        expected_placeholders = [
            "{agent_name}",
            "{soul}",
            "{memory_context}",
            "{skills_section}",
            "{deferred_tools_section}",
            "{subagent_section}",
            "{subagent_reminder}",
            "{subagent_thinking}",
            "{acp_section}",
            "{knowledge_query_section}",
        ]
        for placeholder in expected_placeholders:
            assert placeholder in SYSTEM_PROMPT_TEMPLATE, f"Missing placeholder: {placeholder}"

    def test_template_preserves_role_section(self):
        """The <role> XML section must remain intact."""
        assert "<role>" in SYSTEM_PROMPT_TEMPLATE
        assert "</role>" in SYSTEM_PROMPT_TEMPLATE

    def test_template_preserves_clarification_system(self):
        """The <clarification_system> section must remain intact."""
        assert "<clarification_system>" in SYSTEM_PROMPT_TEMPLATE
        assert "</clarification_system>" in SYSTEM_PROMPT_TEMPLATE

    def test_template_preserves_citations_section(self):
        """The <citations> section must remain intact."""
        assert "<citations>" in SYSTEM_PROMPT_TEMPLATE
        assert "</citations>" in SYSTEM_PROMPT_TEMPLATE


# ---------------------------------------------------------------------------
# 2. _build_knowledge_query_section
# ---------------------------------------------------------------------------


class TestBuildKnowledgeQuerySection:
    """Test the dynamic knowledge query section builder."""

    def test_web_search_enabled_includes_bot_query_first(self):
        """When web_search is enabled, bot_query must be prioritized first."""
        section = _build_knowledge_query_section(web_search_enabled=True)
        assert "ALWAYS use the `bot_query` tool FIRST" in section

    def test_web_search_enabled_includes_web_search_fallback(self):
        """When web_search is enabled, web_search is available as fallback."""
        section = _build_knowledge_query_section(web_search_enabled=True)
        assert "web_search" in section
        assert "NEVER answer directly or use `web_search` before querying `bot_query`" in section

    def test_web_search_enabled_wraps_in_xml(self):
        """Section must be wrapped in <knowledge_query_workflow> tags."""
        section = _build_knowledge_query_section(web_search_enabled=True)
        assert "<knowledge_query_workflow>" in section
        assert "</knowledge_query_workflow>" in section

    def test_web_search_disabled_includes_bot_query_first(self):
        """When web_search is disabled, bot_query must still be prioritized first."""
        section = _build_knowledge_query_section(web_search_enabled=False)
        assert "ALWAYS use the `bot_query` tool FIRST" in section

    def test_web_search_disabled_blocks_web_search(self):
        """When web_search is disabled, it must explicitly say web_search is DISABLED."""
        section = _build_knowledge_query_section(web_search_enabled=False)
        assert "DISABLED" in section
        assert "Do NOT attempt to use `web_search`" in section

    def test_web_search_disabled_no_web_search_fallback(self):
        """When web_search is disabled, there must be no instruction to fall back to web_search."""
        section = _build_knowledge_query_section(web_search_enabled=False)
        assert "are you allowed to use `web_search`" not in section

    def test_default_is_web_search_enabled(self):
        """Default call should produce web_search-enabled section."""
        section = _build_knowledge_query_section()
        assert "NEVER answer directly or use `web_search` before querying `bot_query`" in section

    def test_bot_query_always_step_one(self):
        """In both modes, bot_query must be step 1."""
        for enabled in [True, False]:
            section = _build_knowledge_query_section(web_search_enabled=enabled)
            # Find "1." and ensure bot_query is on the same line
            lines = section.split("\n")
            step_one_lines = [l for l in lines if l.strip().startswith("1.")]
            assert len(step_one_lines) == 1
            assert "bot_query" in step_one_lines[0]


# ---------------------------------------------------------------------------
# 3. apply_prompt_template Integration
# ---------------------------------------------------------------------------


class TestApplyPromptTemplate:
    """Test that apply_prompt_template correctly injects the knowledge query section."""

    def test_web_search_enabled_prompt_contains_fallback(self, monkeypatch):
        """Full prompt with web_search_enabled=True includes web_search fallback."""
        _stub_prompt_dependencies(monkeypatch)
        prompt = apply_prompt_template(web_search_enabled=True)
        assert "NEVER answer directly or use `web_search` before querying `bot_query`" in prompt

    def test_web_search_disabled_prompt_blocks_web_search(self, monkeypatch):
        """Full prompt with web_search_enabled=False blocks web_search."""
        _stub_prompt_dependencies(monkeypatch)
        prompt = apply_prompt_template(web_search_enabled=False)
        assert "DISABLED" in prompt
        assert "Do NOT attempt to use `web_search`" in prompt

    def test_default_web_search_enabled(self, monkeypatch):
        """Default apply_prompt_template should have web_search enabled."""
        _stub_prompt_dependencies(monkeypatch)
        prompt = apply_prompt_template()
        assert "NEVER answer directly or use `web_search` before querying `bot_query`" in prompt

    def test_prompt_always_has_knowledge_query_workflow(self, monkeypatch):
        """The generated prompt must always contain the knowledge_query_workflow section."""
        _stub_prompt_dependencies(monkeypatch)
        for enabled in [True, False]:
            prompt = apply_prompt_template(web_search_enabled=enabled)
            assert "<knowledge_query_workflow>" in prompt
            assert "</knowledge_query_workflow>" in prompt

    def test_prompt_contains_current_date(self, monkeypatch):
        """The generated prompt must have a <current_date> section."""
        _stub_prompt_dependencies(monkeypatch)
        prompt = apply_prompt_template()
        assert "<current_date>" in prompt

    def test_prompt_contains_role_section(self, monkeypatch):
        """The generated prompt must have the <role> section."""
        _stub_prompt_dependencies(monkeypatch)
        prompt = apply_prompt_template()
        assert "<role>" in prompt

    def test_prompt_no_unresolved_placeholders(self, monkeypatch):
        """The generated prompt must not have any unresolved {placeholder} strings."""
        _stub_prompt_dependencies(monkeypatch)
        prompt = apply_prompt_template()
        # Find any remaining {word} patterns that look like placeholders
        # Exclude things inside code blocks (```...```) which may contain {braces}
        unresolved = re.findall(r"\{[a-z_]+\}", prompt)
        # Filter out known safe patterns (e.g., JSON examples in code blocks)
        safe_patterns = {"{title, url, snippet}"}
        unresolved = [p for p in unresolved if p not in safe_patterns]
        assert len(unresolved) == 0, f"Unresolved placeholders found: {unresolved}"


# ---------------------------------------------------------------------------
# 4. Agent Configuration Flow
# ---------------------------------------------------------------------------


class TestAgentConfigurationFlow:
    """Test that web_search_enabled flows from configurable context to agent."""

    def test_make_lead_agent_passes_web_search_enabled(self, monkeypatch):
        """web_search_enabled from cfg should be passed to apply_prompt_template."""
        from deerflow.agents.lead_agent import agent as lead_agent_module
        from deerflow.config.model_config import ModelConfig
        from deerflow.config.sandbox_config import SandboxConfig
        from deerflow.config.app_config import AppConfig

        model = ModelConfig(
            name="test-model",
            display_name="Test Model",
            description=None,
            use="langchain_openai:ChatOpenAI",
            model="test-model",
            supports_thinking=False,
            supports_vision=False,
        )
        app_config = AppConfig(
            models=[model],
            sandbox=SandboxConfig(use="deerflow.sandbox.local:LocalSandboxProvider"),
        )

        monkeypatch.setattr(lead_agent_module, "get_app_config", lambda: app_config)

        import deerflow.tools as tools_module
        monkeypatch.setattr(tools_module, "get_available_tools", lambda **kwargs: [])
        monkeypatch.setattr(lead_agent_module, "_build_middlewares", lambda config, model_name, agent_name=None: [])

        captured = {}

        def _fake_create_chat_model(*, name, thinking_enabled, reasoning_effort=None):
            return object()

        monkeypatch.setattr(lead_agent_module, "create_chat_model", _fake_create_chat_model)

        original_apply = apply_prompt_template

        def _spy_apply_prompt_template(**kwargs):
            captured.update(kwargs)
            _stub_prompt_dependencies(monkeypatch)
            return original_apply(**kwargs)

        monkeypatch.setattr(lead_agent_module, "apply_prompt_template", lambda **kwargs: (_spy_apply_prompt_template(**kwargs)))
        monkeypatch.setattr(lead_agent_module, "create_agent", lambda **kwargs: kwargs)

        # Test with web_search_enabled=False
        lead_agent_module.make_lead_agent({
            "configurable": {
                "model_name": "test-model",
                "thinking_enabled": False,
                "is_plan_mode": False,
                "subagent_enabled": False,
                "web_search_enabled": False,
            }
        })

        assert captured.get("web_search_enabled") is False

    def test_make_lead_agent_defaults_web_search_enabled_true(self, monkeypatch):
        """When web_search_enabled is not in cfg, it should default to True."""
        from deerflow.agents.lead_agent import agent as lead_agent_module
        from deerflow.config.model_config import ModelConfig
        from deerflow.config.sandbox_config import SandboxConfig
        from deerflow.config.app_config import AppConfig

        model = ModelConfig(
            name="test-model",
            display_name="Test Model",
            description=None,
            use="langchain_openai:ChatOpenAI",
            model="test-model",
            supports_thinking=False,
            supports_vision=False,
        )
        app_config = AppConfig(
            models=[model],
            sandbox=SandboxConfig(use="deerflow.sandbox.local:LocalSandboxProvider"),
        )

        monkeypatch.setattr(lead_agent_module, "get_app_config", lambda: app_config)

        import deerflow.tools as tools_module
        monkeypatch.setattr(tools_module, "get_available_tools", lambda **kwargs: [])
        monkeypatch.setattr(lead_agent_module, "_build_middlewares", lambda config, model_name, agent_name=None: [])

        captured = {}

        def _fake_create_chat_model(*, name, thinking_enabled, reasoning_effort=None):
            return object()

        monkeypatch.setattr(lead_agent_module, "create_chat_model", _fake_create_chat_model)

        original_apply = apply_prompt_template

        def _spy_apply_prompt_template(**kwargs):
            captured.update(kwargs)
            _stub_prompt_dependencies(monkeypatch)
            return original_apply(**kwargs)

        monkeypatch.setattr(lead_agent_module, "apply_prompt_template", lambda **kwargs: (_spy_apply_prompt_template(**kwargs)))
        monkeypatch.setattr(lead_agent_module, "create_agent", lambda **kwargs: kwargs)

        # Test without web_search_enabled in configurable
        lead_agent_module.make_lead_agent({
            "configurable": {
                "model_name": "test-model",
                "thinking_enabled": False,
                "is_plan_mode": False,
                "subagent_enabled": False,
                # web_search_enabled not specified — should default to True
            }
        })

        assert captured.get("web_search_enabled") is True
