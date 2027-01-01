import json
import logging
import re
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from app.shopping_agent.config import get_shopping_agent_llm
from app.shopping_agent.prompts import (
    INTENT_AND_PARAM_EXTRACTION_PROMPT,
    RESPONSE_GENERATION_PROMPT,
)
from app.shopping_agent.state import AgentRuntimeContext, ShoppingAgentState
from app.shopping_agent.tools import (
    analyze_product_reviews_tool,
    compare_products_tool,
    get_customer_preferences_tool,
    get_product_details_tool,
    query_policy_and_orders_rag_tool,
    search_products_tool,
)

logger = logging.getLogger(__name__)

VALID_INTENTS = {
    "product_search",
    "product_details",
    "review_analysis",
    "product_comparison",
    "personalized_recommendation",
    "policy_and_orders_rag",
    "general_clarification",
}


def _get_runtime(config: RunnableConfig) -> AgentRuntimeContext:
    configurable = config.get("configurable", {}) if isinstance(config, dict) else {}
    runtime = configurable.get("runtime")
    if not isinstance(runtime, AgentRuntimeContext):
        raise RuntimeError("Missing AgentRuntimeContext in LangGraph configurable.")
    return runtime


def _extract_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    clean = (raw_text or "").strip()
    if clean.startswith("```"):
        clean = re.sub(r"^```(?:json)?\s*", "", clean)
        clean = re.sub(r"\s*```$", "", clean)
    start = clean.find("{")
    end = clean.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        parsed = json.loads(clean[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


_PRICE_NUMBER_PATTERN = r"\d+(?:,\d+)*(?:\.\d+)?"
_COUNT_WORD_MAP = {"two": 2, "three": 3, "four": 4, "five": 5}


def _extract_requested_limit(low_message: str) -> Optional[int]:
    """Extracts bounded result/comparison counts from prompts like 'top 3 smartphones'."""
    if not low_message:
        return None
    m_num = re.search(
        r"\b(?:top|best|first|compare)\s+(?:the\s+)?(two|three|four|five|\d{1,2})\b",
        low_message,
    )
    if not m_num:
        m_num = re.search(r"\b(two|three|four|five|\d{1,2})\s+(?:top|best)\b", low_message)
    if not m_num:
        return None
    token = m_num.group(1).lower()
    value = _COUNT_WORD_MAP.get(token) if token in _COUNT_WORD_MAP else int(token)
    if 1 <= value <= 10:
        return value
    return None


def _parse_numeric_amount(raw_value: Any) -> Optional[float]:
    """Parse an int/float or formatted currency/number string into a float."""
    if raw_value is None or isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, (int, float)):
        return float(raw_value)
    if isinstance(raw_value, str):
        cleaned = raw_value.strip().lower()
        match = re.fullmatch(rf"(?:rs\.?|inr|₹)?\s*({_PRICE_NUMBER_PATTERN})", cleaned)
        if match:
            return float(match.group(1).replace(",", ""))
    return None


def _heuristic_extract_intent(message: str, context: Dict[str, Any]) -> Dict[str, Any]:
    low = (message or "").lower()

    # Extract explicit product IDs like PRD-123, PROD123, PRD-ACT-001
    explicit_ids = re.findall(r"\b(?:PRD|PROD)[A-Z0-9\-_]{2,}\b", message.upper())
    has_category_compare = bool(
        re.search(
            r"\bcompare\b.*\b(laptop|laptops|smartphone|smartphones|phone|phones|shoe|shoes|watch|watches|headphone|headphones)\b",
            low,
        )
    )
    ctx_pid = context.get("current_product_id") or context.get("product_id")
    if (
        not has_category_compare
        and isinstance(ctx_pid, str)
        and ctx_pid.strip()
        and ctx_pid.strip() not in explicit_ids
    ):
        explicit_ids.append(ctx_pid.strip())

    ctx_pids = context.get("product_ids")
    if isinstance(ctx_pids, list):
        for p in ctx_pids:
            if isinstance(p, str) and p.strip() and p.strip() not in explicit_ids:
                explicit_ids.append(p.strip())

    max_price: Optional[float] = None
    min_price: Optional[float] = None
    m_under = re.search(
        rf"(?:under|below|less than|within|budget(?: of)?)\s*(?:rs\.?|inr|₹)?\s*({_PRICE_NUMBER_PATTERN})",
        low,
    )
    if m_under:
        max_price = _parse_numeric_amount(m_under.group(1))
    m_over = re.search(
        rf"(?:above|over|more than|min(?:imum)?)\s*(?:rs\.?|inr|₹)?\s*({_PRICE_NUMBER_PATTERN})",
        low,
    )
    if m_over:
        min_price = _parse_numeric_amount(m_over.group(1))

    min_rating: Optional[float] = None
    if any(phrase in low for phrase in ("good rating", "good ratings", "high rating", "highly rated", "top rated")):
        min_rating = 4.0

    requested_limit = _extract_requested_limit(low)
    wants_rating_sort = bool(
        min_rating is not None
        or re.search(r"\b(top|best|highest[- ]rated|top[- ]rated)\b", low)
    )

    # Intent rules
    if any(k in low for k in ("return policy", "delivery policy", "shipping policy", "refund policy", "cancellation policy", "policy", "faq", "track my order", "where is my order", "my order status")):
        intent = "policy_and_orders_rag"
    elif any(k in low for k in ("compare", "comparison", " vs ", "versus", "difference between")):
        intent = "product_comparison"
    elif any(k in low for k in ("dislike", "complain", "negative", "pros and cons", "customer review", "reviews", "feedback", "sentiment", "what do customers")):
        intent = "review_analysis"
    elif any(k in low for k in ("based on my preferences", "for me", "my preferences", "my history", "personalized", "taste")):
        intent = "personalized_recommendation"
    elif any(k in low for k in ("features of", "specifications", "specs of", "details of", "tell me about", "this product")) or (len(explicit_ids) == 1 and not any(k in low for k in ("compare", "review", "dislike"))):
        intent = "product_details"
    elif any(k in low for k in ("show", "find", "search", "best", "under", "cheap", "recommend", "looking for", "buy", "phone", "smartphone", "laptop", "shoe", "watch", "headphone")):
        intent = "product_search"
    else:
        intent = "general_clarification"

    # Parse compare product names like "compare X and Y" or "X vs Y"
    product_names: List[str] = []
    if intent == "product_comparison" and not has_category_compare:
        m_vs = re.search(r"compare\s+(.+?)\s+(?:and|vs|versus|with)\s+(.+?)(?:[?.!]|$)", message, re.IGNORECASE)
        if m_vs:
            product_names = [m_vs.group(1).strip(), m_vs.group(2).strip()]

    return {
        "intent": intent,
        "keywords": message.strip(),
        "category": None,
        "brand": None,
        "max_price": max_price,
        "min_price": min_price,
        "min_rating": min_rating,
        "limit": requested_limit,
        "sort_by": "rating" if wants_rating_sort else "relevance",
        "product_ids": explicit_ids,
        "product_names": product_names,
    }


def intent_detection_node(state: ShoppingAgentState, config: RunnableConfig) -> Dict[str, Any]:
    message = state.get("message", "")
    context = state.get("context") or {}
    heuristic = _heuristic_extract_intent(message, context)

    extracted = dict(heuristic)
    try:
        llm = get_shopping_agent_llm(temperature=0.0, max_tokens=600)
        safe_ctx_hint = {
            k: context[k]
            for k in ("current_product_id", "product_id", "product_ids", "product_name")
            if k in context
        }
        user_payload = json.dumps({"message": message, "ui_context": safe_ctx_hint}, ensure_ascii=False)
        resp = llm.invoke(
            [
                SystemMessage(content=INTENT_AND_PARAM_EXTRACTION_PROMPT),
                HumanMessage(content=user_payload),
            ]
        )
        raw_content = getattr(resp, "content", "")
        if isinstance(raw_content, list):
            raw_content = " ".join(str(p) for p in raw_content)
        parsed = _extract_json_object(str(raw_content))
        if parsed:
            llm_intent = str(parsed.get("intent") or "").strip()
            if llm_intent in VALID_INTENTS:
                extracted["intent"] = llm_intent
            for key in ("keywords", "category", "brand"):
                val = parsed.get(key)
                if isinstance(val, str) and val.strip():
                    extracted[key] = val.strip()
            for num_key in ("max_price", "min_price", "min_rating"):
                parsed_num = _parse_numeric_amount(parsed.get(num_key))
                if parsed_num is not None and extracted.get(num_key) is None:
                    extracted[num_key] = parsed_num
            if extracted.get("limit") is None:
                parsed_limit = _parse_numeric_amount(parsed.get("limit"))
                if parsed_limit is not None and 1 <= int(parsed_limit) <= 10:
                    extracted["limit"] = int(parsed_limit)
            for list_key in ("product_ids", "product_names"):
                val = parsed.get(list_key)
                if isinstance(val, list):
                    merged_vals = list(extracted.get(list_key) or [])
                    for entry in val:
                        if isinstance(entry, str) and entry.strip() and entry.strip() not in merged_vals:
                            merged_vals.append(entry.strip())
                    extracted[list_key] = merged_vals
    except Exception as exc:
        logger.warning("Intent detection LLM call fell back to deterministic extractor (%s).", type(exc).__name__)

    return {
        "intent": extracted["intent"],
        "extracted_params": extracted,
    }


def tool_selection_node(state: ShoppingAgentState) -> Dict[str, Any]:
    intent = state.get("intent", "general_clarification")
    params = state.get("extracted_params") or {}

    if intent == "product_search":
        tools = ["search_products_tool"]
    elif intent == "product_details":
        tools = ["get_product_details_tool"]
    elif intent == "review_analysis":
        tools = ["analyze_product_reviews_tool", "get_product_details_tool"]
    elif intent == "product_comparison":
        tools = ["compare_products_tool"]
    elif intent == "personalized_recommendation":
        tools = ["get_customer_preferences_tool", "search_products_tool"]
    elif intent == "policy_and_orders_rag":
        tools = ["query_policy_and_orders_rag_tool"]
    else:
        has_search_hint = bool(
            (params.get("brand") or params.get("category") or params.get("max_price") is not None)
        )
        tools = ["search_products_tool"] if has_search_hint else []

    return {"selected_tools": tools}


def tool_execution_node(state: ShoppingAgentState, config: RunnableConfig) -> Dict[str, Any]:
    runtime = _get_runtime(config)
    selected_tools = state.get("selected_tools") or []
    params = state.get("extracted_params") or {}
    context = state.get("context") or {}
    message = state.get("message", "")

    tool_results: Dict[str, Any] = {}
    tools_used: List[str] = []
    tool_errors: List[str] = []

    pids = params.get("product_ids") or []
    pnames = params.get("product_names") or []
    history = state.get("session_history") or {}
    recent_pids = history.get("recent_product_ids") or []
    target_pid = pids[0] if pids else (context.get("current_product_id") or context.get("product_id"))
    target_pname = pnames[0] if pnames else context.get("product_name")
    referential_followup = bool(
        re.search(r"\b(it|this|that|them|these|those|first|above|same)\b", (message or "").lower())
    )

    for tool_name in selected_tools:
        try:
            if tool_name == "get_customer_preferences_tool":
                tool_results[tool_name] = get_customer_preferences_tool(runtime.db, runtime.current_user)
                tools_used.append(tool_name)

            elif tool_name == "search_products_tool":
                pref_data = tool_results.get("get_customer_preferences_tool") or {}
                search_cat = params.get("category")
                search_brand = params.get("brand")
                search_query = params.get("keywords") or message
                search_sort = (
                    "rating"
                    if (params.get("min_rating") or params.get("sort_by") == "rating")
                    else "relevance"
                )
                search_limit = int(params.get("limit") or 8)
                max_price = params.get("max_price")

                if state.get("intent") == "personalized_recommendation":
                    search_sort = "rating"
                    if pref_data.get("available"):
                        if not search_cat and pref_data.get("preferred_categories"):
                            search_cat = pref_data["preferred_categories"][0]
                        if not search_brand and pref_data.get("preferred_brands"):
                            search_brand = pref_data["preferred_brands"][0]
                        search_query = ""
                    else:
                        search_query = ""

                tool_results[tool_name] = search_products_tool(
                    db=runtime.db,
                    query=search_query,
                    category=search_cat,
                    brand=search_brand,
                    min_price=params.get("min_price"),
                    max_price=max_price,
                    min_rating=params.get("min_rating"),
                    sort_by=search_sort,
                    limit=search_limit,
                )
                tools_used.append(tool_name)

            elif tool_name == "get_product_details_tool":
                det_res = get_product_details_tool(
                    db=runtime.db,
                    product_id=target_pid,
                    product_name=target_pname or (None if target_pid else message),
                )
                if not det_res.get("found") and not target_pid and not target_pname and recent_pids and referential_followup:
                    det_res = get_product_details_tool(db=runtime.db, product_id=recent_pids[0])
                tool_results[tool_name] = det_res
                tools_used.append(tool_name)

            elif tool_name == "analyze_product_reviews_tool":
                rev_res = analyze_product_reviews_tool(
                    db=runtime.db,
                    product_id=target_pid,
                    product_name=target_pname or (None if target_pid else message),
                )
                if not rev_res.get("found") and not target_pid and not target_pname and recent_pids and referential_followup:
                    rev_res = analyze_product_reviews_tool(db=runtime.db, product_id=recent_pids[0])
                tool_results[tool_name] = rev_res
                tools_used.append(tool_name)

            elif tool_name == "compare_products_tool":
                cmp_limit = max(2, min(int(params.get("limit") or 4), 5))
                cmp_sort = (
                    "rating"
                    if (params.get("min_rating") or params.get("sort_by") == "rating")
                    else "relevance"
                )
                if pids:
                    cmp_pids = pids
                elif not pnames and len(recent_pids) >= 2 and referential_followup:
                    cmp_pids = list(recent_pids) if cmp_sort == "rating" else recent_pids[:cmp_limit]
                else:
                    cmp_pids = []
                tool_results[tool_name] = compare_products_tool(
                    db=runtime.db,
                    product_ids=cmp_pids,
                    product_names=pnames,
                    query=params.get("keywords") or message,
                    category=params.get("category"),
                    min_price=params.get("min_price"),
                    max_price=params.get("max_price"),
                    min_rating=params.get("min_rating"),
                    sort_by=cmp_sort,
                    limit=cmp_limit,
                )
                tools_used.append(tool_name)

            elif tool_name == "query_policy_and_orders_rag_tool":
                tool_results[tool_name] = query_policy_and_orders_rag_tool(
                    question=message,
                    current_user=runtime.current_user,
                    token=runtime.token,
                    session_id=state.get("rag_session_id"),
                    db=runtime.db,
                )
                tools_used.append(tool_name)

        except HTTPException:
            raise
        except Exception as exc:
            logger.warning("Shopping agent tool '%s' failed (%s).", tool_name, type(exc).__name__)
            tool_errors.append(f"{tool_name} failed safely ({type(exc).__name__}).")
            tool_results[tool_name] = {"error": "Tool execution failed safely."}

    return {
        "tool_results": tool_results,
        "tools_used": tools_used,
        "validation_warnings": tool_errors,
    }


def result_validation_node(state: ShoppingAgentState) -> Dict[str, Any]:
    tool_results = state.get("tool_results") or {}
    warnings = list(state.get("validation_warnings") or [])
    validated_data: Dict[str, Any] = {}
    products_out: List[Dict[str, Any]] = []
    seen_pids = set()
    comparison_out: Optional[Dict[str, Any]] = None
    review_out: Optional[Dict[str, Any]] = None
    sources_out: List[Any] = []
    session_id = state.get("session_id", "")
    rag_session_id = state.get("rag_session_id")
    rag_session_verified = False
    status_val = "ok"
    error_val: Optional[str] = None

    if "search_products_tool" in tool_results:
        sr = tool_results["search_products_tool"]
        if sr.get("error"):
            status_val = "degraded"
            error_val = sr["error"]
        else:
            valid_items = [p for p in sr.get("products", []) if p.get("is_available")]
            validated_data["search_results"] = {
                "found": len(valid_items) > 0,
                "total_matched": len(valid_items),
                "products": valid_items,
                "filters_applied": sr.get("filters_applied"),
            }
            for p in valid_items:
                if p["product_id"] not in seen_pids:
                    seen_pids.add(p["product_id"])
                    products_out.append(p)

    if "get_product_details_tool" in tool_results:
        dr = tool_results["get_product_details_tool"]
        if dr.get("error"):
            status_val = "degraded"
            error_val = dr["error"]
        else:
            validated_data["product_details"] = dr
            prod = dr.get("product")
            if prod and prod.get("product_id") not in seen_pids:
                seen_pids.add(prod["product_id"])
                products_out.append(prod)
            if dr.get("unavailable_reason"):
                warnings.append(dr["unavailable_reason"])

    if "analyze_product_reviews_tool" in tool_results:
        rr = tool_results["analyze_product_reviews_tool"]
        if rr.get("error"):
            status_val = "degraded"
            error_val = rr["error"]
        else:
            validated_data["review_analysis"] = rr
            review_out = rr

    if "compare_products_tool" in tool_results:
        cr = tool_results["compare_products_tool"]
        if cr.get("error"):
            status_val = "degraded"
            error_val = cr["error"]
        else:
            validated_data["comparison"] = cr
            comparison_out = {
                "found": cr.get("found", False),
                "comparison_table": cr.get("comparison_table", []),
                "highlights": cr.get("highlights", {}),
                "reason": cr.get("reason"),
            }
            for p in cr.get("products", []):
                if p["product_id"] not in seen_pids:
                    seen_pids.add(p["product_id"])
                    products_out.append(p)

    if "get_customer_preferences_tool" in tool_results:
        pr = tool_results["get_customer_preferences_tool"]
        validated_data["customer_preferences"] = pr
        if not pr.get("available"):
            warnings.append(pr.get("reason", "Customer preference history unavailable."))

    if "query_policy_and_orders_rag_tool" in tool_results:
        rag = tool_results["query_policy_and_orders_rag_tool"]
        validated_data["rag_response"] = rag
        sources_out = list(rag.get("sources") or [])
        if rag.get("ok"):
            if rag.get("session_id"):
                rag_session_id = str(rag["session_id"])
                rag_session_verified = True
            if (
                _is_order_status_question(state.get("message", ""))
                and rag.get("orders")
                and not any(isinstance(s, dict) and s.get("type") == "structured_data" for s in sources_out)
            ):
                sources_out.append({"type": "structured_data", "source": "Authorized application database"})
        else:
            status_val = "degraded"
            error_val = str(rag.get("error") or "Policy & order RAG service is temporarily unavailable.")
            warnings.append(error_val)

    return {
        "validated_data": validated_data,
        "validation_warnings": warnings,
        "products": products_out,
        "comparison": comparison_out,
        "review_analysis": review_out,
        "sources": sources_out,
        "session_id": session_id,
        "rag_session_id": rag_session_id,
        "rag_session_verified": rag_session_verified,
        "status": status_val,
        "error": error_val,
    }


def _is_order_status_question(message: str) -> bool:
    return bool(
        re.search(r"\b(order|orders|track|tracking|shipment|delivery status)\b", (message or "").lower())
    )


def _format_local_orders_answer(orders: List[Dict[str, Any]]) -> str:
    lines: List[str] = []
    for order in orders:
        oid = order.get("order_id") or "Unknown"
        status_text = order.get("order_status") or "Unknown"
        delivery_status = order.get("delivery_status")
        if delivery_status and str(delivery_status).lower() != str(status_text).lower():
            status_text = f"{status_text} (Delivery: {delivery_status})"
        date_text = order.get("order_date") or "N/A"
        shipping_text = order.get("shipping_method") or "Standard"
        amount = order.get("final_amount")
        amount_text = f"₹{amount:,.2f}" if isinstance(amount, (int, float)) else "N/A"
        lines.append(
            f"- **{oid}** | Date: {date_text} | Status: **{status_text}** | Shipping: {shipping_text} | Total: {amount_text}"
        )
    return "\n".join(lines)


def _format_policy_and_orders_answer(message: str, rag: Dict[str, Any]) -> Optional[str]:
    if not isinstance(rag, dict) or not rag:
        return None

    if rag.get("ok") and rag.get("answer"):
        answer_text = str(rag["answer"]).strip()
        local_orders = rag.get("orders") or []
        sources = rag.get("sources") or []
        has_phase2_sql = any(isinstance(s, dict) and s.get("type") == "structured_data" for s in sources)
        mentions_local_order = any(
            isinstance(o.get("order_id"), str) and o["order_id"] in answer_text
            for o in local_orders
        )
        if _is_order_status_question(message) and local_orders and not has_phase2_sql and not mentions_local_order:
            return f"{answer_text}\n\n### Your Recent Orders\n{_format_local_orders_answer(local_orders)}"
        return answer_text

    rag_error = str(
        rag.get("error") or "Our policy and order assistant is temporarily unavailable. Please try again shortly."
    )
    parts: List[str] = []
    if rag.get("orders_checked"):
        local_orders = rag.get("orders") or []
        if local_orders:
            parts.append(f"### Your Recent Orders\n{_format_local_orders_answer(local_orders)}")
        else:
            parts.append("No orders were found for your customer account.")
    parts.append(f"Return policy and FAQ retrieval is currently unavailable: {rag_error}")
    return "\n\n".join(parts)


def _build_grounded_fallback_answer(state: ShoppingAgentState) -> str:
    intent = state.get("intent", "general_clarification")
    validated = state.get("validated_data") or {}
    products = state.get("products") or []

    if intent == "policy_and_orders_rag":
        rag = validated.get("rag_response") or {}
        formatted = _format_policy_and_orders_answer(state.get("message", ""), rag)
        if formatted:
            return formatted
        return "Our policy and order assistant is temporarily unavailable. Please try again shortly."

    if intent == "review_analysis":
        rev = validated.get("review_analysis") or {}
        if not rev.get("found"):
            return "I could not find a matching product to analyze customer reviews."
        if rev.get("total_reviews", 0) == 0:
            return f"There are currently no written customer review records for **{rev.get('product_name')}**."
        neg_themes = ", ".join(rev.get("negative_themes") or []) or "none identified"
        pos_themes = ", ".join(rev.get("positive_themes") or []) or "none identified"
        return (
            f"Based on **{rev['total_reviews']}** verified database reviews for **{rev['product_name']}** "
            f"(average rating: **{rev.get('average_rating')}**/5):\n"
            f"- **Positive themes:** {pos_themes}\n"
            f"- **Negative / dislike themes:** {neg_themes}"
        )

    if intent == "product_comparison":
        comp = validated.get("comparison") or {}
        if not comp.get("found"):
            return comp.get("reason") or "I need at least two matching products in our catalog to compare."
        lines = ["Here is a verified side-by-side comparison from our catalog:"]
        for row in comp.get("comparison_table", []):
            lines.append(
                f"- **{row['product_name']}** ({row.get('brand') or 'Brand N/A'}): "
                f"₹{row.get('effective_price')}, Rating: {row.get('rating_average') or 'N/A'}, "
                f"Stock: {row.get('stock_quantity')}"
            )
        return "\n".join(lines)

    if products:
        lines = [f"Found **{len(products)}** verified matching product(s):"]
        for p in products[:5]:
            avail = f"In stock ({p['stock_quantity']})" if p.get("is_available") else "Currently unavailable"
            lines.append(
                f"- **{p['product_name']}** — ₹{p.get('effective_price')} | Rating: {p.get('rating_average') or 'N/A'} | {avail}"
            )
        return "\n".join(lines)

    if intent == "general_clarification":
        return (
            "I can help you search products, inspect specs, analyze customer reviews, compare items, "
            "give personalized suggestions, or answer return and delivery policy questions."
        )

    return "No matching active in-stock products or records were found in the catalog for your request."


def response_generation_node(state: ShoppingAgentState) -> Dict[str, Any]:
    validated = state.get("validated_data") or {}
    rag = validated.get("rag_response")

    # Handle policy/order RAG deterministically so verified Phase 2 answers or local orders
    # are never overwritten or masked by a generic LLM apology on upstream outage.
    if state.get("intent") == "policy_and_orders_rag" and isinstance(rag, dict):
        deterministic_answer = _format_policy_and_orders_answer(state.get("message", ""), rag)
        if deterministic_answer is not None:
            return {
                "answer": deterministic_answer,
                "status": state.get("status", "ok"),
                "error": state.get("error"),
            }

    # Build compact, sanitized JSON payload for ChatGroq grounded synthesis
    compact_context = {
        "intent": state.get("intent"),
        "validation_warnings": state.get("validation_warnings") or [],
        "validated_data": validated,
    }

    try:
        llm = get_shopping_agent_llm(temperature=0.2, max_tokens=1500)
        prompt_body = json.dumps(
            {
                "customer_question": state.get("message", ""),
                "verified_tool_context": compact_context,
            },
            ensure_ascii=False,
            default=str,
        )
        resp = llm.invoke(
            [
                SystemMessage(content=RESPONSE_GENERATION_PROMPT),
                HumanMessage(content=prompt_body),
            ]
        )
        answer_text = getattr(resp, "content", "")
        if isinstance(answer_text, list):
            answer_text = " ".join(str(part) for part in answer_text)
        clean_answer = str(answer_text).strip()
        if clean_answer:
            return {
                "answer": clean_answer,
                "status": state.get("status", "ok"),
                "error": state.get("error"),
            }
    except Exception as exc:
        logger.warning("Response generation LLM call fell back to grounded template (%s).", type(exc).__name__)
        return {
            "answer": _build_grounded_fallback_answer(state),
            "status": "degraded",
            "error": state.get("error") or f"LLM synthesis degraded ({type(exc).__name__}); returned verified catalog summary.",
        }

    return {
        "answer": _build_grounded_fallback_answer(state),
        "status": state.get("status", "ok"),
        "error": state.get("error"),
    }
