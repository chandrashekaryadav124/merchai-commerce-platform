import re
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.deps import (
    get_current_user,
    get_current_user_and_token,
    get_optional_user_and_token,
)
from app.db.session import get_db
from app.models.orders import SellerOrder
from app.models.products import Product, ProductKnowledge
from app.models.sellers import Seller, SellerProduct
from app.models.users import AppUser
from app.schemas.ai import (
    ChatConversationRequest,
    ChatConversationResponse,
    ConversationRenameRequest,
    GenerateListingReq,
    Phase2HealthStatus,
    RAGQueryReq,
    SellerAdvisorReq,
    ShoppingAssistantReq,
)
from app.services.genai_service import generate_listing_copilot
from app.services.ml_service import get_demand_forecast
from app.services.phase2_rag_service import (
    archive_conversation,
    check_phase2_connectivity,
    get_conversation_messages,
    list_conversations,
    rename_conversation,
    send_role_based_chat,
)

router = APIRouter()

SHOPPING_STOP_WORDS = {
    "find", "me", "some", "a", "an", "the", "show", "buy", "recommend", "suggest",
    "looking", "for", "i", "want", "need", "under", "below", "budget", "around",
    "price", "within", "less", "than", "please", "can", "you", "give", "get", "good",
    "best", "top", "products", "items", "in", "with", "and", "or",
}


def _authorize_seller_storefront(
    db: Session,
    current_user: AppUser,
    seller_id: str,
) -> Seller:
    """
    Enforces strict storefront-level authorization in SQL, supporting sellers
    who own multiple storefronts as well as administrator oversight.
    """
    role = (current_user.role or "").strip().lower()
    clean_seller_id = (seller_id or "").strip()
    if not clean_seller_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="seller_id is required.")

    if role == "seller":
        seller = (
            db.query(Seller)
            .filter(
                Seller.seller_id == clean_seller_id,
                Seller.user_id == current_user.user_id,
            )
            .first()
        )
        if not seller:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Sellers can only access AI insights for their own registered storefront.",
            )
        if (seller.approval_status or "").lower() != "approved":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Storefront '{seller.seller_id}' status is '{seller.approval_status}'.",
            )
        return seller

    if role == "admin":
        seller = db.query(Seller).filter(Seller.seller_id == clean_seller_id).first()
        if not seller:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Seller storefront '{clean_seller_id}' not found.",
            )
        return seller

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Access denied: Only sellers and administrators can access seller AI services.",
    )


def _get_storefront_sql_summary(db: Session, seller: Seller) -> Dict[str, Any]:
    """Computes SQL-scoped storefront telemetry strictly for seller.seller_id."""
    seller_products = (
        db.query(SellerProduct)
        .filter(SellerProduct.seller_id == seller.seller_id)
        .all()
    )
    active_products = sum(
        1 for sp in seller_products if (sp.listing_status or "active").lower() == "active"
    )
    low_stock_count = sum(
        1
        for sp in seller_products
        if (sp.stock_quantity or 0) > 0
        and (sp.stock_quantity or 0) <= (sp.low_stock_threshold or 10)
    )
    out_of_stock_count = sum(1 for sp in seller_products if (sp.stock_quantity or 0) <= 0)

    order_stats = (
        db.query(
            func.count(SellerOrder.seller_order_id),
            func.coalesce(func.sum(SellerOrder.subtotal), 0.0),
        )
        .filter(
            SellerOrder.seller_id == seller.seller_id,
            func.lower(func.coalesce(SellerOrder.status, "")) != "cancelled",
        )
        .first()
    )
    total_orders = int(order_stats[0] or 0) if order_stats else 0
    gross_revenue = float(order_stats[1] or 0.0) if order_stats else 0.0

    return {
        "seller_id": seller.seller_id,
        "store_name": seller.store_name,
        "total_skus": len(seller_products),
        "active_products": active_products,
        "low_stock_count": low_stock_count,
        "out_of_stock_count": out_of_stock_count,
        "total_orders": total_orders,
        "gross_revenue": round(gross_revenue, 2),
    }


def _get_storefront_knowledge_docs(
    db: Session,
    seller_id: str,
    query_text: str,
    limit: int = 5,
) -> List[str]:
    """
    Retrieves ProductKnowledge records strictly scoped to products sold by seller_id.
    """
    base_query = (
        db.query(ProductKnowledge)
        .join(SellerProduct, SellerProduct.product_id == ProductKnowledge.product_id)
        .filter(SellerProduct.seller_id == seller_id)
    )

    tokens = [
        t for t in re.findall(r"[a-zA-Z0-9]+", query_text.lower())
        if len(t) > 2 and t not in SHOPPING_STOP_WORDS
    ]
    if tokens:
        conditions = []
        for term in tokens[:6]:
            conditions.append(ProductKnowledge.title.ilike(f"%{term}%"))
            conditions.append(ProductKnowledge.content.ilike(f"%{term}%"))
            conditions.append(ProductKnowledge.product_name.ilike(f"%{term}%"))
        matched = base_query.filter(or_(*conditions)).limit(limit).all()
    else:
        matched = []

    if not matched:
        matched = base_query.limit(limit).all()

    citations: List[str] = []
    for doc in matched:
        title = doc.title or doc.product_name or doc.knowledge_type or "Product Knowledge"
        snippet = (doc.content or "").strip()
        ref = f" [{doc.source_reference}]" if doc.source_reference else ""
        if snippet:
            citations.append(f"{title}{ref}: {snippet[:200]}")
        else:
            citations.append(f"{title}{ref}")
    return citations


def _format_rag_sources(sources: Any) -> List[str]:
    formatted: List[str] = []
    for src in sources or []:
        if isinstance(src, str):
            formatted.append(src)
        elif isinstance(src, dict):
            label = (
                src.get("source")
                or src.get("title")
                or src.get("document")
                or src.get("type")
                or "Knowledge Source"
            )
            page = src.get("page")
            formatted.append(f"{label} (Page {page})" if page is not None else str(label))
    return formatted


@router.post("/generate-listing")
def generate_listing_endpoint(
    req: GenerateListingReq,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    role = (current_user.role or "").strip().lower()
    if role not in ("seller", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Only approved sellers and administrators can generate product listings.",
        )
    if role == "seller":
        approved_store = (
            db.query(Seller)
            .filter(
                Seller.user_id == current_user.user_id,
                Seller.approval_status == "approved",
            )
            .first()
        )
        if not approved_store:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: An approved seller storefront is required to generate product listings.",
            )

    if not req.seed_text or not req.seed_text.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Seed text is required.")

    return generate_listing_copilot(req.seed_text, req.category_name or "General")


@router.post("/shopping-assistant", deprecated=True)
def shopping_assistant_endpoint(
    req: ShoppingAssistantReq,
    response: Response,
    user_and_token=Depends(get_optional_user_and_token),
    db: Session = Depends(get_db),
):
    """
    Deprecated legacy endpoint retained for backwards compatibility.
    Queries real active catalog inventory from the database instead of hardcoded claims.
    New clients should use POST /api/v1/ai/chat.
    """
    response.headers["X-Deprecated"] = "true"
    response.headers["X-Replacement-Endpoint"] = "/api/v1/ai/chat"

    clean_query = (req.user_query or "").strip()
    if not clean_query:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User query is required.")

    tokens = [
        t for t in re.findall(r"[a-zA-Z0-9]+", clean_query.lower())
        if len(t) > 2 and t not in SHOPPING_STOP_WORDS and not t.isdigit()
    ]

    query = db.query(Product).filter(or_(Product.stock_quantity.is_(None), Product.stock_quantity > 0))
    if req.budget is not None:
        query = query.filter(Product.price <= float(req.budget))

    if tokens:
        conditions = []
        for term in tokens[:6]:
            conditions.append(Product.product_name.ilike(f"%{term}%"))
            conditions.append(Product.category.ilike(f"%{term}%"))
            conditions.append(Product.subcategory.ilike(f"%{term}%"))
            conditions.append(Product.brand.ilike(f"%{term}%"))
        query = query.filter(or_(*conditions))

    products = (
        query.order_by(Product.rating_average.is_(None), Product.rating_average.desc())
        .limit(5)
        .all()
    )

    items = [
        {
            "product_id": p.product_id,
            "product_name": p.product_name,
            "category": p.category,
            "brand": p.brand,
            "price": p.price,
            "rating_average": p.rating_average,
            "stock_quantity": p.stock_quantity,
        }
        for p in products
    ]

    budget_val = float(req.budget) if req.budget is not None else None
    summary = (
        f"Found {len(items)} active catalog product(s) matching '{clean_query}'"
        + (f" within ₹{budget_val:,.2f}." if budget_val is not None else ".")
        if items
        else f"No active in-stock products matched '{clean_query}'"
        + (f" within ₹{budget_val:,.2f}." if budget_val is not None else ".")
    )

    return {
        "deprecated": True,
        "replacement_endpoint": "/api/v1/ai/chat",
        "summary": summary,
        "intent": "product_search_and_recommendation",
        "recommended_filters": {
            "max_price": budget_val,
            "location": req.location or "Bengaluru",
            "min_rating": 4.0,
        },
        "recommended_products": items,
        "ai_advice": "Results are retrieved directly from verified catalog stock; use POST /api/v1/ai/chat for conversational RAG assistance.",
    }


@router.post("/seller-advisor")
def seller_advisor_endpoint(
    req: SellerAdvisorReq,
    user_and_token=Depends(get_current_user_and_token),
    db: Session = Depends(get_db),
):
    current_user, token = user_and_token
    seller = _authorize_seller_storefront(db, current_user, req.seller_id)

    question = (req.question or "").strip()
    if not question:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Question is required.")

    verified_metrics = _get_storefront_sql_summary(db, seller)
    rag_res = send_role_based_chat(
        question=question,
        current_user=current_user,
        token=token,
        seller_id=seller.seller_id,
    )

    actionable_steps: List[str] = []
    if verified_metrics["out_of_stock_count"] > 0:
        actionable_steps.append(
            f"Restock {verified_metrics['out_of_stock_count']} out-of-stock SKU(s) in {seller.store_name}."
        )
    if verified_metrics["low_stock_count"] > 0:
        actionable_steps.append(
            f"Review {verified_metrics['low_stock_count']} low-stock SKU(s) approaching reorder threshold."
        )

    return {
        "seller_id": seller.seller_id,
        "store_name": seller.store_name,
        "question": req.question,
        "answer": rag_res.answer,
        "verified_metrics": verified_metrics,
        "actionable_steps": actionable_steps,
        "sources": rag_res.sources,
        "session_id": rag_res.session_id,
        "data_source": "SQL Storefront Telemetry + Phase 2 Hybrid RAG",
    }


@router.get("/demand-forecast/{store_id}")
def demand_forecast_endpoint(
    store_id: str,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    seller = _authorize_seller_storefront(db, current_user, store_id)
    return get_demand_forecast(seller.seller_id)


@router.post("/rag/query")
def rag_query_endpoint(
    req: RAGQueryReq,
    user_and_token=Depends(get_current_user_and_token),
    db: Session = Depends(get_db),
):
    current_user, token = user_and_token
    seller = _authorize_seller_storefront(db, current_user, req.seller_id)

    query = (req.query or "").strip()
    if not query:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Query is required.")

    storefront_docs = _get_storefront_knowledge_docs(db, seller.seller_id, query)
    rag_res = send_role_based_chat(
        question=query,
        current_user=current_user,
        token=token,
        seller_id=seller.seller_id,
    )

    combined_context = storefront_docs + _format_rag_sources(rag_res.sources)
    return {
        "seller_id": seller.seller_id,
        "store_name": seller.store_name,
        "query": req.query,
        "retrieved_context": combined_context,
        "response": rag_res.answer,
        "sources": rag_res.sources,
        "session_id": rag_res.session_id,
    }


def _extract_question(req: ChatConversationRequest) -> str:
    if req.question and req.question.strip():
        return req.question.strip()
    if req.messages:
        user_msgs = [m.content.strip() for m in req.messages if m.role == "user" and m.content.strip()]
        if user_msgs:
            return user_msgs[-1]
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="A non-empty question is required.",
    )


@router.post("/chat", response_model=ChatConversationResponse)
def chat_conversation_endpoint(
    req: ChatConversationRequest,
    user_and_token=Depends(get_optional_user_and_token),
):
    """
    Unified Role-Based Hybrid RAG Chatbot endpoint integrated with Phase 2.
    Selects the Phase 2 endpoint strictly from the server-verified user role
    and forwards the original user JWT for authenticated requests.
    """
    current_user, token = user_and_token
    question = _extract_question(req)
    return send_role_based_chat(
        question=question,
        current_user=current_user,
        token=token,
        session_id=req.session_id,
        order_id=req.order_id,
    )


@router.get("/conversations")
def list_ai_conversations(
    include_archived: Optional[bool] = Query(None),
    limit: Optional[int] = Query(None, ge=1, le=100),
    user_and_token=Depends(get_current_user_and_token),
):
    """Lists conversation sessions belonging to the authenticated user from Phase 2."""
    _, token = user_and_token
    return list_conversations(token=token, include_archived=include_archived, limit=limit)


@router.get("/conversations/{session_id}/messages")
def get_ai_conversation_messages(
    session_id: str,
    user_and_token=Depends(get_current_user_and_token),
):
    """Loads message history for a specific conversation session owned by the authenticated user."""
    _, token = user_and_token
    return get_conversation_messages(token=token, session_id=session_id)


@router.patch("/conversations/{session_id}")
def rename_ai_conversation(
    session_id: str,
    req: ConversationRenameRequest,
    user_and_token=Depends(get_current_user_and_token),
):
    """Renames a conversation session owned by the authenticated user."""
    _, token = user_and_token
    return rename_conversation(token=token, session_id=session_id, title=req.title)


@router.post("/conversations/{session_id}/archive")
def archive_ai_conversation(
    session_id: str,
    user_and_token=Depends(get_current_user_and_token),
):
    """Archives a conversation session owned by the authenticated user."""
    _, token = user_and_token
    return archive_conversation(token=token, session_id=session_id)


@router.get("/health", response_model=Phase2HealthStatus)
def phase2_rag_health_check(
    user_and_token=Depends(get_current_user_and_token),
):
    """
    Admin-only connectivity diagnostic for the Phase 2 Hybrid RAG microservice.
    """
    current_user, token = user_and_token
    if (current_user.role or "").strip().lower() != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Only administrators can inspect AI service connectivity.",
        )
    return check_phase2_connectivity(token=token)
