import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user_and_token
from app.db.session import get_db
from app.shopping_agent.config import get_shopping_agent_config
from app.shopping_agent.graph import run_shopping_agent
from app.shopping_agent.schemas import (
    ShoppingAgentChatRequest,
    ShoppingAgentChatResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/chat", response_model=ShoppingAgentChatResponse)
def shopping_agent_chat(
    req: ShoppingAgentChatRequest,
    user_and_token=Depends(get_current_user_and_token),
    db: Session = Depends(get_db),
):
    """
    Read-only LangGraph AI Shopping Agent endpoint (Milestone 2 V1).
    Restricted strictly to authenticated customer accounts and controlled by SHOPPING_AGENT_ENABLED.
    """
    current_user, token = user_and_token
    verified_role = (current_user.role or "").strip().lower()
    if verified_role != "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. The AI Shopping Agent is restricted to customer accounts.",
        )

    cfg = get_shopping_agent_config()
    if not cfg.enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Shopping Agent is currently disabled.",
        )

    if not cfg.groq_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Shopping Agent is temporarily unavailable: Groq API key is not configured.",
        )

    try:
        return run_shopping_agent(db=db, req=req, current_user=current_user, token=token)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("AI Shopping Agent execution failed (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="AI Shopping Agent encountered an unexpected error. Please try again shortly.",
        )
