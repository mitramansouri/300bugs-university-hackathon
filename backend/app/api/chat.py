"""POST /api/chat (contracts/rest-api.md)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import chat, storage

router = APIRouter(prefix="/api", tags=["chat"])


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    inspectionId: str
    crackId: str | None = None
    messages: list[Message] = Field(min_length=1, max_length=40)


@router.post("/chat")
def post_chat(req: ChatRequest) -> dict:
    try:
        data = storage.read_inspection(req.inspectionId)
    except (KeyError, FileNotFoundError):
        raise HTTPException(404, "Unknown inspection.") from None
    if req.crackId is not None and not any(c["id"] == req.crackId for c in data["cracks"]):
        raise HTTPException(404, "Unknown crack.")
    if req.messages[0].role != "user" or req.messages[-1].role != "user":
        raise HTTPException(400, "The conversation must start and end with a user message.")
    reply, fallback = chat.ask(data, req.crackId, [m.model_dump() for m in req.messages])
    return {"reply": reply, "fallback": fallback}
