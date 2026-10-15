"""Request and response shapes of the HTTP API."""
from typing import Any, List, Literal, Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000, description="The user's question or answer.")
    session_id: Optional[str] = Field(
        default=None,
        description="Omit to start a new conversation; send the id from a previous reply to continue it.",
    )


class ReplyModel(BaseModel):
    type: Literal["result", "clarify", "unanswerable", "error"]
    message: str
    sql: Optional[str] = None
    columns: List[str] = []
    rows: List[List[Any]] = []
    truncated: bool = False


class ChatResponse(BaseModel):
    session_id: str
    reply: ReplyModel
