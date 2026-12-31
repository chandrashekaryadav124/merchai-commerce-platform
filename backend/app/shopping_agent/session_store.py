"""
Server-side session continuity and ownership registry for the Phase 1 AI Shopping Agent.

Keeps Phase 1 Shopping Agent catalog conversations (`session_id`) strictly decoupled
from Phase 2 Hybrid RAG conversations (`rag_session_id`) while binding both to the
authenticated customer's verified `user_id` to prevent cross-customer session access.
"""

import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException, status

_MAX_SESSIONS = 2048
_MAX_TURN_HISTORY = 10


@dataclass
class ShoppingAgentSessionRecord:
    session_id: str
    owner_user_id: str
    rag_session_id: Optional[str] = None
    recent_product_ids: List[str] = field(default_factory=list)
    recent_product_names: List[str] = field(default_factory=list)
    recent_turns: List[Dict[str, str]] = field(default_factory=list)


_LOCK = threading.Lock()
_SESSIONS: OrderedDict[str, ShoppingAgentSessionRecord] = OrderedDict()
_RAG_SESSION_OWNERS: OrderedDict[str, str] = OrderedDict()


def _evict_if_needed() -> None:
    while len(_SESSIONS) > _MAX_SESSIONS:
        _SESSIONS.popitem(last=False)
    while len(_RAG_SESSION_OWNERS) > _MAX_SESSIONS:
        _RAG_SESSION_OWNERS.popitem(last=False)


def clear_session_store() -> None:
    """Clears in-memory session bindings (used for isolated automated testing)."""
    with _LOCK:
        _SESSIONS.clear()
        _RAG_SESSION_OWNERS.clear()


def resolve_and_bind_sessions(
    user_id: str,
    requested_session_id: Optional[str],
    requested_rag_session_id: Optional[str],
    new_conversation: bool = False,
) -> Tuple[str, Optional[str], Dict[str, Any]]:
    """
    Validates ownership and decouples Shopping Agent `session_id` from Phase 2 `rag_session_id`.

    Raises:
        HTTPException(403): If either `session_id` or `rag_session_id` belongs to another customer.
        HTTPException(400): If a catalog-only `session_id` is passed as `rag_session_id`.
    """
    clean_user_id = (user_id or "").strip()
    if not clean_user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated customer identity is required.",
        )

    with _LOCK:
        if new_conversation:
            fresh_sid = str(uuid.uuid4())
            rec = ShoppingAgentSessionRecord(
                session_id=fresh_sid,
                owner_user_id=clean_user_id,
                rag_session_id=None,
            )
            _SESSIONS[fresh_sid] = rec
            _evict_if_needed()
            return fresh_sid, None, {"recent_product_ids": [], "recent_product_names": [], "recent_turns": []}

        # 1. Resolve and authorize Shopping Agent `session_id`
        if requested_session_id:
            existing = _SESSIONS.get(requested_session_id)
            if existing is not None:
                if existing.owner_user_id != clean_user_id:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Access denied: conversation session belongs to another customer.",
                    )
                _SESSIONS.move_to_end(requested_session_id)
                rec = existing
            else:
                rec = ShoppingAgentSessionRecord(
                    session_id=requested_session_id,
                    owner_user_id=clean_user_id,
                )
                _SESSIONS[requested_session_id] = rec
                _evict_if_needed()
        else:
            fresh_sid = str(uuid.uuid4())
            rec = ShoppingAgentSessionRecord(
                session_id=fresh_sid,
                owner_user_id=clean_user_id,
            )
            _SESSIONS[fresh_sid] = rec
            _evict_if_needed()

        # 2. Resolve and authorize Phase 2 `rag_session_id` independently
        resolved_rag_sid: Optional[str] = rec.rag_session_id

        if requested_rag_session_id:
            # Never allow a Shopping Agent catalog UUID to be forwarded as a Phase 2 RAG session ID.
            if requested_rag_session_id == rec.session_id or requested_rag_session_id in _SESSIONS:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid RAG session ID: catalog session identifiers cannot be used for Phase 2 RAG.",
                )

            known_rag_owner = _RAG_SESSION_OWNERS.get(requested_rag_session_id)
            if known_rag_owner is not None and known_rag_owner != clean_user_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied: RAG conversation session belongs to another customer.",
                )

            resolved_rag_sid = requested_rag_session_id
            if known_rag_owner is None:
                # Tentative binding only after Phase 2 confirms/uses it, or tracked when known;
                # Phase 2 remains the authoritative validator on actual RAG calls.
                pass

        hints = {
            "recent_product_ids": list(rec.recent_product_ids),
            "recent_product_names": list(rec.recent_product_names),
            "recent_turns": list(rec.recent_turns),
        }
        return rec.session_id, resolved_rag_sid, hints


def update_session_after_turn(
    user_id: str,
    session_id: str,
    rag_session_id: Optional[str],
    rag_session_verified: bool,
    intent: str,
    message: str,
    products: List[Dict[str, Any]],
) -> None:
    """Persists verified session linkage and bounded catalog continuity hints after a turn."""
    clean_user_id = (user_id or "").strip()
    if not clean_user_id or not session_id:
        return

    with _LOCK:
        rec = _SESSIONS.get(session_id)
        if rec is None:
            rec = ShoppingAgentSessionRecord(session_id=session_id, owner_user_id=clean_user_id)
            _SESSIONS[session_id] = rec
        elif rec.owner_user_id != clean_user_id:
            return

        if (
            rag_session_verified
            and rag_session_id
            and rag_session_id != session_id
            and rag_session_id not in _SESSIONS
        ):
            rec.rag_session_id = rag_session_id
            _RAG_SESSION_OWNERS[rag_session_id] = clean_user_id
            _RAG_SESSION_OWNERS.move_to_end(rag_session_id)

        if products:
            pids = [str(p["product_id"]) for p in products if p.get("product_id")]
            pnames = [str(p["product_name"]) for p in products if p.get("product_name")]
            if pids:
                rec.recent_product_ids = list(dict.fromkeys(pids))[:5]
            if pnames:
                rec.recent_product_names = list(dict.fromkeys(pnames))[:5]

        rec.recent_turns.append(
            {
                "intent": intent,
                "message": (message or "")[:200],
            }
        )
        if len(rec.recent_turns) > _MAX_TURN_HISTORY:
            rec.recent_turns = rec.recent_turns[-_MAX_TURN_HISTORY:]

        _SESSIONS.move_to_end(session_id)
        _evict_if_needed()
