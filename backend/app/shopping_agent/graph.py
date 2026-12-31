import uuid
from typing import Any, Dict, Optional
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.models.users import AppUser
from app.shopping_agent.schemas import (
    ShoppingAgentChatRequest,
    ShoppingAgentChatResponse,
    ShoppingProductCard,
)
from app.shopping_agent.session_store import (
    resolve_and_bind_sessions,
    update_session_after_turn,
)
from app.shopping_agent.state import AgentRuntimeContext, ShoppingAgentState
from app.shopping_agent.nodes import (
    intent_detection_node,
    response_generation_node,
    result_validation_node,
    tool_execution_node,
    tool_selection_node,
)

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


def build_shopping_agent_graph():
    """Compiles the read-only LangGraph workflow for the AI Shopping Agent."""
    builder = StateGraph(ShoppingAgentState)
    builder.add_node("intent_detection", intent_detection_node)
    builder.add_node("tool_selection", tool_selection_node)
    builder.add_node("tool_execution", tool_execution_node)
    builder.add_node("result_validation", result_validation_node)
    builder.add_node("response_generation", response_generation_node)

    builder.add_edge(START, "intent_detection")
    builder.add_edge("intent_detection", "tool_selection")
    builder.add_edge("tool_selection", "tool_execution")
    builder.add_edge("tool_execution", "result_validation")
    builder.add_edge("result_validation", "response_generation")
    builder.add_edge("response_generation", END)

    return builder.compile()


_compiled_graph = build_shopping_agent_graph()


def run_shopping_agent(
    db: Session,
    req: ShoppingAgentChatRequest,
    current_user: AppUser,
    token: str,
) -> ShoppingAgentChatResponse:
    """Executes the compiled LangGraph Shopping Agent for an authenticated customer."""
    safe_context: Dict[str, Any] = {
        str(k): v
        for k, v in (req.context or {}).items()
        if str(k).strip().lower() not in _FORBIDDEN_CONTEXT_KEYS
    }

    session_id, rag_session_id, session_history = resolve_and_bind_sessions(
        user_id=current_user.user_id,
        requested_session_id=req.session_id,
        requested_rag_session_id=req.rag_session_id,
        new_conversation=bool(req.new_conversation),
    )

    initial_state: ShoppingAgentState = {
        "message": req.message,
        "session_id": session_id,
        "rag_session_id": rag_session_id,
        "rag_session_verified": False,
        "session_history": session_history,
        "user_id": current_user.user_id,
        "role": (current_user.role or "customer").strip().lower(),
        "context": safe_context,
    }

    runtime = AgentRuntimeContext(db=db, current_user=current_user, token=token)
    final_state: ShoppingAgentState = _compiled_graph.invoke(
        initial_state,
        config={"configurable": {"runtime": runtime}},
    )

    final_session_id = final_state.get("session_id") or session_id
    final_rag_session_id = final_state.get("rag_session_id")
    final_rag_verified = bool(final_state.get("rag_session_verified", False))
    final_intent = final_state.get("intent") or "general_clarification"
    final_products = list(final_state.get("products") or [])

    update_session_after_turn(
        user_id=current_user.user_id,
        session_id=final_session_id,
        rag_session_id=final_rag_session_id,
        rag_session_verified=final_rag_verified,
        intent=final_intent,
        message=req.message,
        products=final_products,
    )

    product_cards = [
        ShoppingProductCard(
            product_id=p["product_id"],
            product_name=p["product_name"],
            category=p.get("category"),
            subcategory=p.get("subcategory"),
            brand=p.get("brand"),
            price=p.get("price"),
            selling_price=p.get("selling_price"),
            discount_price=p.get("discount_price"),
            effective_price=p.get("effective_price"),
            rating_average=p.get("rating_average"),
            rating_count=p.get("rating_count"),
            stock_quantity=int(p.get("stock_quantity") or 0),
            listing_status=p.get("listing_status") or "active",
            is_available=bool(p.get("is_available", True)),
            seller_id=p.get("seller_id"),
            store_name=p.get("store_name"),
            image_url=p.get("image_url"),
            images=list(p.get("images") or []),
            description=p.get("description"),
        )
        for p in final_products
    ]

    return ShoppingAgentChatResponse(
        answer=final_state.get("answer") or "",
        session_id=final_session_id,
        rag_session_id=final_rag_session_id,
        intent=final_intent,
        products=product_cards,
        comparison=final_state.get("comparison"),
        review_analysis=final_state.get("review_analysis"),
        sources=list(final_state.get("sources") or []),
        tools_used=list(final_state.get("tools_used") or []),
        status=final_state.get("status") or "ok",
        error=final_state.get("error"),
    )
