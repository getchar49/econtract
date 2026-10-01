"""Enterprise Streaming Chat Function.

This module provides a direct functional interface to the DeerFlow chat agent,
bypassing the FastAPI web layer. It handles SSE-like event streaming as 
Python dictionaries.

Architecture
------------
- chat_stream_fn(body) — Async generator yielding agent events.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncGenerator
from typing import Any
import requests
import html

from pydantic import BaseModel, Field

# Setup basic logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    """Request parameters for the chat agent."""

    message: str = Field(..., min_length=1, description="Current user message to send to the agent")
    bot_id: str = Field(..., min_length=1, description="ID of the bot to use for the chat")
    web_search_enabled: bool = Field(default=False, description="Enable web search")
    message_id: str = Field(default=None, min_length=1, description="ID of the message")
    answer_id: str = Field(default=None, min_length=1, description="ID of the answer")
    thread_id: str = Field(
        description="Conversation thread ID for multi-turn context. Auto-generated if omitted.",
    )
    unit_invoices: str | None = Field(default=None, description="Unit invoices of the company")
    mst: str | None = Field(default=None, description="Mst of the company")
    token_authorization: str | None = Field(default=None, description="Token authorization")
    # ---- per-request agent overrides ----
    thinking_enabled: bool | None = Field(default=False, description="Enable extended model thinking")
    plan_mode: bool | None = Field(default=True, description="Enable TodoList / plan-mode middleware")
    subagent_enabled: bool | None = Field(default=False, description="Enable subagent delegation")
    recursion_limit: int = Field(default=100, ge=1, le=500, description="LangGraph recursion limit")
    agent_name: str | None = Field(default=None, description="Named agent to use")


# ---------------------------------------------------------------------------
# Agent helpers
# ---------------------------------------------------------------------------

def _build_runnable_config(
    thread_id: str,
    *,
    model_name: str | None = None,
    thinking_enabled: bool = True,
    plan_mode: bool = False,
    subagent_enabled: bool = False,
    recursion_limit: int = 100,
    bot_id: str = "",
    web_search_enabled: bool = True,
    agent_name: str | None = None,
    unit_invoices: str | None = None,
    mst: str | None = None,
    token_authorization: str | None = None,
) -> dict:
    """Build a RunnableConfig dict suitable for agent invocation."""
    from langchain_core.runnables import RunnableConfig

    configurable: dict[str, Any] = {
        "thread_id": thread_id,
        "model_name": model_name,
        "thinking_enabled": thinking_enabled,
        "is_plan_mode": plan_mode,
        "subagent_enabled": subagent_enabled,
        "bot_id": bot_id,
        "web_search_enabled": web_search_enabled,
        "unit_invoices": unit_invoices,
        "mst": mst,
        "token_authorization": token_authorization,
    }
    if agent_name is not None:
        configurable["agent_name"] = agent_name

    return RunnableConfig(
        configurable=configurable,
        recursion_limit=recursion_limit,
    )


def _extract_text(content: Any) -> str:
    """Extract plain text from LangChain message content."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        pieces: list[str] = []
        for block in content:
            if isinstance(block, str):
                pieces.append(block)
            elif isinstance(block, dict):
                text_val = block.get("text")
                if isinstance(text_val, str):
                    pieces.append(text_val)
        return "\n".join(pieces) if pieces else ""
    return str(content)


def _iter_new_messages(
    messages: list,
    seen_ids: set[str],
    cumulative_usage: dict[str, int],
) -> Any:
    """Yield (event_type, payload) tuples for messages not yet seen."""
    from langchain_core.messages import AIMessage, ToolMessage

    for msg in messages:
        msg_id = getattr(msg, "id", None)
        if msg_id and msg_id in seen_ids:
            continue
        if msg_id:
            seen_ids.add(msg_id)

        if isinstance(msg, AIMessage):
            usage = getattr(msg, "usage_metadata", None)
            if usage:
                cumulative_usage["input_tokens"] += usage.get("input_tokens", 0) or 0
                cumulative_usage["output_tokens"] += usage.get("output_tokens", 0) or 0
                cumulative_usage["total_tokens"] += usage.get("total_tokens", 0) or 0

            if msg.tool_calls:
                yield "tool_call", {
                    "type": "ai",
                    "content": "",
                    "id": msg_id,
                    "tool_calls": [
                        {"name": tc["name"], "args": tc["args"], "id": tc.get("id")}
                        for tc in msg.tool_calls
                    ],
                }

            text = _extract_text(msg.content)
            if text:
                event_data: dict[str, Any] = {"type": "ai", "content": text, "id": msg_id}
                if usage:
                    event_data["usage_metadata"] = {
                        "input_tokens": usage.get("input_tokens", 0) or 0,
                        "output_tokens": usage.get("output_tokens", 0) or 0,
                        "total_tokens": usage.get("total_tokens", 0) or 0,
                    }
                yield "message_ai", event_data

        elif isinstance(msg, ToolMessage):
            yield "message_tool", {
                "type": "tool",
                "content": _extract_text(msg.content),
                "name": getattr(msg, "name", None),
                "tool_call_id": getattr(msg, "tool_call_id", None),
                "id": msg_id,
            }


async def _run_agent_stream(
    message: str,
    config: dict,
    thread_id: str,
):
    """Core generator that drives the agent stream."""
    from langchain_core.messages import HumanMessage
    from deerflow.agents.lead_agent.agent import make_lead_agent
    from deerflow.agents.checkpointer import make_checkpointer

    # Đảm bảo thread_id nằm đúng cấu trúc mà checkpointer yêu cầu
    if "configurable" not in config:
        config["configurable"] = {}
    config["configurable"]["thread_id"] = thread_id

    config["run_name"] = "invoice"

    async with make_checkpointer() as checkpointer: 
        compiled_agent = make_lead_agent(config)
        agent = compiled_agent.builder.compile(checkpointer=checkpointer)

        state: dict[str, Any] = {"messages": [HumanMessage(content=message)]}
        bot_id = config["configurable"].get("bot_id", "default")
        context: dict[str, Any] = {"thread_id": thread_id, "bot_id": bot_id}

        seen_ids: set[str] = set()

        # Giờ đây aget_state sẽ thực sự truy vấn vào Database nhờ checkpointer
        try:
            current_state = await agent.aget_state(config)
            if current_state and current_state.values and "messages" in current_state.values:
                for msg in current_state.values["messages"]:
                    msg_id = getattr(msg, "id", None)
                    if msg_id:
                        seen_ids.add(msg_id)
        except Exception as e:
            logger.debug("Could not get initial state: %s", e)

        cumulative_usage: dict[str, int] = {
            "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
        }

        # Chạy stream
        async for chunk in agent.astream(state, config=config, context=context, stream_mode="values"):
            messages = chunk.get("messages", [])
            for evt_type, payload in _iter_new_messages(messages, seen_ids, cumulative_usage):
                yield evt_type, payload

            yield "values", {
                "title": chunk.get("title"),
                "artifacts": chunk.get("artifacts", []),
            }

        yield "end", {"usage": cumulative_usage}


# ---------------------------------------------------------------------------
# Public Functional Interface
# ---------------------------------------------------------------------------

async def chat_stream_fn(body: ChatRequest | dict) -> AsyncGenerator[dict[str, Any], None]:
    """
    Direct function to stream chat events.
    
    Args:
        body: ChatRequest object or dict containing the request parameters.
        
    Yields:
        Dictionaries representing chat events (message, tool_call, values, end, error).
    """
    # Convert dict to ChatRequest if needed
    from deerflow.config.app_config import get_app_config
    # 1. Load cấu hình (tự động tìm file config.yaml và nạp)
    config = get_app_config()
    # 2. Lấy danh sách tên model (định danh duy nhất trong code)
    model_names = [model.name for model in config.models]

    if isinstance(body, dict):
        body = ChatRequest(**body)

    thread_id = body.thread_id
    request_id = body.message_id

    config = _build_runnable_config(
        thread_id=thread_id,
        model_name=model_names[0],
        thinking_enabled=body.thinking_enabled if body.thinking_enabled is not None else True,
        plan_mode=body.plan_mode if body.plan_mode is not None else False,
        subagent_enabled=body.subagent_enabled if body.subagent_enabled is not None else False,
        recursion_limit=body.recursion_limit,
        bot_id=body.bot_id,
        web_search_enabled=body.web_search_enabled,
        agent_name=body.agent_name,
        unit_invoices=body.unit_invoices,
        mst=body.mst,
        token_authorization=body.token_authorization,
    )

    logger.info(f"Chat stream start | request_id={request_id} thread_id={thread_id}")

    last_values_data = None

    try:
        async for evt_type, data in _run_agent_stream(body.message, config, thread_id):
            if evt_type == "tool_call":
                yield {
                    "event": "tool_call",
                    "data": {
                        "request_id": request_id,
                        "thread_id": thread_id,
                        "id": data.get("id"),
                        "tool_calls": data["tool_calls"],
                    },
                }

            elif evt_type == "message_ai":
                yield {
                    "event": "message",
                    "data": {
                        "request_id": request_id,
                        "thread_id": thread_id,
                        "type": "ai",
                        "content": data["content"],
                        "id": data.get("id"),
                        "usage_metadata": data.get("usage_metadata"),
                    },
                }

            elif evt_type == "message_tool":
                # Filter out internal tools if needed
                if data.get("name") == "web_fetch":
                    continue

                content = data.get("content", "")
                if data.get("name") == "bot_query":
                    content = content[:200] + "..." if len(content) > 200 else content

                yield {
                    "event": "message",
                    "data": {
                        "request_id": request_id,
                        "thread_id": thread_id,
                        "type": "tool",
                        "content": content,
                        "name": data.get("name"),
                        "tool_call_id": data.get("tool_call_id"),
                        "id": data.get("id"),
                    },
                }

            elif evt_type == "values":
                if data.get("title") or data.get("artifacts"):
                    last_values_data = data

            elif evt_type == "end":
                # Send final values snapshot before end
                if last_values_data:
                    yield {
                        "event": "values",
                        "data": {
                            "request_id": request_id,
                            "thread_id": thread_id,
                            "title": last_values_data.get("title"),
                            "artifacts": last_values_data.get("artifacts", []),
                        },
                    }

                usage = data.get("usage", {})
                logger.info(f"Chat stream end | request_id={request_id} thread_id={thread_id}")
                yield {
                    "event": "end",
                    "data": {
                        "request_id": request_id,
                        "thread_id": thread_id,
                        "usage": usage,
                    },
                }

    except Exception as exc:
        logger.error(f"Stream error | request_id={request_id} err={exc}", exc_info=True)
        yield {
            "event": "error",
            "data": {
                "request_id": request_id,
                "message": str(exc),
            }
        }


# ---------------------------------------------------------------------------
# Example usage
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import asyncio

    async def main():
        # Example test body
        test_request = {
            "message": "hi",
            "bot_id": "test_bot",
            "web_search_enabled": False,
            "message_id": str(uuid.uuid4()),
            "answer_id": str(uuid.uuid4()),
            "thread_id": "125",
            "unit_invoices": "VP",
            "mst": "demohoadon123",
            "token_authorization": "ZVVrVXJDcVQwMVRhbHJvRkxiYjBCUnZRcFFqYS83WEFVNFBWVnFnKzExVT06QURNSU5JU1RSQVRPUjo2MzkxMzc2MDQ0Mzk4OTg0NDQ6VlA=;VP"
        }
        
        print("Starting chat stream...")
        async for event in chat_stream_fn(test_request):
            print(f"Event: {event['event']}")
            if event['event'] == 'message' and event['data'].get('type') == 'ai':
                print(f"  Content: {event['data']['content']}")
            elif event['event'] == 'end':
                print(f"  Usage: {event['data']['usage']}")
            elif event['event'] == 'values':
                print(f"  Values: {event['data']}")
            elif event['event'] == 'error':
                print(f"  Error: {event['data']['message']}")
            elif event['event'] == 'tool_call':
                print(f"  Tool Call: {event['data']}")

    asyncio.run(main())
