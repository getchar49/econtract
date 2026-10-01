import logging

from langchain.tools import ToolRuntime, tool
from langgraph.typing import ContextT

from deerflow.agents.thread_state import ThreadState
from deerflow.knowledge import rag_engine

logger = logging.getLogger(__name__)


@tool("bot_query")
async def bot_query_tool(question: str, runtime: ToolRuntime[ContextT, ThreadState]) -> str:
    """Query the designated bot's knowledge base for an answer to the given question.
    
    This tool should ALWAYS be used first when the user asks a question about specific 
    knowledge, data, or domain information. You must use this tool before relying on your
    internal knowledge or using a web search tool.
    
    Args:
        question: The actual question you want to query the bot for.
    """
    # get bot_id from runtime
    bot_id = runtime.config.get("configurable", {}).get("bot_id", None)
    if not bot_id:
        raise ValueError("Bot ID is required")

    context_length = runtime.config.get("configurable", {}).get("context_length", 4000)
    
    result_retrieve = await rag_engine(bot_id=bot_id, query=question, context_length=context_length)

    return result_retrieve

