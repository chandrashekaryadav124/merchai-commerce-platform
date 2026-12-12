from typing import Optional, List, Dict, Any, Union
from pydantic import BaseModel, Field, field_validator

VALID_ROLES = {"user", "assistant", "system"}


class ChatMessage(BaseModel):
    role: str = Field(..., description="Message author role: 'user', 'assistant', or 'system'")
    content: str = Field(..., min_length=1, max_length=4000, description="Message text content")

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        clean = v.strip().lower()
        if clean not in VALID_ROLES:
            raise ValueError(f"Role must be one of {sorted(VALID_ROLES)}, got '{v}'")
        return clean

    @field_validator("content")
    @classmethod
    def validate_content(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("Message content cannot be blank or whitespace only")
        return clean


class ChatConversationRequest(BaseModel):
    question: Optional[str] = Field(None, max_length=4000, description="Direct user question for Phase 2 Hybrid RAG")
    messages: Optional[List[ChatMessage]] = Field(
        None,
        max_length=50,
        description="Optional conversation message history; latest user message is used if question is omitted",
    )
    session_id: Optional[str] = Field(None, max_length=128, description="Phase 2 conversation session UUID")
    order_id: Optional[str] = Field(None, max_length=64, description="Optional order reference for support/operations queries")
    context: Optional[Dict[str, Any]] = Field(None, description="Optional non-authoritative UI context metadata")

    @field_validator("question")
    @classmethod
    def validate_question(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        clean = v.strip()
        if not clean:
            raise ValueError("Question cannot be blank or whitespace only")
        return clean


class ChatConversationResponse(BaseModel):
    question: str
    answer: str
    reply: str
    role: str
    session_id: Optional[str] = None
    sources: List[Union[Dict[str, Any], str]] = Field(default_factory=list)
    found_context: bool = False
    retrieval_time: Optional[float] = None
    generation_time: Optional[float] = None
    response_time: Optional[float] = None
    intent: str = "hybrid_rag"


class ConversationRenameRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200, description="New conversation title")

    @field_validator("title")
    @classmethod
    def validate_title(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("Conversation title cannot be blank")
        return clean


class Phase2HealthStatus(BaseModel):
    service: str = "phase2_hybrid_rag"
    reachable: bool
    status_code: Optional[int] = None
    health: Optional[Dict[str, Any]] = None
    auth_test: Optional[Dict[str, Any]] = None
    latency_ms: Optional[float] = None
    detail: Optional[str] = None


# Existing legacy schemas for backwards compatibility
class GenerateListingReq(BaseModel):
    seed_text: str
    category_name: Optional[str] = "Food & Gourmet"


class ShoppingAssistantReq(BaseModel):
    user_query: str
    budget: Optional[float] = 2000.0
    location: Optional[str] = "Bengaluru"


class SellerAdvisorReq(BaseModel):
    seller_id: str
    question: str


class RAGQueryReq(BaseModel):
    seller_id: str
    query: str
