"""Chat completions from Groq or OpenRouter. Both speak the OpenAI format."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, NamedTuple

import httpx
from django.conf import settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class ModelBusy(Exception):
    """The provider's rate limit is reached. Trying again later helps."""


class Provider(NamedTuple):
    url: str
    key: str
    model: str
    extra: dict[str, Any]


def provider() -> Provider:
    """Groq when it has a key, else OpenRouter. A key only ever goes to the company that issued it."""
    groq, openrouter = settings.GROQ_API_KEY, settings.OPENROUTER_API_KEY
    if openrouter.startswith("gsk_"):  # a Groq key saved under the older variable name
        groq, openrouter = groq or openrouter, ""
    if groq:
        # gpt-oss models reason first; "low" keeps answers quick and inside the free quota.
        extra = {"reasoning_effort": "low"} if "gpt-oss" in settings.GROQ_MODEL else {}
        return Provider(GROQ_URL, groq, settings.GROQ_MODEL, extra)
    if openrouter:
        return Provider(OPENROUTER_URL, openrouter, settings.OPENROUTER_MODEL, {})
    raise RuntimeError("No language model key set (GROQ_API_KEY or OPENROUTER_API_KEY)")


def _chat(client: httpx.Client, target: Provider, **payload: Any) -> dict[str, Any]:
    """One chat completion. Returns the model's message."""
    resp = client.post(
        target.url,
        headers={"Authorization": f"Bearer {target.key}"},
        json={"model": target.model, "temperature": 0.2, **target.extra, **payload},
    )
    if resp.status_code == 429:
        raise ModelBusy("The language model is busy. Try again in a minute.")
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]


def complete(system: str, user: str) -> str:
    target = provider()
    with httpx.Client(timeout=12.0) as client:
        message = _chat(
            client,
            target,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
    return (message.get("content") or "").strip()


def complete_with_tools(
    system: str,
    user: str,
    tools: list[dict[str, Any]],
    execute_tool: Callable[[str, dict[str, Any]], Any],
    *,
    max_rounds: int = 3,
) -> tuple[str, list[str], list[dict[str, Any]]]:
    """OpenAI-compatible tool loop (no LangGraph). Returns narration, tools_called, results."""
    target = provider()
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    tools_called: list[str] = []
    tool_results: list[dict[str, Any]] = []

    with httpx.Client(timeout=20.0) as client:
        for _ in range(max_rounds):
            msg = _chat(client, target, messages=messages, tools=tools, tool_choice="auto")
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                return (msg.get("content") or "").strip(), tools_called, tool_results

            # Persist assistant turn with tool_calls for the next request
            messages.append(
                {
                    "role": "assistant",
                    "content": msg.get("content") or "",
                    "tool_calls": tool_calls,
                }
            )
            for tc in tool_calls:
                fn = tc.get("function") or {}
                name = fn.get("name") or ""
                raw_args = fn.get("arguments") or "{}"
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except json.JSONDecodeError:
                    args = {}
                if not isinstance(args, dict):
                    args = {}
                tools_called.append(name)
                result = execute_tool(name, args)
                tool_results.append({"name": name, "result": result})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.get("id") or name,
                        "content": json.dumps(result),
                    }
                )

    return "", tools_called, tool_results
