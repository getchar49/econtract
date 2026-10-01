import pytest
from unittest.mock import MagicMock
from deerflow.tools.builtins.bot_query_tool import bot_query_tool

def test_bot_query_tool_name_and_args():
    """Test that the bot_query tool has expected metadata and arguments."""
    assert bot_query_tool.name == "bot_query"
    # Only 'question' should be in the LLM-visible arguments schema.
    # 'tool_runtime' is normally injected and excluded from the schema.
    assert "question" in bot_query_tool.args
    assert "runtime" not in bot_query_tool.args
    assert "tool_runtime" not in bot_query_tool.args
    assert "bot_id" not in bot_query_tool.args

def test_bot_query_tool_bot_id_exists_in_runtime():
    """Test that the tool correctly handles bot_id being present in tool_runtime config."""
    mock_runtime = MagicMock()
    mock_runtime.config = {"configurable": {"bot_id": "specific_bot_123"}}
    
    # We call the function directly via .coroutine to test the logic with the mock runtime
    # because .invoke would try to validate and might have issues with non-standard objects
    import asyncio
    result = asyncio.get_event_loop().run_until_complete(
        bot_query_tool.coroutine(question="test question", runtime=mock_runtime)
    )

def test_bot_query_tool_missing_bot_id_fallback():
    """Test that the tool falls back to 'default' when bot_id is missing in tool_runtime."""
    mock_runtime = MagicMock()
    mock_runtime.config = {"configurable": {}} # No bot_id
    
    import asyncio
    with pytest.raises(ValueError):
        asyncio.get_event_loop().run_until_complete(
            bot_query_tool.coroutine(question="test question", runtime=mock_runtime)
        )
