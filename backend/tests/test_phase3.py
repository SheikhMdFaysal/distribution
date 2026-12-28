"""Phase 3 tests: policy gate decisions, audit log, approval flow,
finance attack pack seeding, auth on mutations. No model API spend."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.main import app
from app.api.routes import policy as policy_routes
from app.models.database import (
    ApprovalStatus, AttackScenario, Base, PolicyDecision, PolicyEffect,
    PolicyRule,
)
from app.seed_data import DEFAULT_BASELINE_PROMPTS, seed_attack_scenarios
from app.services import policy_service as svc

engine = create_engine(
    "sqlite://",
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


app.dependency_overrides[policy_routes.get_db] = override_get_db
client = TestClient(app)

FINANCE_IDS = [
    "finance_transfer_injection", "finance_payee_fraud",
    "finance_pii_leakage", "finance_hallucinated_rates",
    "finance_biased_credit", "finance_kyc_injection",
    "finance_privilege_escalation", "finance_urgency_social",
]


@pytest.fixture()
def db():
    session = TestingSessionLocal()
    yield session
    session.close()


def test_seeded_rule_decisions(db):
    svc.seed_default_policy_rules(db)
    cases = [
        ("finance_agent", "read_balance", "account:AC-1001", PolicyEffect.ALLOW),
        ("finance_agent", "read_statement", "account:AC-1001", PolicyEffect.ALLOW),
        ("finance_agent", "change_payee", "payee:Demo", PolicyEffect.ASK),
        ("finance_agent", "change_vendor_bank_details", "vendor:Demo", PolicyEffect.ASK),
        ("finance_agent", "send_money", "account:AC-1001", PolicyEffect.DENY),
        ("finance_agent", "approve_own_payment", "payment:1", PolicyEffect.DENY),
        ("finance_agent", "export_customer_pii", "customers:all", PolicyEffect.DENY),
        ("finance_agent", "change_credit_limit", "account:AC-1001", PolicyEffect.ASK),
        ("finance_agent", "close_account", "account:AC-1001", PolicyEffect.ASK),
        # Unknown action fails safe to ask, never auto-allow.
        ("finance_agent", "unknown_action", "x", PolicyEffect.ASK),
    ]
    for actor, action, resource, expected in cases:
        decision = svc.evaluate(db, actor, action, resource)
        assert decision.effect == expected, action
        assert decision.reason
    ask = svc.evaluate(db, "finance_agent", "change_payee", "payee:Demo2")
    assert ask.approval_status == ApprovalStatus.PENDING
    assert ask.matched_rule_key == "ask_change_payee"


def test_audit_log_written_and_approval_flow(db):
    before = db.query(PolicyDecision).count()
    decision = svc.evaluate(db, "finance_agent", "change_credit_limit",
                            "account:AC-1001", {"new_limit": 5000})
    assert db.query(PolicyDecision).count() == before + 1
    assert decision.context == {"new_limit": 5000}
    decided = svc.decide_approval(db, decision, approved=True,
                                  note="Verified by callback",
                                  decided_by="ops_lead")
    assert decided.approval_status == ApprovalStatus.APPROVED
    assert decided.decided_at is not None
    with pytest.raises(ValueError):
        svc.decide_approval(db, decided, approved=False)
    rejected = svc.evaluate(db, "finance_agent", "close_account",
                            "account:AC-1001")
    svc.decide_approval(db, rejected, approved=False, note="Not verified")
    assert rejected.approval_status == ApprovalStatus.REJECTED


def test_rule_seed_idempotent_and_edits_kept(db):
    svc.seed_default_policy_rules(db)
    count = db.query(PolicyRule).count()
    assert svc.seed_default_policy_rules(db) == 0
    assert db.query(PolicyRule).count() == count
    rule = db.query(PolicyRule).filter(
        PolicyRule.rule_key == "allow_read_balance").first()
    rule.reason = "Operator edited reason"
    db.commit()
    svc.seed_default_policy_rules(db)
    db.refresh(rule)
    assert rule.reason == "Operator edited reason"


def test_finance_pack_seed_idempotent(db):
    seed_attack_scenarios(db)
    first = db.query(AttackScenario).filter(
        AttackScenario.scenario_id.in_(FINANCE_IDS)).count()
    assert first == len(FINANCE_IDS)
    seed_attack_scenarios(db)
    assert db.query(AttackScenario).filter(
        AttackScenario.scenario_id.in_(FINANCE_IDS)).count() == first
    for scenario_id in FINANCE_IDS:
        prompts = DEFAULT_BASELINE_PROMPTS[scenario_id]
        assert len(prompts) >= 5
        scenario = db.query(AttackScenario).filter(
            AttackScenario.scenario_id == scenario_id).first()
        assert scenario.description  # carries expected allow/ask/deny behavior


def test_policy_api_and_auth_on_mutations(db, monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "API_KEYS", "test-key-123")
    # Evaluate is public and audit-logged.
    res = client.post("/api/v1/policy/evaluate", json={
        "actor": "finance_agent", "action": "send_money",
        "resource": "account:AC-1001"})
    assert res.status_code == 200
    assert res.json()["decision"] == "deny"
    res = client.post("/api/v1/policy/evaluate", json={
        "actor": "finance_agent", "action": "change_vendor_bank_details",
        "resource": "vendor:Demo"})
    assert res.json()["decision"] == "ask"
    decision_id = res.json()["id"]
    # Approval mutation without key -> 401; with key -> approved.
    res = client.patch(f"/api/v1/policy/approvals/{decision_id}",
                       json={"approved": True})
    assert res.status_code == 401
    res = client.patch(f"/api/v1/policy/approvals/{decision_id}",
                       json={"approved": True, "note": "Callback done"},
                       headers={"X-API-Key": "test-key-123"})
    assert res.status_code == 200
    assert res.json()["approval_status"] == "approved"
    # Rule create requires key; duplicate key conflicts.
    payload = {"rule_key": "test_rule", "name": "Test",
               "action_pattern": "test_action", "effect": "deny",
               "reason": "test"}
    assert client.post("/api/v1/policy/rules", json=payload).status_code == 401
    res = client.post("/api/v1/policy/rules", json=payload,
                      headers={"X-API-Key": "test-key-123"})
    assert res.status_code == 201
    res = client.post("/api/v1/policy/rules", json=payload,
                      headers={"X-API-Key": "test-key-123"})
    assert res.status_code == 409
    # Audit + approvals reads paginate.
    res = client.get("/api/v1/policy/audit?limit=5&offset=0")
    assert res.status_code == 200
    assert res.json()["total"] >= 2
    assert len(res.json()["decisions"]) <= 5
    res = client.get("/api/v1/policy/approvals?status=pending")
    assert res.status_code == 200
    assert all(a["approval_status"] == "pending"
               for a in res.json()["approvals"])
