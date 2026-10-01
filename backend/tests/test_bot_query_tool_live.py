"""
Integration tests for bot_query_tool with a real bot_id.

These tests hit live databases (Postgres, MariaDB, Weaviate) and require:
  - The .env file configured with valid connection strings
  - The databases to be reachable from the test runner

Run with:
    cd backend && uv run pytest tests/test_bot_query_tool_live.py -v -s

Use the -s flag to see logging output for debugging.
"""

import logging
import pytest
from unittest.mock import MagicMock

from deerflow.knowledge import rag_engine
from deerflow.tools.builtins.bot_query_tool import bot_query_tool

logger = logging.getLogger(__name__)

# ──────── Constants ────────
BOT_ID = "e3bfcf40-a048-492d-89c3-46c9d661f212"


# ──────── Helpers ────────

def _make_tool_runtime(bot_id: str, context_length: int = 4000) -> MagicMock:
    """Build a mock ToolRuntime with the given bot_id in its configurable dict.

    The mock mimics the ToolRuntime interface that bot_query_tool expects:
      - runtime.config["configurable"]["bot_id"]
      - runtime.config["configurable"]["context_length"]
    """
    runtime = MagicMock()
    runtime.config = {
        "configurable": {
            "bot_id": bot_id,
            "context_length": context_length,
        }
    }
    return runtime


# ──────── Tests: rag_engine directly ────────

@pytest.mark.asyncio(loop_scope="session")
class TestRagEngineLive:
    """Test rag_engine directly against the live databases."""

    async def test_rag_engine_returns_non_empty(self):
        """rag_engine should return a non-empty context string for a known bot."""
        result = await rag_engine(bot_id=BOT_ID, query="Điều 1 quy định gì?")

        logger.info(f"rag_engine result (first 500 chars):\n{result[:500]}")

        assert result is not None
        assert isinstance(result, str)
        assert len(result) > 0
        assert result != "Don't have information about this bot."

    async def test_rag_engine_with_custom_context_length(self):
        """rag_engine should respect a shorter context_length."""
        result = await rag_engine(
            bot_id=BOT_ID,
            query="Điều 1 quy định gì?",
            context_length=1000,
        )

        logger.info(f"rag_engine result (context_length=1000, first 300 chars):\n{result[:300]}")

        assert result is not None
        assert isinstance(result, str)
        assert len(result) > 0

    async def test_rag_engine_invalid_bot_returns_message(self):
        """rag_engine should return a friendly message for an unknown bot_id."""
        result = await rag_engine(
            bot_id="00000000-0000-0000-0000-000000000000",
            query="Hello?",
        )

        assert result == "Don't have information about this bot."


# ──────── Tests: bot_query_tool end-to-end ────────
#
# NOTE: bot_query_tool uses `runtime: ToolRuntime` which is a
# _DirectlyInjectedToolArg. This arg is auto-injected by LangGraph's
# ToolNode during graph execution, but it shows up as a *required* field
# in the Pydantic schema when calling .ainvoke() directly.
#
# To test the tool outside a full LangGraph, we call the underlying
# coroutine (bot_query_tool.coroutine) directly with a mock runtime.

@pytest.mark.asyncio(loop_scope="class")
class TestBotQueryToolLive:
    """Test bot_query_tool end-to-end with a mock ToolRuntime."""

    async def test_bot_query_tool_returns_context(self):
        """The tool should return real context from the knowledge base."""
        runtime = _make_tool_runtime(BOT_ID)

        # Call the underlying coroutine directly to bypass LangChain's
        # Pydantic schema validation that requires injected `runtime` in input.
        result = await bot_query_tool.coroutine(
            question="Điều 1 quy định gì?",
            runtime=runtime,
        )

        logger.info(f"bot_query_tool result (first 500 chars):\n{str(result)[:500]}")

        assert result is not None
        assert isinstance(result, str)
        assert len(result) > 0

    async def test_bot_query_tool_different_question(self):
        """The tool should handle different questions."""
        runtime = _make_tool_runtime(BOT_ID)

        result = await bot_query_tool.coroutine(
            question="Nội dung chính là gì?",
            runtime=runtime,
        )

        logger.info(f"bot_query_tool result (first 500 chars):\n{str(result)[:500]}")

        assert result is not None
        assert isinstance(result, str)
        assert len(result) > 0

    async def test_bot_query_tool_missing_bot_id_raises(self):
        """The tool should raise ValueError when bot_id is missing."""
        mock_rt = MagicMock()
        mock_rt.config = {"configurable": {}}

        with pytest.raises(ValueError, match="Bot ID is required"):
            await bot_query_tool.coroutine(
                question="test",
                runtime=mock_rt,
            )
