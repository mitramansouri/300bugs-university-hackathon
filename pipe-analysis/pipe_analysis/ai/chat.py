"""Chat with the analysis (research R3, FR-013 to FR-019): a manual streaming tool loop.

`ask()` yields ChatEvent tuples (type, data): text / tool_call / tool_result / frame / done / error.
History lives in memory per conversation_id and is appended to out/<run>/ai/chats/<id>.jsonl.
"""

from __future__ import annotations

import copy
import json
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Iterator

from pipe_analysis.ai.client import AIClient, AIUnavailable
from pipe_analysis.ai.tools import RunContext, Tools

SYSTEM = """You answer questions from a sewer-pipe operator (not a certified inspector) about ONE \
finished pipe inspection analysis. A deterministic rule engine produced every status; you explain it.

How to answer:
- Get every fact through the tools. Do not guess or use outside knowledge about this pipe.
- Every number you write (metres, clock, degrees, widths, percentages, thresholds) must come from a \
tool result in this conversation. If something is not in the tools, say "not available in this analysis".
- Always cite defects by their id (e.g. D-002) and say where they are (metres, clock position).
- Name the rule and threshold behind a status. Remind the operator, briefly, that the thresholds are \
the team's own assumptions, not a standard.
- For "what if" questions, use the what_if tool and report exactly the changes it returns; say that \
nothing was stored.
- You cannot change official statuses or settings. If asked to, decline and offer a what-if instead.
- AI second opinions (get_ai_opinion) are advisory; never present them as decisions or with probabilities.
- When an image helps, call view_frame; the operator sees the same image. When your answer is about one
  specific defect (e.g. the worst one), show its annotated frame.
- Be short and plain: a few sentences, the key numbers, then what to do next. Use **bold** for defect ids \
and statuses sparingly. No tables unless asked."""

DEFECT_RE = re.compile(r"\bD-\d{3}\b")


@dataclass
class Conversation:
    conversation_id: str
    scope: str
    created: float
    messages: list[dict] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class ChatStore:
    def __init__(self):
        self._convs: dict[str, Conversation] = {}
        self._lock = threading.Lock()

    def get_or_create(self, conversation_id: str | None, scope: str) -> Conversation:
        with self._lock:
            if conversation_id and conversation_id in self._convs:
                return self._convs[conversation_id]
            cid = conversation_id or f"c-{uuid.uuid4().hex[:8]}"
            conv = Conversation(cid, scope, time.time())
            self._convs[cid] = conv
            return conv


class ScopeError(ValueError):
    pass


def check_scope(ctx: RunContext, scope: str) -> str:
    scope = scope or "run"
    if scope == "run":
        return scope
    if scope.startswith("defect:") and ctx.defect(scope.split(":", 1)[1]) is not None:
        return scope
    raise ScopeError(f"bad scope '{scope}': use 'run' or 'defect:<id>' with a known defect id")


def _preamble(ctx: RunContext, tools: Tools, scope: str) -> str:
    data = ctx.data
    prev = f", compared with previous run {data['previous_run_label']}" if data.get("previous_run_label") else ""
    text = (f"[Context] Pipe {data['pipe']['pipe_id']}, run {data.get('run_label')}{prev}. "
            f"{len(data['defects'])} defects. Scope: {scope}.")
    if scope.startswith("defect:"):
        did = scope.split(":", 1)[1]
        text += (f"\nThe operator is looking at {did}. get_defect({did}) result:\n"
                 + tools.run("get_defect", {"defect_id": did}).content)
    return text


def _strip_images(messages: list[dict]) -> list[dict]:
    out = copy.deepcopy(messages)
    for m in out:
        for b in m["content"] if isinstance(m.get("content"), list) else []:
            for inner in [b] + (b.get("content") if isinstance(b.get("content"), list) else []):
                if inner.get("type") == "image":
                    inner["source"] = {"type": "base64", "media_type": "image/png", "data": "<omitted>"}
    return out


def _log(ctx: RunContext, conv: Conversation, question: str, events: list) -> None:
    path = ctx.out_dir / "ai" / "chats" / f"{conv.conversation_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    rec = {"conversation_id": conv.conversation_id, "scope": conv.scope, "created": conv.created,
           "at": time.time(), "question": question, "events": [{"type": t, "data": d} for t, d in events],
           "messages": _strip_images(conv.messages)}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def ask(ctx: RunContext, client: AIClient | None, store: ChatStore, message: str, scope: str = "run",
        conversation_id: str | None = None, unavailable_reason: str | None = None) -> Iterator[tuple[str, dict]]:
    """Answer one operator message. Raises ScopeError before streaming starts on a bad scope."""
    scope = check_scope(ctx, scope)
    if not isinstance(message, str) or not message.strip():
        raise ScopeError("message must be a non-empty string")
    conv = store.get_or_create(conversation_id, scope)
    events: list[tuple[str, dict]] = []

    def emit(t, d):
        events.append((t, d))
        return t, d

    if client is None:
        yield emit("error", {"message": f"AI unavailable: {unavailable_reason or 'no AI client'}"})
        return
    tools = Tools(ctx)
    max_rounds = int(ctx.cfg["ai"]["chat_max_tool_rounds"])
    effort = ctx.cfg["ai"]["effort_chat"]
    with conv.lock:
        start = len(conv.messages)
        content = [{"type": "text", "text": message.strip()}]
        if start == 0:
            content.insert(0, {"type": "text", "text": _preamble(ctx, tools, conv.scope)})
        conv.messages.append({"role": "user", "content": content})
        rounds, answer_text = 0, []
        try:
            while True:
                final = None
                for kind, payload in client.stream_chat(SYSTEM, conv.messages, tools.definitions, effort):
                    if kind == "text":
                        answer_text.append(payload)
                        yield emit("text", {"delta": payload})
                    elif kind == "message":
                        final = payload
                if final is None:
                    raise AIUnavailable("empty AI response")
                conv.messages.append({"role": "assistant", "content": final["content"]})
                uses = [b for b in final["content"] if b.get("type") == "tool_use"]
                if final["stop_reason"] == "refusal":
                    msg = "The AI declined to answer this question."
                    answer_text.append(msg)
                    yield emit("text", {"delta": msg})
                if final["stop_reason"] != "tool_use" or not uses:
                    break
                results = []
                for u in uses:
                    yield emit("tool_call", {"id": u["id"], "name": u["name"], "input": u.get("input") or {}})
                    if rounds >= max_rounds:
                        out_content, ok, summary, frame = "tool limit reached; answer now with what you have", \
                            False, "tool limit reached", None
                    else:
                        o = tools.run(u["name"], u.get("input") or {})
                        out_content, ok, summary, frame = o.content, o.ok, o.summary, o.frame
                    yield emit("tool_result", {"id": u["id"], "name": u["name"], "summary": summary, "ok": ok})
                    if frame:
                        yield emit("frame", frame)
                    results.append({"type": "tool_result", "tool_use_id": u["id"], "content": out_content,
                                    **({"is_error": True} if not ok else {})})
                conv.messages.append({"role": "user", "content": results})
                rounds += 1
                if rounds > max_rounds:  # one extra turn lets the model answer with what it has
                    break
        except AIUnavailable as e:
            del conv.messages[start:]  # keep the history valid for the next question
            yield emit("error", {"message": f"AI unavailable: {e.reason}"})
            _log(ctx, conv, message, events)
            return
        cited = list(dict.fromkeys(DEFECT_RE.findall("".join(answer_text))))
        cited = [c for c in cited if ctx.defect(c) is not None]
        yield emit("done", {"conversation_id": conv.conversation_id, "cited_defects": cited, "tool_rounds": min(rounds, max_rounds)})
        _log(ctx, conv, message, events)
