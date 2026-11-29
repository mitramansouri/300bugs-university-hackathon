"""AI client (research R1, R5, R9): the only module that talks to the model.

- `AIClient` protocol: `complete_json` (one structured answer) and `stream_chat` (one streamed turn).
- `AnthropicClient`: Claude via the official SDK, server-side refusal fallback, effort, timeout.
- `FakeAI`: canned answers for tests and `--ai-fake` (never touches the network).
- `cached_json`: content-hash cache, so reruns are byte-identical and work offline.

Every failure becomes `AIUnavailable(reason)`; the analysis never fails because of the AI.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable, Iterator, Protocol

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS_JSON = 16000
MAX_TOKENS_CHAT = 32000


class AIUnavailable(Exception):
    """The AI could not answer. `reason` is short and safe to show (never contains the key)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class AIClient(Protocol):
    model: str

    def complete_json(self, request_type: str, system: str, content_blocks: list[dict], schema: dict,
                      effort: str, ref: str | None = None) -> dict:
        """One structured answer. Returns {"answer": dict, "served_by": str, "usage": dict}."""

    def stream_chat(self, system: str, messages: list[dict], tools: list[dict],
                    effort: str) -> Iterator[tuple[str, object]]:
        """One assistant turn. Yields ("text", delta) items, then exactly one
        ("message", {"content": [block dicts], "stop_reason": str})."""


# ---------------------------------------------------------------- .env


def load_env(path: Path = ENV_FILE) -> None:
    """Read KEY=VALUE lines from pipe-analysis/.env into os.environ (existing values win)."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip().removeprefix("export ").strip(), v.strip().strip("'\"")
        if k and k not in os.environ:
            os.environ[k] = v


# ---------------------------------------------------------------- Anthropic


def echo_content(blocks: list[dict]) -> list[dict]:
    """Assistant content to send back next turn. After a mid-output fallback, only text blocks
    before the last `fallback` block are kept (thinking/tool_use there belong to the declined model)."""
    idx = max((i for i, b in enumerate(blocks) if b.get("type") == "fallback"), default=None)
    if idx is None:
        return blocks
    return [b for b in blocks[:idx] if b.get("type") == "text"] + blocks[idx:]


class AnthropicClient:
    def __init__(self, ai_cfg: dict):
        load_env()
        try:
            import anthropic
        except ImportError as e:  # pragma: no cover
            raise AIUnavailable("anthropic SDK not installed") from e
        self._anthropic = anthropic
        self.model = ai_cfg["model"]
        try:
            self._client = anthropic.Anthropic(timeout=float(ai_cfg["timeout_s"]))
        except anthropic.AnthropicError as e:
            raise AIUnavailable("no AI credentials (set ANTHROPIC_API_KEY in .env)") from e

    def _common(self) -> dict:
        return dict(model=self.model, betas=[FALLBACK_BETA], fallbacks="default")

    def _wrap(self, e: Exception) -> AIUnavailable:
        a = self._anthropic
        if isinstance(e, a.AuthenticationError):
            return AIUnavailable("AI credentials rejected")
        if isinstance(e, a.RateLimitError):
            return AIUnavailable("AI rate limit reached")
        if isinstance(e, a.APITimeoutError):
            return AIUnavailable("AI request timed out")
        if isinstance(e, a.APIConnectionError):
            return AIUnavailable("no connection to the AI service")
        if isinstance(e, a.BadRequestError):
            msg = ((e.body or {}).get("error") or {}).get("message", "") if isinstance(e.body, dict) else ""
            return AIUnavailable(f"AI request rejected (400): {msg[:160]}")
        if isinstance(e, a.APIStatusError):
            return AIUnavailable(f"AI service error {e.status_code}")
        if isinstance(e, TypeError) and "authentication" in str(e).lower():
            return AIUnavailable("no AI credentials (set ANTHROPIC_API_KEY in .env)")
        return AIUnavailable(f"AI error: {type(e).__name__}")

    def complete_json(self, request_type, system, content_blocks, schema, effort, ref=None) -> dict:
        try:
            resp = self._client.beta.messages.create(
                **self._common(), max_tokens=MAX_TOKENS_JSON, system=system,
                messages=[{"role": "user", "content": content_blocks}],
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            )
        except (self._anthropic.AnthropicError, TypeError) as e:
            raise self._wrap(e) from e
        if resp.stop_reason == "refusal":
            raise AIUnavailable("the AI declined to answer")
        if resp.stop_reason == "max_tokens":
            raise AIUnavailable("AI answer was cut off")
        text = "".join(b.text for b in resp.content if b.type == "text")
        try:
            answer = json.loads(text)
        except json.JSONDecodeError as e:
            raise AIUnavailable("invalid response") from e
        u = resp.usage
        return {"answer": answer, "served_by": resp.model,
                "usage": {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens}}

    def stream_chat(self, system, messages, tools, effort):
        try:
            with self._client.beta.messages.stream(
                **self._common(), max_tokens=MAX_TOKENS_CHAT, system=system, messages=messages,
                tools=tools, output_config={"effort": effort},
            ) as stream:
                for ev in stream:
                    if ev.type == "text":
                        yield "text", ev.text
                msg = stream.get_final_message()
        except (self._anthropic.AnthropicError, TypeError) as e:
            raise self._wrap(e) from e
        blocks = [b.to_dict() for b in msg.content]
        yield "message", {"content": echo_content(blocks), "stop_reason": msg.stop_reason}


# ---------------------------------------------------------------- Fake


def default_fake_answer(request_type: str, ref: str | None) -> dict:
    if request_type == "opinion":
        return {
            "verdict": "agree", "suggested_status": "none", "seen_class": "crack",
            "findings": [f"Fake AI answer for {ref} (no model was called)."],
            "disagreement_reason": "",
            "human_checks": ["Look at the annotated frame yourself before acting."],
        }
    return {}


class FakeAI:
    """Canned answers keyed by (request_type, ref) or request_type; chat is a script of turns.

    `answers` values may be a dict, a callable(ref) -> dict, or an Exception (raised).
    `chat_script` is a list of turns; each turn is a list of blocks
    ({"type": "text", "text": ...} or {"type": "tool_use", "id", "name", "input"}).
    """

    def __init__(self, answers: dict | None = None, chat_script: list[list[dict]] | None = None,
                 model: str = "fake-ai"):
        self.answers = answers or {}
        self.chat_script = chat_script
        self.model = model
        self.calls: list[tuple[str, str | None]] = []

    def complete_json(self, request_type, system, content_blocks, schema, effort, ref=None) -> dict:
        self.calls.append((request_type, ref))
        a = self.answers.get((request_type, ref), self.answers.get(request_type))
        if a is None:
            a = default_fake_answer(request_type, ref)
        if isinstance(a, Exception):
            raise a
        if callable(a):
            a = a(ref)
        return {"answer": json.loads(json.dumps(a)), "served_by": self.model, "usage": {}}

    @staticmethod
    def _turn_index(messages: list[dict]) -> int:
        """Assistant turns since the operator's last question."""
        last_q = max(i for i, m in enumerate(messages) if m["role"] == "user" and not _is_tool_results(m))
        return sum(1 for m in messages[last_q:] if m["role"] == "assistant")

    def stream_chat(self, system, messages, tools, effort):
        self.calls.append(("chat", None))
        script = self.chat_script or [[{"type": "text", "text": "Fake AI: no model was called."}]]
        i = self._turn_index(messages)
        blocks = script[i] if i < len(script) else [{"type": "text", "text": "Fake AI: done."}]
        for b in blocks:
            if b["type"] == "text":
                for word in b["text"].split(" "):
                    yield "text", word + " "
        stop = "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn"
        yield "message", {"content": json.loads(json.dumps(blocks)), "stop_reason": stop}


def _is_tool_results(m: dict) -> bool:
    c = m.get("content")
    return isinstance(c, list) and bool(c) and all(b.get("type") == "tool_result" for b in c)


# ---------------------------------------------------------------- cache


def cached_json(key: str, cache_dir: str | Path | None, call: Callable[[], dict],
                refresh: bool = False) -> tuple[dict, str]:
    """Return (payload, origin) where origin is "cached" or "fresh". Only successful payloads are
    stored; an AIUnavailable from `call` propagates and nothing is written."""
    path = Path(cache_dir) / f"{key}.json" if cache_dir else None
    if path is not None and path.is_file() and not refresh:
        return json.loads(path.read_text(encoding="utf-8")), "cached"
    payload = call()
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload, "fresh"


def make_client(cfg: dict, fake: bool = False) -> AIClient:
    """FakeAI for --ai-fake, else Claude. Raises AIUnavailable when credentials are missing."""
    if fake:
        return FakeAI(model=f"fake-ai ({cfg['ai']['model']} not called)")
    return AnthropicClient(cfg["ai"])
