"""Model adapters for local Ollama and optional cloud APIs.

Provider settings are read from the environment at request time. This allows a
restart after editing .env to switch providers without changing application
code. The default remains local Ollama; no cloud key is required.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

import httpx

from .services.time_tools import get_current_time

logger = logging.getLogger(__name__)
_MCP_TOOL_PREFIX = "mcp_time__"

_ollama_lock = asyncio.Semaphore(1)
_MAX_OLLAMA_TOOL_ROUNDS = 2
_OLLAMA_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_current_time",
            "description": (
                "Get the current local date and time on the computer running JARVIS, "
                "including its timezone and UTC offset. Use this for questions about "
                "the time, today's date, or the current day."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    }
]


@asynccontextmanager
async def _open_mcp_time_client(enabled: bool = True) -> AsyncIterator[Any | None]:
    """Launch the local MCP time server only for user-facing turns with tools enabled."""
    if not enabled:
        yield None
        return

    try:
        from mcp import Client, StdioServerParameters
    except ImportError:
        logger.warning("MCP SDK is not installed; using JARVIS built-in time tool only.")
        yield None
        return

    project_root = Path(__file__).resolve().parents[1]
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_servers.time_server"],
        env={"PYTHONPATH": str(project_root)},
    )
    context = Client(parameters)
    try:
        client = await context.__aenter__()
    except Exception as exc:
        logger.warning("Could not start JARVIS MCP time server: %s", exc)
        yield None
        return

    try:
        yield client
    except BaseException as exc:
        await context.__aexit__(type(exc), exc, exc.__traceback__)
        raise
    else:
        await context.__aexit__(None, None, None)


def _mcp_tools_for_ollama(mcp_tools: list[Any]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Convert discovered MCP tool schemas into namespaced Ollama function schemas."""
    schemas: list[dict[str, Any]] = []
    name_map: dict[str, str] = {}
    for tool in mcp_tools:
        original_name = getattr(tool, "name", "")
        input_schema = getattr(tool, "input_schema", None)
        if not isinstance(original_name, str) or not original_name:
            continue
        if not isinstance(input_schema, dict):
            input_schema = {"type": "object", "properties": {}}
        else:
            input_schema = dict(input_schema)
            input_schema.setdefault("type", "object")
            input_schema.setdefault("properties", {})
        model_name = _MCP_TOOL_PREFIX + original_name
        name_map[model_name] = original_name
        schemas.append({
            "type": "function",
            "function": {
                "name": model_name,
                "description": str(
                    getattr(tool, "description", "") or f"Call MCP time tool {original_name}."
                ),
                "parameters": input_schema,
            },
        })
    return schemas, name_map


def _mcp_result_text(result: Any) -> str:
    """Flatten an MCP result into text for the Ollama tool-result message."""
    parts = [
        block.text
        for block in (getattr(result, "content", None) or [])
        if isinstance(getattr(block, "text", None), str)
    ]
    if parts:
        output = "\n".join(parts)
    else:
        structured = getattr(result, "structured_content", None)
        output = (
            json.dumps(structured, ensure_ascii=False, default=str)
            if structured is not None else "MCP tool returned no content."
        )
    if getattr(result, "is_error", False):
        return "MCP tool error: " + output
    return output


async def _execute_ollama_tool_call_with_mcp(
    tool_call: Any,
    *,
    mcp_client: Any | None,
    mcp_name_map: dict[str, str],
) -> tuple[str, str]:
    """Dispatch only discovered MCP tools; all other names use the local allowlist."""
    if not isinstance(tool_call, dict):
        return "", "Invalid tool-call payload."
    function = tool_call.get("function")
    if not isinstance(function, dict):
        return "", "Invalid tool-call function."
    model_name = function.get("name")
    if not isinstance(model_name, str):
        return "", "Invalid tool name."

    if model_name not in mcp_name_map:
        return _execute_ollama_tool_call(tool_call)

    arguments = function.get("arguments") or {}
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return model_name, "MCP tool arguments were not valid JSON."
    if not isinstance(arguments, dict):
        return model_name, "MCP tool arguments must be a JSON object."
    if mcp_client is None:
        return model_name, "The MCP time server is unavailable. Use the built-in time tool if applicable."

    try:
        result = await mcp_client.call_tool(mcp_name_map[model_name], arguments)
        return model_name, _mcp_result_text(result)
    except Exception as exc:
        logger.warning("MCP tool %s failed: %s", model_name, exc)
        return model_name, f"MCP tool failed: {type(exc).__name__}: {str(exc)[:240]}"


_HEAVY_MARKERS = ("9b", "14b", "27b", "32b", "34b", "70b", "72b")


def _available_memory_mb() -> int:
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as stream:
            for line in stream:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return 0
    return 0


def _ollama_model() -> str:
    configured = os.getenv("OLLAMA_MODEL", "qwen3.5:2b").strip()
    safe = os.getenv("OLLAMA_SAFE_MODEL", "qwen3.5:2b").strip()
    allow_heavy = os.getenv("JARVIS_ALLOW_HEAVY_MODEL", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    if not allow_heavy and any(marker in configured.lower() for marker in _HEAVY_MARKERS):
        return safe
    return configured


def _resource_guard() -> None:
    available = _available_memory_mb()
    try:
        minimum = int(os.getenv("JARVIS_MIN_FREE_RAM_MB", "1500"))
    except ValueError as exc:
        raise RuntimeError("JARVIS_MIN_FREE_RAM_MB must be an integer") from exc
    if available and available < minimum:
        raise RuntimeError(
            f"JARVIS stopped local generation: {available} MB RAM is available; "
            f"the configured minimum is {minimum} MB. Close other applications or "
            "choose a smaller Ollama model."
        )


def _message_content(payload: dict[str, Any]) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("The model provider returned an unexpected chat response") from exc
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        # Some OpenAI-compatible providers return content blocks.
        return "".join(
            str(block.get("text", "")) for block in content if isinstance(block, dict)
        )
    raise RuntimeError("The model provider returned an empty or unsupported response")


def _ollama_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert JARVIS image objects to Ollama images: [base64, ...] format."""
    output: list[dict[str, Any]] = []
    for message in messages:
        item = {key: value for key, value in message.items() if key != "images"}
        images = message.get("images") or []
        if images:
            item["images"] = [
                image["data_base64"] if isinstance(image, dict) else image
                for image in images
            ]
        output.append(item)
    return output


def _openai_compatible_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert image attachments to OpenAI-compatible data-URL content blocks."""
    output: list[dict[str, Any]] = []
    for message in messages:
        images = message.get("images") or []
        item = {key: value for key, value in message.items() if key != "images"}
        if images:
            parts: list[dict[str, Any]] = [
                {"type": "text", "text": str(message.get("content", ""))}
            ]
            for image in images:
                mime_type = image.get("mime_type", "image/png")
                data = image.get("data_base64", "")
                parts.append({
                    "type": "image_url",
                    "image_url": {
                        "url": "data:" + mime_type + ";base64," + data,
                        "detail": "auto",
                    },
                })
            item["content"] = parts
        output.append(item)
    return output


def _execute_ollama_tool_call(tool_call: Any) -> tuple[str, str]:
    """Execute one explicitly allowlisted local Ollama tool call."""
    if not isinstance(tool_call, dict):
        return "", "Invalid tool-call payload."

    function = tool_call.get("function")
    if not isinstance(function, dict):
        return "", "Invalid tool-call function."

    name = function.get("name")
    arguments = function.get("arguments") or {}
    if not isinstance(name, str):
        return "", "Invalid tool name."
    if not isinstance(arguments, dict):
        return name, "Invalid arguments for tool."

    if name == "get_current_time":
        # This function intentionally takes no model-supplied arguments.
        if arguments:
            return name, "get_current_time does not accept arguments."
        return name, get_current_time()

    return name, f"Tool '{name}' is not available."


async def _ollama_chat(
    messages: list[dict[str, Any]],
    temperature: float,
    *,
    enable_tools: bool = True,
) -> str:
    model = _ollama_model()
    _resource_guard()
    project_engineer_request = any(
        "[JARVIS_PROJECT_ENGINEER_V1]" in str(message.get("content", ""))
        for message in messages
    )
    timeout = httpx.Timeout(
        connect=5.0,
        read=180.0 if project_engineer_request else 90.0,
        write=20.0 if project_engineer_request else 10.0,
        pool=10.0,
    )

    async with _ollama_lock:
        _resource_guard()
        working_messages = _ollama_messages(messages)
        async with _open_mcp_time_client(enabled=enable_tools) as mcp_client:
            mcp_tool_name_map: dict[str, str] = {}
            ollama_tools = list(_OLLAMA_TOOLS) if enable_tools else []
            if mcp_client is not None:
                try:
                    listed = await mcp_client.list_tools()
                    mcp_schemas, mcp_tool_name_map = _mcp_tools_for_ollama(list(listed.tools))
                    ollama_tools.extend(mcp_schemas)
                except Exception as exc:
                    logger.warning("Could not discover JARVIS MCP tools: %s", exc)
                    mcp_tool_name_map = {}

            async with httpx.AsyncClient(timeout=timeout) as client:
                try:
                    for tool_round in range(_MAX_OLLAMA_TOOL_ROUNDS + 1):
                        _resource_guard()
                        response = await client.post(
                            f"{os.getenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434').rstrip('/')}/api/chat",
                            json={
                                "model": model,
                                "messages": working_messages,
                                "tools": ollama_tools,
                                # Qwen3.5 is a thinking-capable model. Disable its separate
                                # reasoning channel so the user-facing answer is returned
                                # in message.content, which this assistant consumes.
                                "think": False,
                                "stream": False,
                                "keep_alive": "0",
                                "options": {
                                    "temperature": temperature,
                                    "num_ctx": max(
                                        int(os.getenv("OLLAMA_NUM_CTX", "1024")),
                                        6144 if project_engineer_request else 4096 if any(message.get("images") for message in messages) else 0,
                                    ),
                                    "num_predict": (
                                        max(
                                            int(os.getenv("OLLAMA_NUM_PREDICT", "256")),
                                            int(os.getenv("JARVIS_ENGINEER_NUM_PREDICT", "2048")),
                                        )
                                        if project_engineer_request
                                        else int(os.getenv("OLLAMA_NUM_PREDICT", "256"))
                                    ),
                                },
                            },
                        )
                        response.raise_for_status()
                        data = response.json()
                        assistant_message = data.get("message")
                        if not isinstance(assistant_message, dict):
                            raise RuntimeError("Ollama returned an unexpected chat message.")

                        tool_calls = assistant_message.get("tool_calls") or []
                        if not tool_calls:
                            result = assistant_message.get("content")
                            if not isinstance(result, str) or not result.strip():
                                raise RuntimeError("Ollama returned an empty chat response")
                            return result

                        if tool_round >= _MAX_OLLAMA_TOOL_ROUNDS:
                            result = assistant_message.get("content")
                            if isinstance(result, str) and result.strip():
                                return result
                            raise RuntimeError(
                                "Ollama exceeded the local tool-call limit without producing an answer."
                            )

                        working_messages.append(assistant_message)
                        for tool_call in tool_calls:
                            tool_name, tool_result = await _execute_ollama_tool_call_with_mcp(
                                tool_call,
                                mcp_client=mcp_client,
                                mcp_name_map=mcp_tool_name_map,
                            )
                            working_messages.append({
                                "role": "tool",
                                "tool_name": tool_name or "unknown",
                                "content": str(tool_result),
                            })

                    raise RuntimeError("Ollama did not complete its tool-call loop.")
                except httpx.TimeoutException as exc:
                    raise RuntimeError(
                        f"Local AI timed out while using {model}. Try a smaller model "
                        "or increase the configured timeout."
                    ) from exc
                except httpx.HTTPStatusError as exc:
                    detail = exc.response.text[:500]
                    raise RuntimeError(
                        f"Ollama request failed ({exc.response.status_code}): {detail}"
                    ) from exc


async def _openai_compatible_chat(
    messages: list[dict[str, Any]], temperature: float, *, base_url: str, api_key: str, model: str
) -> str:
    if not base_url or not api_key or not model:
        raise RuntimeError(
            "The selected cloud provider is incomplete. Configure its base URL, API key, and model."
        )
    if not base_url.startswith("https://"):
        raise RuntimeError("Cloud provider base URLs must use HTTPS")
    timeout = httpx.Timeout(connect=10.0, read=90.0, write=15.0, pool=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            response = await client.post(
                f"{base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model, "messages": _openai_compatible_messages(messages), "temperature": temperature},
            )
            response.raise_for_status()
            return _message_content(response.json())
        except httpx.TimeoutException as exc:
            raise RuntimeError("The cloud model provider timed out") from exc
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Cloud provider request failed ({exc.response.status_code}): "
                f"{exc.response.text[:500]}"
            ) from exc


async def chat(
    messages: list[dict[str, Any]],
    temperature: float = 0.2,
    *,
    enable_tools: bool = True,
) -> str:
    """Run a model turn; disable tools for internal structured-output tasks."""
    provider = os.getenv("AI_PROVIDER", "ollama").strip().lower()

    if provider == "ollama":
        return await _ollama_chat(messages, temperature, enable_tools=enable_tools)

    if provider == "openai":
        return await _openai_compatible_chat(
            messages,
            temperature,
            base_url="https://api.openai.com/v1",
            api_key=os.getenv("OPENAI_API_KEY", ""),
            model=os.getenv("OPENAI_MODEL", ""),
        )

    if provider in {"openai_compatible", "nvidia", "openrouter"}:
        base_url = os.getenv("OPENAI_COMPATIBLE_BASE_URL", "")
        api_key = os.getenv("OPENAI_COMPATIBLE_API_KEY", "")
        model = os.getenv("OPENAI_COMPATIBLE_MODEL", "")
        # Convenience presets are opt-in and still require the user's own key.
        if provider == "nvidia":
            base_url = base_url or "https://integrate.api.nvidia.com/v1"
            api_key = api_key or os.getenv("NVIDIA_API_KEY", "")
        elif provider == "openrouter":
            base_url = base_url or "https://openrouter.ai/api/v1"
            api_key = api_key or os.getenv("OPENROUTER_API_KEY", "")
        return await _openai_compatible_chat(
            messages, temperature, base_url=base_url, api_key=api_key, model=model
        )

    raise RuntimeError(
        f"Unsupported AI_PROVIDER '{provider}'. Choose ollama, openai, "
        "openai_compatible, nvidia, or openrouter."
    )


async def answer(
    question: str,
    context: dict[str, Any],
    images: list[dict[str, str]] | None = None,
) -> str:
    system = """You are DARSHAN JARVIS 2.0, a personal engineering and business assistant.
Use supplied memory and research context when relevant. Do not invent facts.
Distinguish verified information from assumptions. Never claim that model weights
were retrained: learning means storing source-backed notes for retrieval.
For consequential actions, request explicit confirmation before execution.
When the user asks about the current time or date, use the built-in
get_current_time tool or the local MCP time server. Use MCP date_diff for
date arithmetic and time_in_timezone for an explicitly named timezone.
When images are attached, inspect their visible contents and answer the user's
specific question about them. For screenshots, explain only what is actually
visible; do not claim to see hidden windows, off-screen content or activity that
was not captured. State when text or details are too small or unclear to read."""
    context_text = json.dumps(context, ensure_ascii=False, default=str)[:12000]
    return await chat(
        [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": (
                    f"Relevant stored knowledge and research:\n{context_text}"
                    f"\n\nQuestion:\n{question}"
                ),
                **({"images": images} if images else {}),
            },
        ]
    )


async def get_vision_status() -> dict[str, Any]:
    """Check whether the configured local Ollama model advertises vision support."""
    provider = os.getenv("AI_PROVIDER", "ollama").strip().lower()
    if provider != "ollama":
        return {
            "provider": provider,
            "model": os.getenv("OPENAI_MODEL", "") if provider == "openai" else os.getenv("OPENAI_COMPATIBLE_MODEL", ""),
            "vision_supported": None,
            "message": "Image input will be tested with the configured cloud provider on the first image request.",
        }

    model = _ollama_model()
    base_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    try:
        timeout = httpx.Timeout(connect=4.0, read=12.0, write=5.0, pool=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(base_url + "/api/show", json={"model": model})
            response.raise_for_status()
            payload = response.json()
        capabilities = payload.get("capabilities", [])
        if not isinstance(capabilities, list):
            capabilities = []
        supported = "vision" in capabilities
        return {
            "provider": "ollama",
            "model": model,
            "capabilities": capabilities,
            "vision_supported": supported,
            "message": (
                "The configured Ollama model advertises image/vision support."
                if supported else
                "The configured Ollama model does not advertise vision support. Choose and pull an image-capable model before using image chat."
            ),
        }
    except (httpx.HTTPError, ValueError) as exc:
        return {
            "provider": "ollama",
            "model": model,
            "capabilities": [],
            "vision_supported": False,
            "message": "Could not verify Ollama vision support: " + type(exc).__name__ + ". Check that Ollama is running and the model is installed.",
        }


async def learn_from_research(topic: str, results: list[dict[str, Any]]) -> dict[str, Any]:
    evidence = [
        {
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "snippet": item.get("content", ""),
        }
        for item in results[:8]
    ]
    prompt = """You are JARVIS's knowledge curator. Turn supplied web-search evidence
into a compact, technically useful note. Do not add unsupported claims. Preserve
source URLs and flag uncertainty. Return JSON with keys: title, summary, facts,
caveats. facts and caveats must be lists of short statements."""
    raw = await chat(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps({"topic": topic, "evidence": evidence})},
        ],
        temperature=0.1,
        enable_tools=False,
    )
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        return data
    except (json.JSONDecodeError, ValueError):
        return {
            "title": topic,
            "summary": raw,
            "facts": [],
            "caveats": ["The model returned a non-JSON note; review before relying on it."],
        }


async def embed(text: str) -> list[float] | None:
    if os.getenv("AI_PROVIDER", "ollama").strip().lower() != "ollama":
        return None
    timeout = httpx.Timeout(connect=5.0, read=30.0, write=10.0, pool=5.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            f"{os.getenv('OLLAMA_BASE_URL', 'http://127.0.0.1:11434').rstrip('/')}/api/embed",
            json={
                "model": os.getenv("OLLAMA_EMBED_MODEL", "embeddinggemma"),
                "input": text,
            },
        )
        if response.is_error:
            return None
        data = response.json()
        vectors = data.get("embeddings")
        return vectors[0] if isinstance(vectors, list) and vectors else None
