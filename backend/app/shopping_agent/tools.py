import logging
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException
from sqlalchemy import exists, or_
from sqlalchemy.orm import Session

from app.api.v1.endpoints.products import enrich_product_response
from app.models.customer_account import CustomerProfile, CustomerReview, ReviewText
from app.models.logistics import Shipment
from app.models.orders import Order, OrderItem, SellerOrder
from app.models.products import Product, ProductImage, ProductKnowledge
from app.models.sellers import Seller, SellerProduct
from app.models.users import AppUser
from app.services.customer_account_service import resolve_customer_ids
from app.services.order_status_sync import derive_parent_order_status
from app.services.phase2_rag_service import send_role_based_chat

logger = logging.getLogger(__name__)

_SEARCH_STOP_WORDS = {
    "a", "an", "and", "are", "about", "all", "any", "based", "best", "between",
    "buy", "can", "cheap", "compare", "comparison", "dislike", "does", "explain",
    "feature", "features", "feedback", "find", "for", "from", "get", "give",
    "good", "great", "have", "help", "highest", "how", "i", "in", "info",
    "information", "is", "it", "item", "items", "like", "list", "looking", "me",
    "more", "most", "my", "need", "of", "on", "or", "order", "orders", "please",
    "policy", "price", "prices", "product", "products", "rated", "rating",
    "ratings", "recommend", "recommendation", "recommendations", "review",
    "reviews", "rs", "inr", "search", "sell", "show", "some", "tell", "than",
    "that", "the", "their", "these", "this", "those", "three", "to", "top", "two",
    "four", "five", "under", "below", "less", "above", "over", "vs", "versus", "want", "what",
    "which", "with", "you", "your",
}

_THEME_STOP_WORDS = _SEARCH_STOP_WORDS | {
    "very", "really", "just", "was", "were", "been", "had", "has", "not", "but",
    "too", "only", "also", "nice", "bad", "poor", "awesome", "terrible", "okay",
    "ok", "product", "bought", "using", "after", "days", "month", "weeks",
}

_SYNONYM_EXPANSIONS: Dict[str, List[str]] = {
    "smartphones": ["smartphone"],
    "smartphone": ["smartphone"],
    "phones": ["phone", "smartphone"],
    "phone": ["phone", "smartphone"],
    "mobiles": ["smartphone", "phone"],
    "laptops": ["laptop", "notebook"],
    "shoes": ["shoe", "footwear", "sneaker"],
    "headphones": ["headphone", "earphone", "earbud"],
    "earbuds": ["earbud", "headphone"],
}


def _singularize_and_expand(token: str) -> List[str]:
    clean = token.lower().strip()
    if not clean:
        return []
    if clean in _SYNONYM_EXPANSIONS:
        return _SYNONYM_EXPANSIONS[clean]
    variants = [clean]
    if len(clean) > 4 and clean.endswith("ies"):
        variants.append(clean[:-3] + "y")
    elif len(clean) > 3 and clean.endswith("s") and not clean.endswith("ss"):
        variants.append(clean[:-1])
    return variants


def _tokenize_search_query(text: str) -> List[str]:
    raw_tokens = re.findall(r"[a-zA-Z0-9]+", (text or "").lower())
    filtered: List[str] = []
    for tok in raw_tokens:
        if len(tok) <= 1 or tok in _SEARCH_STOP_WORDS:
            continue
        if tok.isdigit():
            continue
        filtered.append(tok)
    return filtered[:8]


def _load_product_context(
    db: Session, product_ids: List[str]
) -> Tuple[Dict[str, SellerProduct], Dict[str, Seller], Dict[str, List[str]], Dict[str, List[Dict[str, Any]]]]:
    if not product_ids:
        return {}, {}, {}, {}

    sps = db.query(SellerProduct).filter(SellerProduct.product_id.in_(product_ids)).all()
    sp_map: Dict[str, SellerProduct] = {}
    for sp in sps:
        existing = sp_map.get(sp.product_id)
        if existing is None or (sp.listing_status == "active" and existing.listing_status != "active"):
            sp_map[sp.product_id] = sp

    seller_ids = list({sp.seller_id for sp in sp_map.values() if sp.seller_id})
    sellers = db.query(Seller).filter(Seller.seller_id.in_(seller_ids)).all() if seller_ids else []
    seller_map = {s.seller_id: s for s in sellers}

    imgs = db.query(ProductImage).filter(ProductImage.product_id.in_(product_ids)).all()
    img_map: Dict[str, List[str]] = {}
    for img in imgs:
        if img.image_path:
            bucket = img_map.setdefault(img.product_id, [])
            if (img.image_type or "").lower() == "primary":
                bucket.insert(0, img.image_path)
            else:
                bucket.append(img.image_path)

    pks = db.query(ProductKnowledge).filter(ProductKnowledge.product_id.in_(product_ids)).all()
    pk_map: Dict[str, List[Dict[str, Any]]] = {}
    for pk in pks:
        if pk.content:
            pk_map.setdefault(pk.product_id, []).append(
                {
                    "title": pk.title or pk.knowledge_type or "Product Info",
                    "type": pk.knowledge_type or "description",
                    "content": pk.content.strip(),
                }
            )

    return sp_map, seller_map, img_map, pk_map


def _serialize_product(
    product: Product,
    sp: Optional[SellerProduct],
    seller: Optional[Seller],
    images: List[str],
    knowledge_entries: List[Dict[str, Any]],
) -> Dict[str, Any]:
    primary_desc = knowledge_entries[0]["content"] if knowledge_entries else product.description
    enriched = enrich_product_response(
        product=product,
        sp=sp,
        seller=seller,
        images=images,
        description=primary_desc,
    )

    listing_status = (sp.listing_status or "active").lower() if sp else "active"
    stock_qty = int(enriched.stock_quantity or 0)
    seller_approved = True if seller is None else ((seller.approval_status or "").lower() == "approved")
    is_available = (listing_status == "active") and (stock_qty > 0) and seller_approved

    base_price = float(enriched.price) if enriched.price is not None else None
    selling_price = float(enriched.selling_price) if enriched.selling_price is not None else base_price
    discount_price = float(enriched.discount_price) if enriched.discount_price is not None else None

    if discount_price is not None and discount_price > 0 and (selling_price is None or discount_price <= selling_price):
        effective_price = discount_price
    else:
        effective_price = selling_price

    return {
        "product_id": enriched.product_id,
        "product_name": enriched.product_name,
        "category": enriched.category,
        "subcategory": enriched.subcategory,
        "brand": enriched.brand,
        "price": base_price,
        "selling_price": selling_price,
        "discount_price": discount_price,
        "effective_price": effective_price,
        "rating_average": float(enriched.rating_average) if enriched.rating_average is not None else None,
        "rating_count": int(enriched.rating_count or 0),
        "stock_quantity": stock_qty,
        "listing_status": listing_status,
        "is_available": is_available,
        "seller_id": enriched.seller_id,
        "store_name": enriched.store_name,
        "sku": enriched.sku,
        "image_url": enriched.image_url,
        "images": enriched.images,
        "description": enriched.description,
        "knowledge_entries": knowledge_entries[:5],
    }


def search_products_tool(
    db: Session,
    query: str = "",
    category: Optional[str] = None,
    brand: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    min_rating: Optional[float] = None,
    sort_by: str = "relevance",
    limit: int = 8,
) -> Dict[str, Any]:
    """
    Read-only catalog search across Product, SellerProduct, Seller, ProductImage, and ProductKnowledge.
    Excludes inactive, out-of-stock, or unapproved-seller listings from purchasable recommendations.
    """
    safe_limit = max(1, min(int(limit or 8), 20))

    inactive_exists = exists().where(
        SellerProduct.product_id == Product.product_id,
        SellerProduct.listing_status.in_(["removed", "paused", "draft"]),
    )
    sql_query = db.query(Product).filter(~inactive_exists)

    if category and category.strip():
        cat_terms = [c.strip() for c in category.replace("&", ",").split(",") if c.strip()]
        cat_conds = []
        for term in cat_terms:
            for variant in _singularize_and_expand(term):
                cat_conds.append(Product.category.ilike(f"%{variant}%"))
                cat_conds.append(Product.subcategory.ilike(f"%{variant}%"))
        if cat_conds:
            sql_query = sql_query.filter(or_(*cat_conds))

    if brand and brand.strip():
        clean_brand = brand.strip()
        sql_query = sql_query.filter(
            or_(
                Product.brand.ilike(f"%{clean_brand}%"),
                Product.product_name.ilike(f"%{clean_brand}%"),
            )
        )

    tokens = _tokenize_search_query(query)
    if tokens:
        token_groups = []
        for tok in tokens:
            variants = _singularize_and_expand(tok)
            per_tok = []
            for v in variants:
                per_tok.extend([
                    Product.product_name.ilike(f"%{v}%"),
                    Product.category.ilike(f"%{v}%"),
                    Product.subcategory.ilike(f"%{v}%"),
                    Product.brand.ilike(f"%{v}%"),
                    Product.description.ilike(f"%{v}%"),
                ])
            token_groups.append(or_(*per_tok))
        sql_query = sql_query.filter(*token_groups)

    if min_rating is not None:
        sql_query = sql_query.filter(Product.rating_average >= float(min_rating))

    if sort_by == "price_asc":
        sql_query = sql_query.order_by(Product.price.is_(None), Product.price.asc(), Product.product_id.asc())
    elif sort_by == "price_desc":
        sql_query = sql_query.order_by(Product.price.is_(None), Product.price.desc(), Product.product_id.asc())
    elif sort_by == "rating":
        sql_query = sql_query.order_by(
            Product.rating_average.is_(None),
            Product.rating_average.desc(),
            Product.rating_count.is_(None),
            Product.rating_count.desc(),
            Product.product_id.asc(),
        )
    else:
        sql_query = sql_query.order_by(
            Product.rating_average.is_(None),
            Product.rating_average.desc(),
            Product.product_id.asc(),
        )

    # Fetch bounded candidates so effective seller_products pricing & availability filters remain exact
    candidates = sql_query.limit(100).all()
    if not candidates and tokens and category:
        # Relax category restriction if combined category+keywords matched 0 rows
        relaxed = db.query(Product).filter(~inactive_exists)
        if brand and brand.strip():
            relaxed = relaxed.filter(Product.brand.ilike(f"%{brand.strip()}%"))
        for tok in tokens:
            variants = _singularize_and_expand(tok)
            relaxed = relaxed.filter(
                or_(
                    *[
                        cond
                        for v in variants
                        for cond in (
                            Product.product_name.ilike(f"%{v}%"),
                            Product.category.ilike(f"%{v}%"),
                            Product.subcategory.ilike(f"%{v}%"),
                            Product.brand.ilike(f"%{v}%"),
                        )
                    ]
                )
            )
        candidates = relaxed.limit(100).all()

    cand_ids = [p.product_id for p in candidates]
    sp_map, seller_map, img_map, pk_map = _load_product_context(db, cand_ids)

    results: List[Dict[str, Any]] = []
    for p in candidates:
        sp = sp_map.get(p.product_id)
        seller = seller_map.get(sp.seller_id) if (sp and sp.seller_id) else None
        item = _serialize_product(p, sp, seller, img_map.get(p.product_id, []), pk_map.get(p.product_id, []))

        # Strictly exclude inactive or out-of-stock products from search recommendations
        if not item["is_available"]:
            continue

        eff_price = item["effective_price"]
        if min_price is not None and (eff_price is None or eff_price < float(min_price)):
            continue
        if max_price is not None and (eff_price is None or eff_price > float(max_price)):
            continue

        results.append(item)

    if sort_by == "price_asc":
        results.sort(key=lambda x: (x["effective_price"] is None, x["effective_price"] or 0.0, x["product_id"]))
    elif sort_by == "price_desc":
        results.sort(key=lambda x: (x["effective_price"] is None, -(x["effective_price"] or 0.0), x["product_id"]))
    elif sort_by == "rating":
        results.sort(key=lambda x: (-(x["rating_average"] or 0.0), -(x["rating_count"] or 0), x["product_id"]))

    trimmed = results[:safe_limit]
    return {
        "found": len(trimmed) > 0,
        "total_matched": len(results),
        "products": trimmed,
        "filters_applied": {
            "query": query,
            "category": category,
            "brand": brand,
            "min_price": min_price,
            "max_price": max_price,
            "min_rating": min_rating,
            "sort_by": sort_by,
        },
    }


def _resolve_single_product(
    db: Session,
    product_id: Optional[str] = None,
    product_name: Optional[str] = None,
) -> Optional[Product]:
    if product_id and product_id.strip():
        prod = db.query(Product).filter(Product.product_id == product_id.strip()).first()
        if prod:
            return prod

    if product_name and product_name.strip():
        clean_name = product_name.strip()
        exact = db.query(Product).filter(Product.product_name.ilike(clean_name)).first()
        if exact:
            return exact
        partial = db.query(Product).filter(Product.product_name.ilike(f"%{clean_name}%")).first()
        if partial:
            return partial

        tokens = _tokenize_search_query(clean_name)
        if tokens:
            q = db.query(Product)
            for tok in tokens:
                variants = _singularize_and_expand(tok)
                q = q.filter(
                    or_(
                        *[
                            cond
                            for v in variants
                            for cond in (
                                Product.product_name.ilike(f"%{v}%"),
                                Product.brand.ilike(f"%{v}%"),
                            )
                        ]
                    )
                )
            return q.first()

    return None


def get_product_details_tool(
    db: Session,
    product_id: Optional[str] = None,
    product_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Retrieves full read-only product, active seller listing, attributes, knowledge, and images."""
    product = _resolve_single_product(db, product_id=product_id, product_name=product_name)
    if not product:
        return {"found": False, "product": None, "reason": "Matching product was not found in catalog."}

    sp_map, seller_map, img_map, pk_map = _load_product_context(db, [product.product_id])
    sp = sp_map.get(product.product_id)
    seller = seller_map.get(sp.seller_id) if (sp and sp.seller_id) else None
    item = _serialize_product(
        product,
        sp,
        seller,
        img_map.get(product.product_id, []),
        pk_map.get(product.product_id, []),
    )

    unavailable_reason = None
    if not item["is_available"]:
        if item["listing_status"] != "active":
            unavailable_reason = f"Listing is currently '{item['listing_status']}' and unavailable for purchase."
        elif item["stock_quantity"] <= 0:
            unavailable_reason = "Product is currently out of stock."
        else:
            unavailable_reason = "Seller storefront is not currently active."

    return {
        "found": True,
        "product": item,
        "unavailable_reason": unavailable_reason,
    }


def _extract_review_themes(texts: List[str], max_themes: int = 5) -> List[str]:
    counter: Counter[str] = Counter()
    for text in texts:
        words = set(re.findall(r"[a-zA-Z]{3,}", (text or "").lower()))
        for w in words:
            if w not in _THEME_STOP_WORDS:
                counter[w] += 1
    return [word for word, _ in counter.most_common(max_themes)]


def analyze_product_reviews_tool(
    db: Session,
    product_id: Optional[str] = None,
    product_name: Optional[str] = None,
    limit: int = 25,
) -> Dict[str, Any]:
    """
    Retrieves actual CustomerReview and ReviewText records for a product and summarizes
    verified counts, ratings, positive/negative samples, and common themes without fabrication.
    """
    product = _resolve_single_product(db, product_id=product_id, product_name=product_name)
    if not product:
        return {"found": False, "reason": "Product not found for review analysis."}

    safe_limit = max(1, min(int(limit or 25), 50))
    cr_rows = (
        db.query(CustomerReview)
        .filter(CustomerReview.product_id == product.product_id)
        .limit(200)
        .all()
    )
    rt_rows = (
        db.query(ReviewText)
        .filter(ReviewText.product_id == product.product_id)
        .limit(200)
        .all()
    )

    merged: Dict[str, Dict[str, Any]] = {}
    for cr in cr_rows:
        merged[cr.review_id] = {
            "review_id": cr.review_id,
            "rating": int(cr.rating) if cr.rating is not None else None,
            "sentiment": (cr.review_sentiment or "").strip().lower() or None,
            "title": None,
            "text": None,
            "review_date": cr.review_date,
            "verified_purchase": bool(cr.verified_purchase) if cr.verified_purchase is not None else False,
        }

    for rt in rt_rows:
        entry = merged.setdefault(
            rt.review_id,
            {
                "review_id": rt.review_id,
                "rating": int(rt.rating) if rt.rating is not None else None,
                "sentiment": (rt.review_sentiment or "").strip().lower() or None,
                "title": None,
                "text": None,
                "review_date": rt.review_date,
                "verified_purchase": bool(rt.verified_purchase) if rt.verified_purchase is not None else False,
            },
        )
        if rt.rating is not None and entry["rating"] is None:
            entry["rating"] = int(rt.rating)
        if rt.review_sentiment and not entry["sentiment"]:
            entry["sentiment"] = rt.review_sentiment.strip().lower()
        if rt.review_title:
            entry["title"] = rt.review_title.strip()
        if rt.review_text:
            entry["text"] = rt.review_text.strip()

    all_reviews = list(merged.values())
    if not all_reviews:
        return {
            "found": True,
            "product_id": product.product_id,
            "product_name": product.product_name,
            "total_reviews": 0,
            "average_rating": float(product.rating_average) if product.rating_average is not None else None,
            "catalog_rating_count": int(product.rating_count or 0),
            "rating_distribution": {},
            "sentiment_breakdown": {"positive": 0, "neutral": 0, "negative": 0},
            "positive_themes": [],
            "negative_themes": [],
            "sample_positive_reviews": [],
            "sample_negative_reviews": [],
            "note": "No written customer review records exist in the database for this product yet.",
        }

    ratings = [r["rating"] for r in all_reviews if r["rating"] is not None]
    avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else (
        float(product.rating_average) if product.rating_average is not None else None
    )

    rating_dist = {str(star): sum(1 for r in ratings if r == star) for star in range(1, 6)}
    sentiment_counts = {"positive": 0, "neutral": 0, "negative": 0}
    pos_texts: List[str] = []
    neg_texts: List[str] = []
    pos_samples: List[Dict[str, Any]] = []
    neg_samples: List[Dict[str, Any]] = []

    for r in all_reviews:
        sent = r["sentiment"]
        if sent not in sentiment_counts:
            if r["rating"] is not None:
                sent = "positive" if r["rating"] >= 4 else ("negative" if r["rating"] <= 2 else "neutral")
            else:
                sent = "neutral"
        sentiment_counts[sent] += 1

        combined_text = " ".join(part for part in (r["title"], r["text"]) if part).strip()
        if sent == "positive":
            if combined_text:
                pos_texts.append(combined_text)
            if len(pos_samples) < min(3, safe_limit) and combined_text:
                pos_samples.append(
                    {
                        "rating": r["rating"],
                        "title": r["title"],
                        "text": (r["text"] or "")[:240],
                        "verified_purchase": r["verified_purchase"],
                    }
                )
        elif sent == "negative":
            if combined_text:
                neg_texts.append(combined_text)
            if len(neg_samples) < min(3, safe_limit) and combined_text:
                neg_samples.append(
                    {
                        "rating": r["rating"],
                        "title": r["title"],
                        "text": (r["text"] or "")[:240],
                        "verified_purchase": r["verified_purchase"],
                    }
                )

    return {
        "found": True,
        "product_id": product.product_id,
        "product_name": product.product_name,
        "total_reviews": len(all_reviews),
        "average_rating": avg_rating,
        "rating_distribution": rating_dist,
        "sentiment_breakdown": sentiment_counts,
        "positive_themes": _extract_review_themes(pos_texts),
        "negative_themes": _extract_review_themes(neg_texts),
        "sample_positive_reviews": pos_samples,
        "sample_negative_reviews": neg_samples,
    }


def compare_products_tool(
    db: Session,
    product_ids: Optional[List[str]] = None,
    product_names: Optional[List[str]] = None,
    query: Optional[str] = None,
    category: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    min_rating: Optional[float] = None,
    sort_by: str = "relevance",
    limit: int = 4,
) -> Dict[str, Any]:
    """Compares two or more products across price, brand, category, ratings, stock, and review insights."""
    safe_limit = max(2, min(int(limit or 4), 5))
    resolved_products: List[Dict[str, Any]] = []
    seen_ids = set()

    for pid in product_ids or []:
        detail = get_product_details_tool(db, product_id=pid)
        if detail.get("found") and detail["product"]["product_id"] not in seen_ids:
            prod = detail["product"]
            eff = prod.get("effective_price")
            if min_price is not None and (eff is None or eff < float(min_price)):
                continue
            if max_price is not None and (eff is None or eff > float(max_price)):
                continue
            if min_rating is not None and (prod.get("rating_average") is None or prod["rating_average"] < float(min_rating)):
                continue
            seen_ids.add(prod["product_id"])
            resolved_products.append(prod)

    for pname in product_names or []:
        detail = get_product_details_tool(db, product_name=pname)
        if detail.get("found") and detail["product"]["product_id"] not in seen_ids:
            prod = detail["product"]
            eff = prod.get("effective_price")
            if min_price is not None and (eff is None or eff < float(min_price)):
                continue
            if max_price is not None and (eff is None or eff > float(max_price)):
                continue
            if min_rating is not None and (prod.get("rating_average") is None or prod["rating_average"] < float(min_rating)):
                continue
            seen_ids.add(prod["product_id"])
            resolved_products.append(prod)

    if len(resolved_products) < 2 and (query or category):
        search_res = search_products_tool(
            db,
            query=query or "",
            category=category,
            min_price=min_price,
            max_price=max_price,
            min_rating=min_rating,
            sort_by=sort_by,
            limit=safe_limit,
        )
        for item in search_res.get("products", []):
            if item["product_id"] not in seen_ids:
                seen_ids.add(item["product_id"])
                resolved_products.append(item)
            if len(resolved_products) >= safe_limit:
                break

    if len(resolved_products) < 2:
        return {
            "found": False,
            "products": resolved_products,
            "comparison_table": [],
            "reason": "At least two matching products are required for a comparison.",
        }

    if sort_by == "rating":
        resolved_products.sort(
            key=lambda x: (-(x.get("rating_average") or 0.0), -(x.get("rating_count") or 0), x["product_id"])
        )

    selected = resolved_products[:safe_limit]
    comparison_table: List[Dict[str, Any]] = []
    for prod in selected:
        rev = analyze_product_reviews_tool(db, product_id=prod["product_id"], limit=20)
        comparison_table.append(
            {
                "product_id": prod["product_id"],
                "product_name": prod["product_name"],
                "brand": prod.get("brand"),
                "category": prod.get("category"),
                "effective_price": prod.get("effective_price"),
                "base_price": prod.get("price"),
                "rating_average": prod.get("rating_average"),
                "rating_count": prod.get("rating_count"),
                "stock_quantity": prod.get("stock_quantity"),
                "is_available": prod.get("is_available"),
                "store_name": prod.get("store_name"),
                "total_reviews_analyzed": rev.get("total_reviews", 0),
                "positive_themes": rev.get("positive_themes", []),
                "negative_themes": rev.get("negative_themes", []),
            }
        )

    priced = [row for row in comparison_table if row.get("effective_price") is not None]
    rated = [row for row in comparison_table if row.get("rating_average") is not None]
    highlights = {
        "lowest_price_product": min(priced, key=lambda x: x["effective_price"])["product_name"] if priced else None,
        "highest_rated_product": max(rated, key=lambda x: x["rating_average"])["product_name"] if rated else None,
        "highest_stock_product": max(comparison_table, key=lambda x: x.get("stock_quantity") or 0)["product_name"],
    }

    return {
        "found": True,
        "products": selected,
        "comparison_table": comparison_table,
        "highlights": highlights,
    }


def get_customer_preferences_tool(
    db: Session,
    current_user: Optional[AppUser],
) -> Dict[str, Any]:
    """
    Reads ONLY the currently authenticated customer's non-PII shopping preferences
    from their own orders, order items, profile, and reviews.
    """
    if current_user is None or (current_user.role or "").strip().lower() != "customer":
        return {
            "available": False,
            "reason": "Customer preference history is unavailable for this session.",
        }

    customer_ids = resolve_customer_ids(db, current_user)
    profile = db.query(CustomerProfile).filter(CustomerProfile.customer_id.in_(customer_ids)).first()

    orders = (
        db.query(Order)
        .filter(Order.customer_id.in_(customer_ids))
        .limit(50)
        .all()
    )
    order_ids = [o.order_id for o in orders if o.order_id]

    purchased_items = (
        db.query(OrderItem, Product)
        .join(Product, Product.product_id == OrderItem.product_id)
        .filter(OrderItem.order_id.in_(order_ids))
        .limit(100)
        .all()
        if order_ids
        else []
    )

    reviews = (
        db.query(CustomerReview, Product)
        .join(Product, Product.product_id == CustomerReview.product_id)
        .filter(CustomerReview.customer_id.in_(customer_ids))
        .limit(50)
        .all()
    )

    cat_counts: Counter[str] = Counter()
    brand_counts: Counter[str] = Counter()
    purchased_product_ids: List[str] = []
    spend_points: List[float] = []

    for oi, prod in purchased_items:
        purchased_product_ids.append(prod.product_id)
        if prod.category:
            cat_counts[prod.category] += int(oi.quantity or 1)
        if prod.brand and prod.brand.lower() != "generic":
            brand_counts[prod.brand] += int(oi.quantity or 1)
        if oi.unit_price is not None:
            spend_points.append(float(oi.unit_price))

    for rev, prod in reviews:
        if rev.rating is not None and rev.rating >= 4:
            if prod.category:
                cat_counts[prod.category] += 2
            if prod.brand and prod.brand.lower() != "generic":
                brand_counts[prod.brand] += 2

    if not purchased_items and not reviews:
        return {
            "available": False,
            "reason": "No prior customer orders or reviews found for personalization.",
        }

    avg_item_price = round(sum(spend_points) / len(spend_points), 2) if spend_points else (
        float(profile.average_order_value) if (profile and profile.average_order_value) else None
    )

    return {
        "available": True,
        "loyalty_tier": profile.loyalty_tier if profile else None,
        "customer_segment": profile.customer_segment if profile else None,
        "total_orders": len(orders),
        "preferred_categories": [c for c, _ in cat_counts.most_common(3)],
        "preferred_brands": [b for b, _ in brand_counts.most_common(3)],
        "average_item_spend": avg_item_price,
        "recent_purchased_product_ids": list(dict.fromkeys(purchased_product_ids))[:10],
    }


def _get_customer_recent_orders(
    db: Optional[Session],
    current_user: Optional[AppUser],
    limit: int = 5,
) -> Tuple[bool, List[Dict[str, Any]]]:
    """
    Independently retrieves non-PII recent orders strictly owned by the
    authenticated customer via resolve_customer_ids().
    """
    if (
        db is None
        or current_user is None
        or (current_user.role or "").strip().lower() != "customer"
    ):
        return False, []

    safe_limit = max(1, min(int(limit or 5), 10))
    try:
        customer_ids = resolve_customer_ids(db, current_user)
        if not customer_ids:
            return True, []

        orders = (
            db.query(Order)
            .filter(Order.customer_id.in_(customer_ids))
            .order_by(Order.order_date.is_(None), Order.order_date.desc(), Order.order_id.desc())
            .limit(safe_limit)
            .all()
        )
        if not orders:
            return True, []

        order_ids = [o.order_id for o in orders if o.order_id]
        seller_orders = (
            db.query(SellerOrder).filter(SellerOrder.order_id.in_(order_ids)).all()
            if order_ids
            else []
        )
        so_by_order: Dict[str, List[SellerOrder]] = {}
        for so in seller_orders:
            if so.order_id:
                so_by_order.setdefault(so.order_id, []).append(so)

        shipments = (
            db.query(Shipment).filter(Shipment.order_id.in_(order_ids)).all()
            if order_ids
            else []
        )
        shipment_map: Dict[str, Shipment] = {}
        shps_by_order: Dict[str, List[Shipment]] = {}
        for shp in shipments:
            if shp.order_id:
                if shp.order_id not in shipment_map:
                    shipment_map[shp.order_id] = shp
                shps_by_order.setdefault(shp.order_id, []).append(shp)

        summaries: List[Dict[str, Any]] = []
        for order in orders:
            shp = shipment_map.get(order.order_id)
            effective_status = order.order_status
            if not effective_status or str(effective_status).strip().lower() == "processing":
                derived = derive_parent_order_status(
                    seller_orders=so_by_order.get(order.order_id, []),
                    shipments=shps_by_order.get(order.order_id, []),
                )
                if derived:
                    effective_status = derived
            summaries.append(
                {
                    "order_id": order.order_id,
                    "order_date": order.order_date,
                    "order_status": effective_status,
                    "shipping_method": order.shipping_method,
                    "final_amount": float(order.final_amount) if order.final_amount is not None else None,
                    "delivery_status": shp.delivery_status if shp else None,
                    "expected_delivery_date": shp.expected_delivery_date if shp else None,
                    "actual_delivery_date": shp.actual_delivery_date if shp else None,
                }
            )
        return True, summaries
    except Exception as exc:
        logger.warning("Customer local order lookup failed safely (%s).", type(exc).__name__)
        return False, []


def query_policy_and_orders_rag_tool(
    question: str,
    current_user: Optional[AppUser],
    token: Optional[str],
    session_id: Optional[str] = None,
    db: Optional[Session] = None,
) -> Dict[str, Any]:
    """
    Delegates policy and FAQ retrieval to Phase 2 Hybrid RAG via send_role_based_chat
    with JWT forwarding, while independently resolving customer-scoped order status
    from the local database when db is supplied.
    """
    try:
        rag_resp = send_role_based_chat(
            question=question,
            current_user=current_user,
            token=token,
            session_id=session_id,
        )
        orders_checked, local_orders = _get_customer_recent_orders(
            db=db,
            current_user=current_user,
        )
        return {
            "ok": True,
            "answer": rag_resp.answer,
            "session_id": rag_resp.session_id,
            "sources": rag_resp.sources,
            "found_context": rag_resp.found_context,
            "role": rag_resp.role,
            "orders_checked": orders_checked,
            "orders": local_orders,
        }
    except HTTPException as exc:
        # Preserve authentication/authorization errors; degrade gracefully on upstream outage
        if exc.status_code in (401, 403):
            raise
        logger.warning(
            "Phase 2 policy/order RAG call failed (status=%s).",
            exc.status_code,
        )
        orders_checked, local_orders = _get_customer_recent_orders(
            db=db,
            current_user=current_user,
        )
        return {
            "ok": False,
            "answer": "",
            "sources": (
                [{"type": "structured_data", "source": "Authorized application database"}]
                if local_orders
                else []
            ),
            "found_context": bool(local_orders),
            "error": exc.detail,
            "status_code": exc.status_code,
            "orders_checked": orders_checked,
            "orders": local_orders,
        }
