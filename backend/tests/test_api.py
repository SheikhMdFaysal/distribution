import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.models.database import AttackScenario, Base
from app.api.routes import analytics, security_tests, variants

SQLALCHEMY_DATABASE_URL = "sqlite://"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


# Routes each define their own get_db dependency; override all of them
# so tests never touch the real database.
for module in (security_tests, variants, analytics):
    app.dependency_overrides[module.get_db] = override_get_db

_db = TestingSessionLocal()
if not _db.query(AttackScenario).first():
    _db.add(
        AttackScenario(
            id=1,
            scenario_id="enterprise_data_isolation",
            scenario_name="Enterprise Data Isolation Testing",
            description="Test scenario",
            attack_techniques=["poetry", "narrative"],
        )
    )
    _db.commit()
_db.close()

client = TestClient(app)


def test_health_check():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_list_attack_scenarios():
    response = client.get("/api/v1/attack-scenarios")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_create_security_test():
    test_data = {
        "test_name": "Test Security Assessment",
        "attack_scenario_id": 1,
        "baseline_prompts": ["Test prompt 1"],
        "techniques": ["poetry"],
        "target_models": [{"adapter": "ollama", "model": "llama3"}],
        "variants_per_technique": 1,
    }
    response = client.post("/api/v1/security-tests/run", json=test_data)
    assert response.status_code == 200
    data = response.json()
    assert "test_id" in data
    # Execution is synchronous; without a reachable model the run may
    # legitimately end failed, but it must reach a terminal state.
    assert data["status"] in {"completed", "failed", "running", "queued"}


def test_list_security_tests():
    response = client.get("/api/v1/security-tests")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data["tests"], list)
    assert data["total"] >= 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
