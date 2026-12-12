import os
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.security import create_access_token
from app.db.session import Base, get_db
from app.main import app
from app.models.sellers import Seller
from app.models.users import AppUser

engine_test = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine_test)


@pytest.fixture(scope="module")
def db_session():
    Base.metadata.create_all(bind=engine_test)
    db = TestingSessionLocal()
    try:
        db.add_all([
            AppUser(user_id="USR_S1", full_name="Seller One", email="s1@example.com", password_hash="h", role="seller", is_active=True),
            AppUser(user_id="USR_S2", full_name="Seller Two", email="s2@example.com", password_hash="h", role="seller", is_active=True),
            Seller(seller_id="SEL_S1", user_id="USR_S1", store_name="Store 1", store_type="Fashion & Footwear", approval_status="approved"),
            Seller(seller_id="SEL_S2", user_id="USR_S2", store_name="Store 2", store_type="Fashion & Footwear", approval_status="approved"),
        ])
        db.commit()
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine_test)


@pytest.fixture
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _seller_headers(user_id: str) -> dict:
    token = create_access_token(subject=user_id, role="seller")
    return {"Authorization": f"Bearer {token}"}


def test_create_and_edit_preserves_and_updates_multiple_images(client):
    h1 = _seller_headers("USR_S1")
    h2 = _seller_headers("USR_S2")

    # 1. Create product with 3 images (uploaded + external URLs), primary at index 1
    res_create = client.post(
        "/api/v1/sellers/me/products",
        headers=h1,
        json={
            "product_name": "Artisan Running Shoes",
            "category": "Footwear",
            "selling_price": 2499.0,
            "stock_quantity": 20,
            "images": [
                "/uploads/products/img1.jpg",
                "https://cdn.example.com/shoes-front.jpg",
                "https://cdn.example.com/shoes-side.jpg",
            ],
            "primary_image_index": 1,
        },
    )
    assert res_create.status_code == 201, res_create.text
    created = res_create.json()
    product_id = created["product_id"]
    assert len(created["images"]) == 3
    assert created["primary_image_url"] == "https://cdn.example.com/shoes-front.jpg"
    assert created["images"][1]["is_primary"] is True

    # 2. Fetch full product detail (what Edit Product loads)
    res_detail = client.get(f"/api/v1/sellers/me/products/{product_id}", headers=h1)
    assert res_detail.status_code == 200
    detail = res_detail.json()
    assert len(detail["images"]) == 3
    assert [i["image_url"] for i in detail["images"]] == [
        "/uploads/products/img1.jpg",
        "https://cdn.example.com/shoes-front.jpg",
        "https://cdn.example.com/shoes-side.jpg",
    ]
    assert detail["images"][1]["is_primary"] is True

    # 3. Edit metadata WITHOUT sending images -> existing 3 images must stay intact
    res_meta_only = client.put(
        f"/api/v1/sellers/me/products/{product_id}",
        headers=h1,
        json={"product_name": "Artisan Running Shoes Pro"},
    )
    assert res_meta_only.status_code == 200
    assert len(res_meta_only.json()["images"]) == 3
    assert res_meta_only.json()["primary_image_url"] == "https://cdn.example.com/shoes-front.jpg"

    # 4. Edit images: keep 2 existing, remove 1, add 1 external URL, switch primary to index 2
    res_update = client.put(
        f"/api/v1/sellers/me/products/{product_id}",
        headers=h1,
        json={
            "images": [
                "/uploads/products/img1.jpg",
                "https://cdn.example.com/shoes-side.jpg",
                "https://cdn.example.com/shoes-top.webp",
            ],
            "primary_image_index": 2,
        },
    )
    assert res_update.status_code == 200
    updated = res_update.json()
    assert len(updated["images"]) == 3
    assert updated["primary_image_url"] == "https://cdn.example.com/shoes-top.webp"
    assert updated["images"][2]["is_primary"] is True
    assert updated["images"][0]["is_primary"] is False

    # 5. Cross-seller cannot view or edit another seller's product
    assert client.get(f"/api/v1/sellers/me/products/{product_id}", headers=h2).status_code == 404
    assert client.put(
        f"/api/v1/sellers/me/products/{product_id}",
        headers=h2,
        json={"product_name": "Hijacked"},
    ).status_code == 404


def test_image_count_cap_and_url_scheme_validation(client):
    h1 = _seller_headers("USR_S1")

    # Max 5 images enforced
    res_six = client.post(
        "/api/v1/sellers/me/products",
        headers=h1,
        json={
            "product_name": "Six Image Shoes",
            "category": "Footwear",
            "selling_price": 1999.0,
            "stock_quantity": 5,
            "images": [f"https://cdn.example.com/img{i}.jpg" for i in range(6)],
            "primary_image_index": 0,
        },
    )
    assert res_six.status_code == 422

    # Disallowed URL scheme rejected
    res_xss = client.post(
        "/api/v1/sellers/me/products",
        headers=h1,
        json={
            "product_name": "Bad URL Shoes",
            "category": "Footwear",
            "selling_price": 1999.0,
            "stock_quantity": 5,
            "images": ["javascript:alert(1)"],
            "primary_image_index": 0,
        },
    )
    assert res_xss.status_code == 422
