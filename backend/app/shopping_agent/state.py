from dataclasses import dataclass
from typing import Any, Dict, List, Optional, TypedDict
from sqlalchemy.orm import Session

from app.models.users import AppUser


@dataclass
class AgentRuntimeContext:
    """
    Request-scoped runtime dependencies passed via LangGraph configurable metadata
    so DB sessions and bearer tokens never leak into graph state or responses.
    """

    db: Session
    current_user: Optional[AppUser]
    token: Optional[str]


class ShoppingAgentState(TypedDict, total=False):
    message: str
    session_id: str
    rag_session_id: Optional[str]
    rag_session_verified: bool
    session_history: Dict[str, Any]
    user_id: Optional[str]
    role: str
    context: Dict[str, Any]
    intent: str
    extracted_params: Dict[str, Any]
    selected_tools: List[str]
    tool_results: Dict[str, Any]
    tools_used: List[str]
    validated_data: Dict[str, Any]
    validation_warnings: List[str]
    products: List[Dict[str, Any]]
    comparison: Optional[Dict[str, Any]]
    review_analysis: Optional[Dict[str, Any]]
    sources: List[Any]
    answer: str
    status: str
    error: Optional[str]
