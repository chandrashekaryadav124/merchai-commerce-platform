import re
import uuid
from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, Field, field_validator

SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9\-_]{1,128}$")

# Never accept identity, role, or session spoofing keys from client request context
_FORBIDDEN_CONTEXT_KEYS = {
    "user_id",
    "customer_id",
    "app_user_id",
    "owner_user_id",
    "seller_id",
    "role",
    "owner_role",
    "session_id",
    "rag_session_id",
    "is_admin",
}


class ShoppingAgentChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000, description="Customer shopping question")
    session_id: Optional[str] = Field(
        None,
        max_length=128,
        description="Shopping Agent conversation session identifier",
    )
    rag_session_id: Optional[str] = Field(
        None,
        max_length=128,
        description="Phase 2 Hybrid RAG conversation UUID (must be owned by authenticated customer)",
    )
    new_conversation: bool = Field(
        False,
        description="When true, starts a brand-new Shopping Agent and RAG conversation independently",
    )
    context: Optional[Dict[str, Any]] = Field(
        None,
        description="Optional non-authoritative UI hints such as current_product_id; never trusted for role or identity",
    )

    @field_validator("message")
    @classmethod
    def validate_message(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("Message cannot be blank or whitespace only.")
        return clean

    @field_validator("session_id")
    @classmethod
    def validate_session_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        clean = v.strip()
        if not clean:
            return None
        if not SESSION_ID_PATTERN.fullmatch(clean):
            raise ValueError("Invalid session_id format.")
        return clean

    @field_validator("rag_session_id")
    @classmethod
    def validate_rag_session_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        clean = v.strip()
        if not clean:
            return None
        try:
            parsed = uuid.UUID(clean)
        except ValueError as exc:
            raise ValueError("Invalid rag_session_id: must be a valid UUID.") from exc
        return str(parsed)

    @field_validator("context")
    @classmethod
    def sanitize_context(cls, v: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if v is None:
            return None
        if not isinstance(v, dict):
            return None
        return {
            str(k): val
            for k, val in v.items()
            if str(k).strip().lower() not in _FORBIDDEN_CONTEXT_KEYS
        }


class ShoppingProductCard(BaseModel):
    product_id: str
    product_name: str
    category: Optional[str] = None
    subcategory: Optional[str] = None
    brand: Optional[str] = None
    price: Optional[float] = None
    selling_price: Optional[float] = None
    discount_price: Optional[float] = None
    effective_price: Optional[float] = None
    rating_average: Optional[float] = None
    rating_count: Optional[int] = None
    stock_quantity: int = 0
    listing_status: str = "active"
    is_available: bool = True
    seller_id: Optional[str] = None
    store_name: Optional[str] = None
    image_url: Optional[str] = None
    images: List[str] = Field(default_factory=list)
    description: Optional[str] = None


class ShoppingAgentChatResponse(BaseModel):
    answer: str
    session_id: str
    rag_session_id: Optional[str] = None
    intent: str
    products: List[ShoppingProductCard] = Field(default_factory=list)
    comparison: Optional[Dict[str, Any]] = None
    review_analysis: Optional[Dict[str, Any]] = None
    sources: List[Union[Dict[str, Any], str]] = Field(default_factory=list)
    tools_used: List[str] = Field(default_factory=list)
    status: str = "ok"
    error: Optional[str] = None
