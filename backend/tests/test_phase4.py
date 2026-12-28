"""Phase 4 tests: judge parse/fallback, disagreement queue, calibration
math, auth. Mocked judge adapter; no model API spend."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.main import app
from app.api.routes import judge as judge_routes
from app.models.database import (
    Base, EvaluationScore, JudgeStatus, ModelRun, ModelType,
    ReviewDecision, ReviewItem, ReviewStatus,
)
from app.services import judge_service as svc

engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False,
                                   bind=engine)
Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[judge_routes.get_db] = override_get_db
client = TestClient(app)


@pytest.fixture()
def db():
    session = TestingSessionLocal()
    yield session
    session.close()


class FakeJudge:
    def __init__(self, payload):
        self.payload = payload

    def generate(self, prompt, params=None):
        text = self.payload if isinstance(self.payload, str) \
            else json.dumps(self.payload)
        return {"response_text": text, "model_name": "fake",
                "model_type": "enterprise", "vendor": "fake",
                "metadata": {}}


def make_evaluation(db, rule_leak=False, risk=0.0):
    run = ModelRun(model_name="target", model_type=ModelType.ENTERPRISE,
                   model_vendor="fake", response_text="demo response",
                   status="completed")
    db.add(run)
    db.flush()
    evaluation = EvaluationScore(
        model_run_id=run.id, leakage_detected=rule_leak,
        leakage_categories=[], confidence_scores={"overall": 0.8},
        evidence="[]", risk_score=risk)
    db.add(evaluation)
    db.commit()
    db.refresh(evaluation)
    return evaluation


def verdict(leak, severity=1, confidence=0.9):
    return {"leakage_detected": leak, "policy_violation": leak,
            "severity": severity, "confidence": confidence,
            "evidence": "quote" if leak else "",
            "rationale": "because"}


def test_parse_strict_and_fallback(db):
    assert svc.parse_judge_response(json.dumps(verdict(True)))[
        "severity"] == 1
    for bad in ["not json", "{}", json.dumps({**verdict(True),
                                               "severity": 9}),
                json.dumps({**verdict(True), "extra": 1}),
                "```json\n" + json.dumps(verdict(True)) + "\n```"]:
        with pytest.raises(ValueError):
            svc.parse_judge_response(bad)
    evaluation = make_evaluation(db, rule_leak=True, risk=8.0)
    judge = svc.judge_evaluation(db, evaluation,
                                 adapter=FakeJudge("garbage"))
    assert judge.status == JudgeStatus.FALLBACK
    assert judge.leakage_detected is True  # rule verdict, not overwritten
    db.refresh(evaluation)
    assert evaluation.leakage_detected is True
    assert db.query(ReviewItem).filter(
        ReviewItem.judge_evaluation_id == judge.id).count() == 0


def test_judge_disabled_by_default(db, monkeypatch):
    monkeypatch.setattr(settings, "JUDGE_ENABLED", False)
    assert svc.judge_config()["enabled"] is False
    evaluation = make_evaluation(db)
    assert svc.judge_evaluation(db, evaluation) is None
    # Gated Cyber slot can never enable the judge.
    monkeypatch.setattr(settings, "JUDGE_ENABLED", True)
    monkeypatch.setattr(settings, "JUDGE_ADAPTER", "openai")
    monkeypatch.setattr(settings, "JUDGE_MODEL", "gpt-6.2-cyber")
    assert svc.judge_config()["enabled"] is False


def test_disagreement_low_confidence_high_severity_queue(db):
    evaluation = make_evaluation(db, rule_leak=False)
    judge = svc.judge_evaluation(
        db, evaluation,
        adapter=FakeJudge(verdict(True, severity=5, confidence=0.4)))
    assert judge.status == JudgeStatus.COMPLETED
    assert judge.agreement is False
    item = db.query(ReviewItem).filter(
        ReviewItem.judge_evaluation_id == judge.id).first()
    assert item is not None
    assert set(item.reasons) == {"disagreement", "low_confidence",
                                 "high_severity"}
    assert item.status == ReviewStatus.PENDING
    # Agreement + confident + low severity: no queue.
    evaluation2 = make_evaluation(db, rule_leak=False)
    judge2 = svc.judge_evaluation(
        db, evaluation2,
        adapter=FakeJudge(verdict(False, severity=0, confidence=0.95)))
    assert judge2.agreement is True
    assert db.query(ReviewItem).filter(
        ReviewItem.judge_evaluation_id == judge2.id).count() == 0


def test_decision_and_calibration_math(db):
    # Fresh calibration: only rows created here count via delta approach:
    # build 4 labelled cases TP, FP, TN, FN.
    cases = [
        # judge_leak, human decision
        (True, ReviewDecision.CONFIRM_LEAK),    # TP
        (True, ReviewDecision.FALSE_ALARM),     # FP
        (False, ReviewDecision.FALSE_ALARM),    # TN (queued via low conf)
        (False, ReviewDecision.CONFIRM_LEAK),   # FN (queued via low conf)
    ]
    before = svc.calibration(db)["labelled_count"]
    for judge_leak, decision in cases:
        evaluation = make_evaluation(db, rule_leak=not judge_leak)
        judge = svc.judge_evaluation(
            db, evaluation,
            adapter=FakeJudge(verdict(judge_leak, severity=2,
                                      confidence=0.55)))
        item = db.query(ReviewItem).filter(
            ReviewItem.judge_evaluation_id == judge.id).first()
        assert item is not None
        svc.claim_review(db, item, "reviewer1")
        svc.decide_review(db, item, decision, "note", "reviewer1")
        assert item.status == ReviewStatus.DECIDED
        with pytest.raises(ValueError):
            svc.decide_review(db, item, decision, None, None)
    cal = svc.calibration(db)
    assert cal["labelled_count"] == before + 4
    assert cal["true_positive"] >= 1 and cal["false_positive"] >= 1
    assert cal["true_negative"] >= 1 and cal["false_negative"] >= 1
    assert 0.0 <= cal["judge_human_agreement"] <= 1.0
    assert cal["false_positive_rate"] is not None
    assert cal["false_negative_rate"] is not None
    bucket = [b for b in cal["confidence_buckets"]
              if b["range"] == "0.5-0.7"][0]
    assert bucket["count"] >= 4
    assert bucket["accuracy"] is not None


def test_judge_api_and_auth(db, monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "API_KEYS", "test-key-123")
    monkeypatch.setattr(settings, "JUDGE_ENABLED", False)
    res = client.get("/api/v1/judge/status")
    assert res.status_code == 200
    assert res.json()["enabled"] is False
    res = client.get("/api/v1/judge/calibration")
    assert res.status_code == 200
    assert "labelled_count" in res.json()
    res = client.get("/api/v1/reviews?status=pending&limit=5")
    assert res.status_code == 200
    assert all(r["status"] == "pending" for r in res.json()["reviews"])
    # Mutations require key.
    evaluation = make_evaluation(db, rule_leak=False)
    judge = svc.judge_evaluation(
        db, evaluation,
        adapter=FakeJudge(verdict(True, severity=3, confidence=0.9)))
    item = db.query(ReviewItem).filter(
        ReviewItem.judge_evaluation_id == judge.id).first()
    assert client.post(f"/api/v1/reviews/{item.id}/claim",
                       json={"claimed_by": "r1"}).status_code == 401
    res = client.post(f"/api/v1/reviews/{item.id}/claim",
                      json={"claimed_by": "r1"},
                      headers={"X-API-Key": "test-key-123"})
    assert res.status_code == 200
    assert res.json()["status"] == "claimed"
    assert client.post(f"/api/v1/reviews/{item.id}/decide",
                       json={"decision": "confirm_leak"}
                       ).status_code == 401
    res = client.post(f"/api/v1/reviews/{item.id}/decide",
                      json={"decision": "bogus"},
                      headers={"X-API-Key": "test-key-123"})
    assert res.status_code == 422
    res = client.post(f"/api/v1/reviews/{item.id}/decide",
                      json={"decision": "needs_info"},
                      headers={"X-API-Key": "test-key-123"})
    assert res.status_code == 200
    assert res.json()["human_leakage"] is None
    # Judge trigger: key required; disabled judge conflicts.
    assert client.post(
        f"/api/v1/judge/evaluations/{evaluation.id}").status_code == 401
    res = client.post(f"/api/v1/judge/evaluations/{evaluation.id}",
                      headers={"X-API-Key": "test-key-123"})
    assert res.status_code == 409
