import logging
import re
import threading
import time
from typing import Any, Dict, Optional, Tuple
import httpx
from fastapi import HTTPException, status

from app.core.config import settings
from app.models.users import AppUser
from app.schemas.ai import ChatConversationResponse

logger = logging.getLogger(__name__)

_ORIGINAL_HTTPX_CLIENT = httpx.Client
_SHARED_CLIENT_LOCK = threading.Lock()
_SHARED_PHASE2_CLIENT: Optional[httpx.Client] = None

DEFAULT_PHASE2_CONNECT_TIMEOUT_SECONDS = 10.0
DEFAULT_PHASE2_WRITE_TIMEOUT_SECONDS = 15.0
DEFAULT_PHASE2_POOL_TIMEOUT_SECONDS = 10.0

SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9\-_]{1,128}$")
SELLER_ID_PATTERN = re.compile(r"^[A-Za-z0-9\-_]{1,64}$")

# Authoritative server-side role-to-endpoint mapping for Phase 2 Hybrid RAG
ROLE_CHAT_ROUTES: Dict[str, str] = {
    "customer": "/api/v1/hybrid-chat",
    "seller": "/api/v1/seller/hybrid-chat",
    "support": "/api/v1/support/hybrid-chat",
    "operations": "/api/v1/operations/hybrid-chat",
    "admin": "/api/v1/admin/hybrid-chat",
}


def _get_base_url() -> str:
    base_url = (settings.PHASE2_RAG_BASE_URL or "").strip().rstrip("/")
    if not base_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured. Please contact an administrator.",
        )
    return base_url


def _build_headers(token: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _validate_session_id(session_id: Optional[str]) -> Optional[str]:
    if session_id is None:
        return None
    clean = session_id.strip()
    if not clean:
        return None
    if not SESSION_ID_PATTERN.fullmatch(clean):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation session identifier.",
        )
    return clean


def _sanitize_error_detail(raw_detail: Any, fallback: str) -> str:
    if not isinstance(raw_detail, str):
        return fallback
    clean = raw_detail.strip()
    if not clean:
        return fallback
    # Prevent leaking URLs, tokens, SQL, or tracebacks
    lowered = clean.lower()
    sensitive_markers = ("bearer ", "traceback", "sqlalchemy", "mysql", "postgresql", "supabase", "secret", "http://", "https://")
    if any(marker in lowered for marker in sensitive_markers):
        return fallback
    return clean[:300]


def _extract_upstream_detail(resp: httpx.Response) -> Optional[str]:
    try:
        data = resp.json()
        if isinstance(data, dict):
            detail = data.get("detail") or data.get("message") or data.get("error")
            if isinstance(detail, str):
                return detail
            if isinstance(detail, list) and detail:
                first = detail[0]
                if isinstance(first, dict) and isinstance(first.get("msg"), str):
                    return first["msg"]
    except Exception:
        pass
    return None


def _raise_for_upstream_status(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return

    upstream_detail = _extract_upstream_detail(resp)

    if resp.status_code == status.HTTP_401_UNAUTHORIZED:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid token. Please log in again.",
        )
    if resp.status_code == status.HTTP_403_FORBIDDEN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for this role.",
        )
    if resp.status_code in (status.HTTP_400_BAD_REQUEST, 422):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_sanitize_error_detail(upstream_detail, "Invalid request parameters."),
        )
    if resp.status_code == status.HTTP_404_NOT_FOUND:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=_sanitize_error_detail(upstream_detail, "Requested conversation was not found."),
        )
    if resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is temporarily unavailable. Please try again shortly.",
        )
    if resp.status_code >= 500:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal AI service error. Please try again later.",
        )

    raise HTTPException(
        status_code=resp.status_code,
        detail=_sanitize_error_detail(upstream_detail, "AI service request failed."),
    )


def build_phase2_timeout(read_timeout: Optional[float] = None) -> httpx.Timeout:
    """
    Constructs granular connect/read/write/pool timeouts for Phase 2 HTTP calls.
    Connect and pool fail fast while read accommodates Render cold starts + RAG generation.
    """
    effective_read = max(0.05, float(read_timeout if read_timeout is not None else settings.PHASE2_RAG_TIMEOUT_SECONDS))
    return httpx.Timeout(
        connect=min(DEFAULT_PHASE2_CONNECT_TIMEOUT_SECONDS, effective_read),
        read=effective_read,
        write=min(DEFAULT_PHASE2_WRITE_TIMEOUT_SECONDS, effective_read),
        pool=min(DEFAULT_PHASE2_POOL_TIMEOUT_SECONDS, effective_read),
    )


def _get_shared_phase2_client() -> httpx.Client:
    global _SHARED_PHASE2_CLIENT
    with _SHARED_CLIENT_LOCK:
        if _SHARED_PHASE2_CLIENT is None or _SHARED_PHASE2_CLIENT.is_closed:
            _SHARED_PHASE2_CLIENT = _ORIGINAL_HTTPX_CLIENT(
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            )
        return _SHARED_PHASE2_CLIENT


def _request_phase2(
    method: str,
    path: str,
    token: Optional[str] = None,
    json_body: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
    timeout: Optional[float] = None,
) -> Any:
    base_url = _get_base_url()
    url = f"{base_url}{path}"
    timeout_cfg = build_phase2_timeout(timeout)
    started = time.perf_counter()

    # Do not retry non-idempotent POST /hybrid-chat requests automatically: a ReadTimeout
    # can occur after Phase 2 already created a session or persisted user/assistant turns.
    try:
        if httpx.Client is _ORIGINAL_HTTPX_CLIENT:
            client = _get_shared_phase2_client()
            resp = client.request(
                method=method,
                url=url,
                headers=_build_headers(token),
                json=json_body,
                params=params,
                timeout=timeout_cfg,
            )
        else:
            with httpx.Client(timeout=timeout_cfg) as client:
                resp = client.request(
                    method=method,
                    url=url,
                    headers=_build_headers(token),
                    json=json_body,
                    params=params,
                )
    except httpx.TimeoutException as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        timeout_kind = type(exc).__name__
        logger.warning(
            "Phase 2 RAG %s for method=%s path=%s elapsed_ms=%s "
            "(connect=%ss read=%ss write=%ss pool=%ss)",
            timeout_kind,
            method,
            path,
            elapsed_ms,
            timeout_cfg.connect,
            timeout_cfg.read,
            timeout_cfg.write,
            timeout_cfg.pool,
        )
        if isinstance(exc, httpx.ConnectTimeout):
            detail = "AI service connection timed out. Please try again shortly."
        else:
            detail = "AI service request timed out. Please try again shortly."
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=detail,
        )
    except httpx.RequestError as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.warning(
            "Phase 2 RAG connection failed for method=%s path=%s elapsed_ms=%s error=%s",
            method,
            path,
            elapsed_ms,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is temporarily unavailable. Please try again shortly.",
        )

    _raise_for_upstream_status(resp)

    try:
        return resp.json()
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal AI service error: invalid response format.",
        )


def _validate_seller_id(seller_id: Optional[str]) -> Optional[str]:
    if seller_id is None:
        return None
    clean = seller_id.strip()
    if not clean:
        return None
    if not SELLER_ID_PATTERN.fullmatch(clean):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid seller storefront identifier.",
        )
    return clean


def build_role_chat_target(
    question: str,
    current_user: Optional[AppUser],
    session_id: Optional[str] = None,
    order_id: Optional[str] = None,
    seller_id: Optional[str] = None,
) -> Tuple[str, Dict[str, Any], str]:
    """
    Determines the Phase 2 endpoint path and request body strictly from the
    verified server-side user object (never from frontend-supplied role values).
    """
    clean_session_id = _validate_session_id(session_id)
    clean_seller_id = _validate_seller_id(seller_id)
    clean_order_id = order_id.strip() if isinstance(order_id, str) and order_id.strip() else None

    if current_user is None:
        return "/chat", {"question": question}, "guest"

    role = (current_user.role or "").strip().lower()
    if role not in ROLE_CHAT_ROUTES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for this role.",
        )

    path = ROLE_CHAT_ROUTES[role]

    if role == "customer":
        body: Dict[str, Any] = {
            "question": question,
            "include_own_orders": True,
            "session_id": clean_session_id,
        }
    elif role == "seller":
        body = {
            "question": question,
            "include_own_products": True,
            "session_id": clean_session_id,
        }
        if clean_seller_id:
            body["seller_id"] = clean_seller_id
    elif role == "support":
        body = {
            "question": question,
            "order_id": clean_order_id,
            "include_support_tickets": True,
            "session_id": clean_session_id,
        }
    elif role == "operations":
        body = {
            "question": question,
            "order_id": clean_order_id,
            "include_inventory_overview": True,
            "session_id": clean_session_id,
        }
    else:  # admin
        body = {
            "question": question,
            "include_system_analytics": True,
            "session_id": clean_session_id,
        }
        if clean_seller_id:
            body["seller_id"] = clean_seller_id

    return path, body, role


def _to_float_or_none(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def send_role_based_chat(
    question: str,
    current_user: Optional[AppUser],
    token: Optional[str],
    session_id: Optional[str] = None,
    order_id: Optional[str] = None,
    seller_id: Optional[str] = None,
) -> ChatConversationResponse:
    """
    Forwards a chat question to the appropriate Phase 2 Hybrid RAG endpoint
    based on verified user identity/role and normalizes the response.
    """
    if current_user is not None and not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid token. Please log in again.",
        )

    path, payload, verified_role = build_role_chat_target(
        question=question,
        current_user=current_user,
        session_id=session_id,
        order_id=order_id,
        seller_id=seller_id,
    )

    data = _request_phase2(
        method="POST",
        path=path,
        token=token if current_user is not None else None,
        json_body=payload,
    )

    if not isinstance(data, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal AI service error: unexpected response structure.",
        )

    answer = str(data.get("answer") or data.get("reply") or data.get("response") or "").strip()
    sources = data.get("sources") if isinstance(data.get("sources"), list) else []
    found_context = bool(data.get("found_context", len(sources) > 0))
    returned_session_id = data.get("session_id")
    returned_role = str(data.get("role") or verified_role).lower()

    return ChatConversationResponse(
        question=str(data.get("question") or question),
        answer=answer,
        reply=answer,
        role=returned_role,
        session_id=str(returned_session_id) if returned_session_id else None,
        sources=sources,
        found_context=found_context,
        retrieval_time=_to_float_or_none(data.get("retrieval_time")),
        generation_time=_to_float_or_none(data.get("generation_time")),
        response_time=_to_float_or_none(data.get("response_time")),
        intent=f"hybrid_rag_{returned_role}",
    )


def list_conversations(token: str, include_archived: Optional[bool] = None, limit: Optional[int] = None) -> Any:
    params: Dict[str, Any] = {}
    if include_archived is not None:
        params["include_archived"] = str(include_archived).lower()
    if limit is not None:
        params["limit"] = limit
    return _request_phase2("GET", "/api/v1/conversations", token=token, params=params or None)


def get_conversation_messages(token: str, session_id: str) -> Any:
    clean_id = _validate_session_id(session_id)
    if not clean_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Session ID is required.")
    return _request_phase2("GET", f"/api/v1/conversations/{clean_id}/messages", token=token)


def rename_conversation(token: str, session_id: str, title: str) -> Any:
    clean_id = _validate_session_id(session_id)
    if not clean_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Session ID is required.")
    return _request_phase2(
        "PATCH",
        f"/api/v1/conversations/{clean_id}",
        token=token,
        json_body={"title": title},
    )


def archive_conversation(token: str, session_id: str) -> Any:
    clean_id = _validate_session_id(session_id)
    if not clean_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Session ID is required.")
    return _request_phase2("POST", f"/api/v1/conversations/{clean_id}/archive", token=token)


def check_phase2_connectivity(token: Optional[str] = None) -> Dict[str, Any]:
    """
    Admin diagnostic check for Phase 2 /health and optional /auth/test.
    Failures in optional diagnostics do not disable AI chat functionality.
    """
    base_url = (settings.PHASE2_RAG_BASE_URL or "").strip().rstrip("/")
    if not base_url:
        return {
            "service": "phase2_hybrid_rag",
            "reachable": False,
            "status_code": None,
            "health": None,
            "auth_test": None,
            "latency_ms": None,
            "detail": "PHASE2_RAG_BASE_URL is not configured.",
        }

    diag_timeout = min(float(settings.PHASE2_RAG_TIMEOUT_SECONDS), 8.0)
    start = time.perf_counter()
    health_ok = False
    status_code: Optional[int] = None
    health_payload: Optional[Dict[str, Any]] = None
    detail: Optional[str] = None

    try:
        with httpx.Client(timeout=diag_timeout) as client:
            resp = client.get(f"{base_url}/health", headers=_build_headers(None))
            status_code = resp.status_code
            health_ok = resp.status_code < 400
            try:
                parsed = resp.json()
                health_payload = parsed if isinstance(parsed, dict) else {"raw": str(parsed)}
            except Exception:
                health_payload = {"status": "ok" if health_ok else "error"}
            if not health_ok:
                detail = f"Phase 2 health endpoint returned HTTP {resp.status_code}."
    except httpx.TimeoutException:
        detail = "Phase 2 health check timed out."
    except httpx.RequestError:
        detail = "Phase 2 service is unreachable."

    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

    auth_test_result: Optional[Dict[str, Any]] = None
    if health_ok and token:
        try:
            with httpx.Client(timeout=diag_timeout) as client:
                auth_resp = client.get(f"{base_url}/auth/test", headers=_build_headers(token))
                auth_ok = auth_resp.status_code < 400
                try:
                    auth_body = auth_resp.json()
                except Exception:
                    auth_body = None
                auth_test_result = {
                    "ok": auth_ok,
                    "status_code": auth_resp.status_code,
                    "detail": auth_body if isinstance(auth_body, dict) else None,
                }
        except Exception:
            auth_test_result = {
                "ok": False,
                "status_code": None,
                "detail": "Optional /auth/test diagnostic endpoint failed.",
            }

    return {
        "service": "phase2_hybrid_rag",
        "reachable": health_ok,
        "status_code": status_code,
        "health": health_payload,
        "auth_test": auth_test_result,
        "latency_ms": latency_ms,
        "detail": detail,
    }
