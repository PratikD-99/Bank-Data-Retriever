"""
HTTP API for the Bank Data Retriever.

Run from the backend/ folder:
    uvicorn app.api.main:app --reload --port 8000
Interactive docs: http://127.0.0.1:8000/docs
"""
import os

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware

from ..config import DB_PATH
from ..core.retriever import Conversation, Retriever
from ..llm.client import LLMError, make_llm_from_env
from .schemas import ChatRequest, ChatResponse
from .sessions import SessionNotFound, SessionStore

# Addresses a locally served frontend may use. Override with FRONTEND_ORIGINS=a,b,c in .env.
DEFAULT_ORIGINS = [
    "http://localhost:5500", "http://127.0.0.1:5500",     # VS Code Live Server
    "http://localhost:3000", "http://127.0.0.1:3000",
    "http://localhost:5173", "http://127.0.0.1:5173",     # Vite
    "http://localhost:8080", "http://127.0.0.1:8080",
]


def create_app(retriever=None, origins=None) -> FastAPI:
    """`retriever` can be injected (the tests do this); otherwise it is built on first use."""
    app = FastAPI(title="Bank Data Retriever API", version="0.1.0")

    if origins is None:
        env = os.getenv("FRONTEND_ORIGINS", "").strip()
        origins = [o.strip() for o in env.split(",") if o.strip()] or DEFAULT_ORIGINS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )

    holder = {"retriever": retriever}

    def get_retriever() -> Retriever:
        if holder["retriever"] is None:
            if not DB_PATH.exists():
                raise HTTPException(503, "Database not found. Run scripts/load_data.py and scripts/clean_data.py.")
            try:
                holder["retriever"] = Retriever(make_llm_from_env())
            except LLMError as exc:
                raise HTTPException(503, str(exc))
        return holder["retriever"]

    store = SessionStore(lambda: Conversation(get_retriever()))

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/chat", response_model=ChatResponse)
    def chat(req: ChatRequest):
        """Send a message. Returns a result, a follow-up question, or an explanation."""
        if req.session_id:
            try:
                entry = store.get(req.session_id)
            except SessionNotFound:
                raise HTTPException(404, "Session not found or expired. Start a new conversation.")
            session_id = req.session_id
        else:
            session_id, entry = store.create()

        with entry.lock:
            try:
                reply = entry.conversation.send(req.message.strip())
            except LLMError as exc:
                raise HTTPException(502, str(exc))
        return {"session_id": session_id, "reply": reply.to_dict()}

    @app.delete("/sessions/{session_id}", status_code=204)
    def reset(session_id: str):
        """Forget a conversation."""
        store.delete(session_id)
        return Response(status_code=204)

    return app


app = create_app()
