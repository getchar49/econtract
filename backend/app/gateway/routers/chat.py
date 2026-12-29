"""Enterprise FastAPI Streaming Chat Router.

Provides a production-ready SSE streaming endpoint for DeerFlow chat, designed
for integration into enterprise systems.

Architecture
------------
- POST /api/chat/stream  — Server-Sent Events stream for a single conversation turn.
- POST /api/chat         — Non-streaming (blocking) convenience endpoint.
- GET  /api/chat/health  — Readiness probe for the chat subsystem.

This router drives the agent **directly** (no DeerFlowClient import).
It calls ``make_lead_agent`` from the lead-agent module and streams the
LangGraph ``values`` events, filtering out messages that already existed
before this request so only *new* content is forwarded to the client.

SSE Event Schema
----------------
Each SSE frame carries a JSON payload.  ``event:`` field indicates the
event type, mirroring the LangGraph protocol already used by the rest of the
gateway::

    event: connected    — Handshake; stream is live (includes request_id, thread_id)
    event: message      — AI text delta (type=ai) or tool result (type=tool)
    event: tool_call    — Agent emitted a tool-call request
    event: values       — Full state snapshot (title, artifacts)
    event: end          — Stream finished; includes cumulative token usage
    event: error        — Recoverable stream error

Enterprise Features
-------------------
- Bearer-token or API-key authentication (``Authorization`` / ``X-API-Key`` headers)
- Per-request model override, thinking toggle, plan-mode, subagent flag
- Configurable recursion limit
- Structured logging with ``request_id`` correlation
- Graceful disconnect handling
- Health sub-endpoint for readiness probes
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    """Request parameters for the chat agent."""

    message: str = Field(..., min_length=1, description="Current user message to send to the agent")
    bot_id: str = Field(..., min_length=1, description="ID of the bot to use for the chat")
    web_search_enabled: bool = Field(default=False, description="Enable web search")
    message_id: str = Field(default=None, description="ID of the message")
    answer_id: str = Field(default=None, description="ID of the answer")
    thread_id: str = Field(
        description="Conversation thread ID for multi-turn context. Auto-generated if omitted.",
    )
    org_id: str | None = Field(default=None, description="ID of the organization")
    token_authorization: str | None = Field(default=None, description="Token authorization")
    # ---- per-request agent overrides ----
    thinking_enabled: bool | None = Field(default=False, description="Enable extended model thinking")
    plan_mode: bool | None = Field(default=True, description="Enable TodoList / plan-mode middleware")
    subagent_enabled: bool | None = Field(default=False, description="Enable subagent delegation")
    recursion_limit: int = Field(default=100, ge=1, le=500, description="LangGraph recursion limit")
    agent_name: str | None = Field(default=None, description="Named agent to use")


class ChatResponse(BaseModel):
    """Response body for the non-streaming /api/chat endpoint."""

    thread_id: str
    request_id: str
    content: str
    usage: dict[str, int] = Field(default_factory=dict)
    latency_ms: float


class ThreadHistoryResponse(BaseModel):
    """Response body for thread history queries."""

    thread_id: str
    messages: list[dict[str, Any]]


# ---------------------------------------------------------------------------
# Authentication dependency
# ---------------------------------------------------------------------------


def _get_api_key_from_env() -> str | None:
    """Read optional API key from environment (lazy import avoids circular deps)."""
    import os

    return os.getenv("GATEWAY_API_KEY") or os.getenv("DEERFLOW_API_KEY")


async def verify_auth(
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> str | None:
    """Optional API-key / Bearer-token guard.

    If ``GATEWAY_API_KEY`` / ``DEERFLOW_API_KEY`` is set in the environment,
    every request must supply a matching ``Authorization: Bearer <key>`` header
    or ``X-API-Key: <key>`` header.  When no key is configured the dependency
    is a no-op, which is useful during local development.

    Returns the authenticated key (or None if auth is disabled).

    Raises:
        HTTPException 401: If authentication is required and credentials are missing or invalid.
    """
    required_key = _get_api_key_from_env()
    if not required_key:
        return None  # Auth disabled

    supplied: str | None = None
    if x_api_key:
        supplied = x_api_key.strip()
    elif authorization and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()

    if not supplied or supplied != required_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return supplied


# ---------------------------------------------------------------------------
# Agent helpers — no client.py import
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
    org_id: str | None = None,
    token_authorization: str | None = None,
    sse_action: dict[str, Any] | None = None,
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
        "org_id": org_id,
        "token_authorization": token_authorization,
    }
    if sse_action is not None:
        configurable["_sse_action"] = sse_action
    if agent_name is not None:
        configurable["agent_name"] = agent_name

    return RunnableConfig(
        configurable=configurable,
        recursion_limit=recursion_limit,
    )


def _extract_text(content: Any) -> str:
    """Extract plain text from LangChain message content (str or list of blocks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        if content and all(isinstance(block, str) for block in content):
            chunk_like = len(content) > 1 and all(
                isinstance(block, str) and len(block) <= 20 and any(ch in block for ch in '{}[]":,')
                for block in content
            )
            return "".join(content) if chunk_like else "\n".join(content)

        pieces: list[str] = []
        pending: list[str] = []

        def _flush() -> None:
            if pending:
                pieces.append("".join(pending))
                pending.clear()

        for block in content:
            if isinstance(block, str):
                pending.append(block)
            elif isinstance(block, dict):
                _flush()
                text_val = block.get("text")
                if isinstance(text_val, str):
                    pieces.append(text_val)

        _flush()
        return "\n".join(pieces) if pieces else ""
    return str(content)


def _iter_new_messages(
    messages: list,
    seen_ids: set[str],
    cumulative_usage: dict[str, int],
) -> Any:
    """Yield (event_type, payload) tuples for messages not yet seen.

    Updates *seen_ids* in-place and accumulates token usage into
    *cumulative_usage* (also in-place).
    """
    from langchain_core.messages import AIMessage, ToolMessage

    for msg in messages:
        msg_id = getattr(msg, "id", None)

        # Skip messages that were already part of a previous agent step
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
    """Synchronous generator that drives make_lead_agent.stream().

    Yields (event_name, data_dict) tuples.  This runs in a threadpool
    worker (via iterate_in_threadpool) so blocking LangGraph calls don't
    starve the event loop.

    Only messages whose IDs have NOT been seen before this call are
    forwarded — guaranteeing only *new* content reaches the client.
    """
    from langchain_core.messages import HumanMessage

    from deerflow.agents.lead_agent.agent import make_lead_agent
    from deerflow.agents.checkpointer import make_checkpointer

    if "configurable" not in config:
        config["configurable"] = {}
    config["configurable"]["thread_id"] = thread_id

    config["run_name"] = "econtract-agentic"

    async with make_checkpointer() as checkpointer: 
        compiled_agent = make_lead_agent(config)
        agent = compiled_agent.builder.compile(checkpointer=checkpointer)

        state: dict[str, Any] = {"messages": [HumanMessage(content=message)]}
        bot_id = config.get("configurable", {}).get("bot_id", "default")
        context: dict[str, Any] = {"thread_id": thread_id, "bot_id": bot_id}

        seen_ids: set[str] = set()

        # is fix return old message
        try:
            current_state = await agent.aget_state(config)
            if current_state and hasattr(current_state, "values") and "messages" in current_state.values:
                for msg in current_state.values["messages"]:
                    msg_id = getattr(msg, "id", None)
                    if msg_id:
                        seen_ids.add(msg_id)
        except Exception as e:
            logger.debug("Could not get initial state, assuming empty: %s", e)
        # ========================================

        cumulative_usage: dict[str, int] = {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
        }

        async for chunk in agent.astream(state, config=config, context=context, stream_mode="values"):
            messages = chunk.get("messages", [])

            for evt_type, payload in _iter_new_messages(messages, seen_ids, cumulative_usage):
                yield evt_type, payload

            # Values snapshot (title / artifacts only — no full message list to avoid bloat)
            yield "values", {
                "title": chunk.get("title"),
                "artifacts": chunk.get("artifacts", []),
            }

        yield "end", {"usage": cumulative_usage}


# ---------------------------------------------------------------------------
# SSE helpers
# ---------------------------------------------------------------------------


def _sse_frame(event: str, data: dict[str, Any]) -> str:
    """Format a Server-Sent Events frame."""
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event}\ndata: {payload}\n\n"


def _sse_error(message: str, request_id: str) -> str:
    return _sse_frame("error", {"request_id": request_id, "message": message})


# ---------------------------------------------------------------------------
# Core streaming generator
# ---------------------------------------------------------------------------


async def _stream_generator(
    request_obj: ChatRequest,
    thread_id: str,
    request_id: str,
    http_request: Request,
) -> AsyncGenerator[str, None]:
    """Core async generator that drives the SSE stream.

    Calls ``_run_agent_stream`` (a sync generator) bridged to async via
    ``iterate_in_threadpool``.  Only *new* messages produced during this
    request turn are forwarded — historical messages from the checkpointer
    are never replayed.

    Yields:
        SSE-formatted strings.
    """

    from deerflow.config.app_config import get_app_config
    # 1. Load cấu hình (tự động tìm file config.yaml và nạp)
    config = get_app_config()
    # 2. Lấy danh sách tên model (định danh duy nhất trong code)
    model_names = [model.name for model in config.models]

    sse_action: dict[str, Any] = {}
    emitted_actions: set[str] = set()

    # Build override kwargs — only pass keys explicitly set
    config = _build_runnable_config(
        thread_id=thread_id,
        model_name=model_names[0],
        thinking_enabled=request_obj.thinking_enabled if request_obj.thinking_enabled is not None else True,
        plan_mode=request_obj.plan_mode if request_obj.plan_mode is not None else False,
        subagent_enabled=request_obj.subagent_enabled if request_obj.subagent_enabled is not None else False,
        recursion_limit=request_obj.recursion_limit,
        bot_id=request_obj.bot_id,
        web_search_enabled=request_obj.web_search_enabled,
        agent_name=request_obj.agent_name,
        org_id=request_obj.org_id,
        token_authorization=request_obj.token_authorization,
        sse_action=sse_action,
    )

    logger.info(
        "Chat stream start | request_id=%s thread_id=%s model=%s",
        request_id,
        thread_id,
        model_names or "<default>",
    )

    last_values_data = None

    try:
        async for evt_type, data in _run_agent_stream(request_obj.message, config, thread_id):
            if await http_request.is_disconnected():
                logger.info(f"Client disconnected | request_id={request_id}")
                break

            if evt_type == "tool_call":
                yield _sse_frame(
                    "tool_call",
                    {
                        "request_id": request_id,
                        "thread_id": thread_id,
                        "id": data.get("id"),
                        "tool_calls": data["tool_calls"],
                    },
                )

            elif evt_type == "message_ai":
                pending_actions = {
                    k: sse_action[k]
                    for k in ("email_template_id", "excel")
                    if k in sse_action and k not in emitted_actions
                }
                msg_payload: dict[str, Any] = {
                    "request_id": request_id,
                    "thread_id": thread_id,
                    "type": "ai",
                    "content": data["content"],
                    "id": data.get("id"),
                    "usage_metadata": data.get("usage_metadata"),
                }
                if pending_actions:
                    msg_payload.update(pending_actions)
                    emitted_actions.update(pending_actions.keys())
                yield _sse_frame("message", msg_payload)

            elif evt_type == "message_tool":
                if data.get("name") == "web_fetch":
                    continue

                content = data.get("content", "")
                if data.get("name") == "ask_clarification":
                    yield _sse_frame(
                        "message",
                        {
                            "request_id": request_id,
                            "thread_id": thread_id,
                            "type": "ai",
                            "content": content,
                            "id": data.get("id"),
                        },
                    )
                    continue
                if data.get("name") == "bot_query":
                    content = content[:200] + "..." if len(content) > 200 else content
                yield _sse_frame(
                    "message",
                    {
                        "request_id": request_id,
                        "thread_id": thread_id,
                        "type": "tool",
                        "content": content,
                        "name": data.get("name"),
                        "tool_call_id": data.get("tool_call_id"),
                        "id": data.get("id"),
                    },
                )

            elif evt_type == "values":
                if not data.get("title") and not data.get("artifacts"):
                    continue
                # Chỉ lưu lại dữ liệu mới nhất, KHÔNG yield ngay lập tức
                last_values_data = data

            elif evt_type == "end":
                pending_actions = {
                    k: sse_action[k]
                    for k in ("email_template_id", "excel")
                    if k in sse_action and k not in emitted_actions
                }
                if pending_actions:
                    yield _sse_frame(
                        "message",
                        {
                            "request_id": request_id,
                            "thread_id": thread_id,
                            "type": "ai",
                            "content": "",
                            **pending_actions,
                        },
                    )
                    emitted_actions.update(pending_actions.keys())

                if last_values_data:
                    yield _sse_frame(
                        "values",
                        {
                            "request_id": request_id,
                            "thread_id": thread_id,
                            "title": last_values_data.get("title"),
                            "artifacts": last_values_data.get("artifacts", []),
                        },
                    )

                usage = data.get("usage", {})
                logger.info(
                    f"Chat stream end | request_id={request_id} thread_id={thread_id} tokens={usage.get('total_tokens')}",
                )
                yield _sse_frame(
                    "end",
                    {
                        "request_id": request_id,
                        "thread_id": thread_id,
                        "usage": usage,
                    },
                )

    except Exception as exc:  # noqa: BLE001
        logger.error(f"Stream error | request_id={request_id} err={exc}", exc_info=True)
        yield _sse_error(str(exc), request_id)

# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post(
    "/stream",
    summary="Streaming Chat (SSE)",
    description=(
        "Send a user message and receive a real-time Server-Sent Events stream "
        "of the agent's response. Each SSE frame carries a JSON payload. "
        "The stream ends with an `end` event containing cumulative token usage."
    ),
    response_class=StreamingResponse,
)
async def chat_stream(
    body: ChatRequest,
    request: Request,
    _auth: Annotated[str | None, Depends(verify_auth)] = None,
) -> StreamingResponse:
    """POST /api/chat/stream — SSE streaming chat endpoint.

    Enterprise features:
    - Optional API-key / Bearer-token auth.
    - Per-request model / thinking / plan-mode overrides.
    - Correlation ``request_id`` in every SSE frame.
    - Graceful handling of client disconnects and stream errors.
    """
    thread_id = body.thread_id

    if body.message_id is None:
        body.message_id = str(uuid.uuid4())

    logger.info("Body: %s", body.model_dump(exclude={"token_authorization"}))

    return StreamingResponse(
        _stream_generator(body, thread_id, body.message_id, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",       # Disable nginx buffering
            "X-Request-Id": body.message_id,
            "X-Thread-Id": thread_id,
        },
    )


@router.post(
    "",
    response_model=ChatResponse,
    summary="Blocking Chat",
    description=(
        "Send a user message and wait for the complete response. "
        "Simpler than the streaming endpoint but with higher latency. "
        "Returns the final AI text and cumulative token usage."
    ),
)
# async def chat_blocking(
#     body: ChatRequest,
#     _auth: Annotated[str | None, Depends(verify_auth)] = None,
# ) -> ChatResponse:
#     """POST /api/chat — Non-streaming chat convenience endpoint."""
#     thread_id = body.thread_id or str(uuid.uuid4())
#     request_id = str(uuid.uuid4())
#     start_ms = time.monotonic() * 1000

#     config = _build_runnable_config(
#         thread_id=thread_id,
#         model_name=body.model_name,
#         thinking_enabled=body.thinking_enabled if body.thinking_enabled is not None else True,
#         plan_mode=body.plan_mode if body.plan_mode is not None else False,
#         subagent_enabled=body.subagent_enabled if body.subagent_enabled is not None else False,
#         recursion_limit=body.recursion_limit,
#         bot_id=body.bot_id,
#         web_search_enabled=body.web_search_enabled,
#         agent_name=body.agent_name,
#         unit_invoices=body.unit_invoices,
#         mst=body.mst,
#         token_authorization=body.token_authorization,
#     )

#     logger.info(
#         "Chat blocking start | request_id=%s thread_id=%s model=%s",
#         request_id,
#         thread_id,
#         body.model_name or "<default>",
#     )

#     async def _run_blocking() -> tuple[str, dict[str, int]]:
#         last_text = ""
#         usage: dict[str, int] = {}
#         # DÙNG async for VÌ _run_agent_stream ĐÃ LÀ ASYNC
#         async for evt_type, data in _run_agent_stream(body.message, config, thread_id):
#             if evt_type == "message_ai":
#                 content = data.get("content", "")
#                 if content:
#                     last_text = content
#             elif evt_type == "end":
#                 usage = data.get("usage", {})
#         return last_text, usage

#     try:
#         # LOẠI BỎ run_in_threadpool, AWAIT TRỰC TIẾP
#         last_text, usage = await _run_blocking()
#     except Exception as exc:
#         logger.exception("Blocking chat error | request_id=%s", request_id)
#         raise HTTPException(
#             status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
#             detail=f"Agent error: {exc}",
#         ) from exc

#     latency_ms = time.monotonic() * 1000 - start_ms
#     logger.info(
#         "Chat blocking end | request_id=%s latency_ms=%.1f tokens=%s",
#         request_id,
#         latency_ms,
#         usage.get("total_tokens"),
#     )

#     return ChatResponse(
#         thread_id=thread_id,
#         request_id=request_id,
#         content=last_text,
#         usage=usage,
#         latency_ms=round(latency_ms, 2),
#     )


@router.get(
    "/health",
    summary="Chat Router Health",
    description="Readiness probe for the chat streaming subsystem.",
    tags=["health"],
)
async def chat_health() -> dict[str, str]:
    """GET /api/chat/health — simple readiness probe."""
    return {"status": "ok", "subsystem": "chat"}
