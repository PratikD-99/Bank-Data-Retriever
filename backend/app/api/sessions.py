"""In-memory conversation sessions (one per browser chat). Lost when the server restarts."""
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field


class SessionNotFound(KeyError):
    """The session id is unknown or has expired."""


@dataclass
class Entry:
    conversation: object
    last_used: float
    lock: threading.Lock = field(default_factory=threading.Lock)   # one request per session at a time


class SessionStore:
    def __init__(self, factory, ttl_seconds: int = 3600, max_sessions: int = 500):
        self._factory = factory                  # () -> Conversation
        self._ttl = ttl_seconds
        self._max = max_sessions
        self._items = OrderedDict()              # session_id -> Entry, oldest first
        self._lock = threading.Lock()

    def create(self):
        conversation = self._factory()
        session_id = uuid.uuid4().hex            # random, not guessable
        with self._lock:
            self._purge()
            entry = Entry(conversation, time.monotonic())
            self._items[session_id] = entry
        return session_id, entry

    def get(self, session_id: str) -> Entry:
        with self._lock:
            self._purge()
            entry = self._items.get(session_id)
            if entry is None:
                raise SessionNotFound(session_id)
            entry.last_used = time.monotonic()
            self._items.move_to_end(session_id)
            return entry

    def delete(self, session_id: str) -> bool:
        with self._lock:
            return self._items.pop(session_id, None) is not None

    def _purge(self) -> None:
        now = time.monotonic()
        for sid in [s for s, e in self._items.items() if now - e.last_used > self._ttl]:
            del self._items[sid]
        while len(self._items) >= self._max:
            self._items.popitem(last=False)      # drop the least recently used
