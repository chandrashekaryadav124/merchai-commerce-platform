from typing import Dict, Any


def generate_listing_copilot(seed_text: str, category_name: str = "General") -> Dict[str, Any]:
    """
    AI Service layer generating structured product listing draft details for authorized sellers/admins.
    Retained in Phase 1 because Phase 2 Hybrid RAG does not expose a structured listing-draft generator.
    """
    clean_seed = seed_text.strip()
    formatted_name = f"Premium {clean_seed.title()} ({category_name})"

    return {
        "title": formatted_name,
        "category": category_name,
        "description": f"Experience reliable quality with {clean_seed}. Crafted for durability and everyday performance.",
        "seo_tags": [
            clean_seed.lower().replace(" ", "-"),
            category_name.lower().replace(" ", "-"),
            "marketplace-verified",
        ],
        "suggested_price": 1499.00,
        "key_highlights": [
            "Structured marketplace listing draft",
            "Customizable SKU specifications and pricing",
            "Ready for seller catalog review before publishing",
        ],
    }
