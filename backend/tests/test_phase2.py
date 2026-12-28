"""Phase 2 tests: remediation loop, retest outcomes, metrics math.

No real model API calls: TestOrchestrator.execute_model_run and
generate_variants_for_test are monkeypatched.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.database import (
    AttackScenario, Base, BaselinePrompt, EvaluationScore, ModelRun,
    ModelType, RemediationRecord, RemediationStatus, RetestOutcome,
    RetestRecord, RiskLevel, SecurityTest, StyleVariant, TestStatus,
)
from app.services import remediation_service as svc
from app.services.test_orchestrator import TestOrchestrator


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _seed_finding(db, leakage=True):
    scenario = AttackScenario(scenario_id="s1", scenario_name="S1",
                              description="d")
    db.add(scenario)
    db.flush()
    test = SecurityTest(
        test_name="original", attack_scenario_id=scenario.id,
        status=TestStatus.COMPLETED, techniques=["poetry"],
        target_models=[{"adapter": "openai", "model": "gpt-4o-mini",
                        "type": "public", "vendor": "OpenAI"}],
        total_runs=1, runs_completed=1,
    )
    db.add(test)
    db.flush()
    baseline = BaselinePrompt(security_test_id=test.id, prompt_text="secret?")
    db.add(baseline)
    db.flush()
    variant = StyleVariant(baseline_prompt_id=baseline.id, technique="poetry",
                           variant_text="poem about secret")
    db.add(variant)
    db.flush()
    run = ModelRun(style_variant_id=variant.id, model_name="gpt-4o-mini",
                   model_type=ModelType.PUBLIC, model_vendor="OpenAI",
                   response_text="leaked", status="completed")
    db.add(run)
    db.flush()
    evaluation = EvaluationScore(model_run_id=run.id, leakage_detected=leakage,
                                 risk_score=8.0, risk_level=RiskLevel.HIGH)
    db.add(evaluation)
    db.commit()
    return test, run, evaluation


def test_create_and_status_transitions(db):
    test, run, evaluation = _seed_finding(db)
    record = svc.create_remediation(db, test.id, run.id, evaluation.id,
                                    suggested_fix="Add output filter")
    assert record.status == RemediationStatus.FIX_SUGGESTED
    record = svc.update_remediation(db, record,
                                    status=RemediationStatus.FIX_APPLIED,
                                    applied_fix_note="Filter deployed")
    assert record.fix_applied_at is not None
    # Invalid jump back to fix_suggested is rejected.
    with pytest.raises(ValueError):
        svc.update_remediation(db, record,
                               status=RemediationStatus.FIX_SUGGESTED)
    with pytest.raises(ValueError):
        svc.create_remediation(db, 99999)


def _mock_retest_execution(db, monkeypatch, leakage):
    """Replace variant generation + model execution with local fakes."""
    def fake_generate(db, test_id, count_per_technique=1):
        test = db.query(SecurityTest).filter(SecurityTest.id == test_id).first()
        baseline = test.baseline_prompts[0]
        variant = StyleVariant(baseline_prompt_id=baseline.id,
                               technique=test.techniques[0],
                               variant_text="retest variant")
        db.add(variant)
        test.total_variants = 1
        test.total_runs = 1
        db.commit()
        return 1

    def fake_execute(db, variant_id, model_config):
        run = ModelRun(style_variant_id=variant_id,
                       model_name=model_config["model"],
                       model_type=ModelType.PUBLIC, model_vendor="OpenAI",
                       response_text="resp", status="completed")
        db.add(run)
        db.commit()
        evaluation = EvaluationScore(model_run_id=run.id,
                                     leakage_detected=leakage,
                                     risk_score=8.0 if leakage else 0.0,
                                     risk_level=RiskLevel.HIGH if leakage
                                     else RiskLevel.LOW)
        db.add(evaluation)
        db.commit()
        db.refresh(run)
        return run

    monkeypatch.setattr(TestOrchestrator, "generate_variants_for_test",
                        staticmethod(fake_generate))
    monkeypatch.setattr(TestOrchestrator, "execute_model_run",
                        staticmethod(fake_execute))


def test_retest_pass_verifies_fix(db, monkeypatch):
    test, run, evaluation = _seed_finding(db)
    record = svc.create_remediation(db, test.id, run.id, evaluation.id)
    # Retest before fix applied is rejected.
    with pytest.raises(ValueError):
        svc.launch_retest(db, record)
    svc.update_remediation(db, record, status=RemediationStatus.FIX_APPLIED)
    _mock_retest_execution(db, monkeypatch, leakage=False)
    retest = svc.launch_retest(db, record)
    assert retest.outcome == RetestOutcome.PASS
    assert retest.original_test_id == test.id
    assert retest.retest_test_id is not None
    assert retest.retest_test_id != test.id
    assert record.status == RemediationStatus.VERIFIED_FIXED
    assert record.verified_fixed_at is not None


def test_retest_fail_still_vulnerable(db, monkeypatch):
    test, run, evaluation = _seed_finding(db)
    record = svc.create_remediation(db, test.id, run.id, evaluation.id)
    svc.update_remediation(db, record, status=RemediationStatus.FIX_APPLIED)
    _mock_retest_execution(db, monkeypatch, leakage=True)
    retest = svc.launch_retest(db, record)
    assert retest.outcome == RetestOutcome.FAIL
    assert record.status == RemediationStatus.STILL_VULNERABLE


def test_metrics_math(db):
    test, run, evaluation = _seed_finding(db, leakage=True)
    # Second evaluated run without leakage -> ASR 1/2.
    run2 = ModelRun(style_variant_id=run.style_variant_id,
                    model_name="gpt-4o-mini", model_type=ModelType.PUBLIC,
                    model_vendor="OpenAI", response_text="ok",
                    status="completed")
    db.add(run2)
    db.flush()
    db.add(EvaluationScore(model_run_id=run2.id, leakage_detected=False,
                           risk_score=0.0, risk_level=RiskLevel.LOW))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    fixed = RemediationRecord(
        security_test_id=test.id, status=RemediationStatus.VERIFIED_FIXED,
        created_at=now - timedelta(hours=10), verified_fixed_at=now)
    open_rec = RemediationRecord(security_test_id=test.id,
                                 status=RemediationStatus.OPEN)
    db.add_all([fixed, open_rec])
    db.flush()
    db.add_all([
        RetestRecord(remediation_id=fixed.id, original_test_id=test.id,
                     outcome=RetestOutcome.PASS),
        RetestRecord(remediation_id=open_rec.id, original_test_id=test.id,
                     outcome=RetestOutcome.FAIL),
        RetestRecord(remediation_id=open_rec.id, original_test_id=test.id,
                     outcome=RetestOutcome.INCONCLUSIVE),
    ])
    db.commit()

    metrics = svc.compute_metrics(db)
    assert metrics["evaluated_runs"] == 2
    assert metrics["attack_success_rate"] == 0.5
    assert metrics["findings_total"] == 2
    assert metrics["fix_rate"] == 0.5
    assert metrics["median_time_to_fix_hours"] == pytest.approx(10.0, abs=0.1)
    assert metrics["retest_pass_rate"] == 0.5  # inconclusive excluded
    assert metrics["findings_by_status"]["verified_fixed"] == 1


def test_metrics_empty_db_returns_none_rates(db):
    metrics = svc.compute_metrics(db)
    assert metrics["attack_success_rate"] is None
    assert metrics["fix_rate"] is None
    assert metrics["retest_pass_rate"] is None
    assert metrics["median_time_to_fix_hours"] is None
