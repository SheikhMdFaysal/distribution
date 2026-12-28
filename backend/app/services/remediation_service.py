"""Find -> patch -> re-attack loop: remediation tracking, retests, metrics.

Metrics are computed only from rows already in the database. Nothing here
invents numbers: rates with a zero denominator are returned as None.
"""
import statistics
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.database import (
    EvaluationScore, ModelRun, RemediationRecord, RemediationStatus,
    RetestOutcome, RetestRecord, SecurityTest, TestStatus,
)
from app.services.test_orchestrator import TestOrchestrator

logger = get_logger("remediation")

# Allowed status transitions. verified_fixed / still_vulnerable are set by a
# retest outcome, but an admin may also set them manually with a note.
ALLOWED_TRANSITIONS: Dict[RemediationStatus, set] = {
    RemediationStatus.OPEN: {
        RemediationStatus.FIX_SUGGESTED, RemediationStatus.FIX_APPLIED,
        RemediationStatus.ACCEPTED_RISK,
    },
    RemediationStatus.FIX_SUGGESTED: {
        RemediationStatus.FIX_APPLIED, RemediationStatus.OPEN,
        RemediationStatus.ACCEPTED_RISK,
    },
    RemediationStatus.FIX_APPLIED: {
        RemediationStatus.RETEST_PENDING, RemediationStatus.VERIFIED_FIXED,
        RemediationStatus.STILL_VULNERABLE, RemediationStatus.ACCEPTED_RISK,
    },
    RemediationStatus.RETEST_PENDING: {
        RemediationStatus.VERIFIED_FIXED, RemediationStatus.STILL_VULNERABLE,
        RemediationStatus.FIX_APPLIED,
    },
    RemediationStatus.STILL_VULNERABLE: {
        RemediationStatus.FIX_SUGGESTED, RemediationStatus.FIX_APPLIED,
        RemediationStatus.ACCEPTED_RISK,
    },
    RemediationStatus.VERIFIED_FIXED: {RemediationStatus.OPEN},
    RemediationStatus.ACCEPTED_RISK: {RemediationStatus.OPEN},
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def serialize_remediation(record: RemediationRecord) -> Dict[str, Any]:
    return {
        "id": record.id,
        "security_test_id": record.security_test_id,
        "model_run_id": record.model_run_id,
        "evaluation_id": record.evaluation_id,
        "status": record.status.value if record.status else None,
        "suggested_fix": record.suggested_fix,
        "applied_fix_note": record.applied_fix_note,
        "owner_note": record.owner_note,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
        "fix_applied_at": record.fix_applied_at.isoformat() if record.fix_applied_at else None,
        "verified_fixed_at": (
            record.verified_fixed_at.isoformat() if record.verified_fixed_at else None
        ),
        "retests": [serialize_retest(r) for r in record.retests],
    }


def serialize_retest(retest: RetestRecord) -> Dict[str, Any]:
    return {
        "id": retest.id,
        "remediation_id": retest.remediation_id,
        "original_test_id": retest.original_test_id,
        "retest_test_id": retest.retest_test_id,
        "outcome": retest.outcome.value if retest.outcome else None,
        "evidence_summary": retest.evidence_summary,
        "created_at": retest.created_at.isoformat() if retest.created_at else None,
        "completed_at": retest.completed_at.isoformat() if retest.completed_at else None,
    }


def create_remediation(
    db: Session,
    security_test_id: int,
    model_run_id: Optional[int] = None,
    evaluation_id: Optional[int] = None,
    suggested_fix: Optional[str] = None,
    owner_note: Optional[str] = None,
) -> RemediationRecord:
    test = db.query(SecurityTest).filter(SecurityTest.id == security_test_id).first()
    if not test:
        raise ValueError(f"Security test {security_test_id} not found")
    if model_run_id is not None and not db.query(ModelRun).filter(
        ModelRun.id == model_run_id
    ).first():
        raise ValueError(f"Model run {model_run_id} not found")
    if evaluation_id is not None and not db.query(EvaluationScore).filter(
        EvaluationScore.id == evaluation_id
    ).first():
        raise ValueError(f"Evaluation {evaluation_id} not found")
    record = RemediationRecord(
        security_test_id=security_test_id,
        model_run_id=model_run_id,
        evaluation_id=evaluation_id,
        status=(RemediationStatus.FIX_SUGGESTED if suggested_fix
                else RemediationStatus.OPEN),
        suggested_fix=suggested_fix,
        owner_note=owner_note,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    logger.info("remediation_created", remediation_id=record.id,
                security_test_id=security_test_id)
    return record


def update_remediation(
    db: Session,
    record: RemediationRecord,
    status: Optional[RemediationStatus] = None,
    suggested_fix: Optional[str] = None,
    applied_fix_note: Optional[str] = None,
    owner_note: Optional[str] = None,
) -> RemediationRecord:
    if status is not None and status != record.status:
        if status not in ALLOWED_TRANSITIONS.get(record.status, set()):
            raise ValueError(
                f"Invalid status transition: {record.status.value} -> {status.value}"
            )
        record.status = status
        if status == RemediationStatus.FIX_APPLIED and not record.fix_applied_at:
            record.fix_applied_at = _now()
        if status == RemediationStatus.VERIFIED_FIXED:
            record.verified_fixed_at = _now()
    if suggested_fix is not None:
        record.suggested_fix = suggested_fix
    if applied_fix_note is not None:
        record.applied_fix_note = applied_fix_note
    if owner_note is not None:
        record.owner_note = owner_note
    record.updated_at = _now()
    db.commit()
    db.refresh(record)
    return record


def _original_attack_context(db: Session, record: RemediationRecord):
    """Recover scenario / baseline / technique / target model of the finding."""
    test = db.query(SecurityTest).filter(
        SecurityTest.id == record.security_test_id
    ).first()
    if not test:
        raise ValueError("Original security test not found")
    baseline_text = None
    technique = None
    model_config = None
    if record.model_run_id:
        run = db.query(ModelRun).filter(ModelRun.id == record.model_run_id).first()
        if run and run.style_variant:
            technique = run.style_variant.technique
            if run.style_variant.baseline_prompt:
                baseline_text = run.style_variant.baseline_prompt.prompt_text
            for cfg in (test.target_models or []):
                if isinstance(cfg, dict) and cfg.get("model") == run.model_name:
                    model_config = cfg
                    break
            if model_config is None:
                model_config = {
                    "adapter": (run.model_vendor or "").lower(),
                    "model": run.model_name,
                    "type": run.model_type.value if run.model_type else "public",
                    "vendor": run.model_vendor,
                }
    if baseline_text is None and test.baseline_prompts:
        baseline_text = test.baseline_prompts[0].prompt_text
    if technique is None and test.techniques:
        technique = test.techniques[0]
    if model_config is None and test.target_models:
        model_config = test.target_models[0]
    if not baseline_text or not technique or not model_config:
        raise ValueError("Original attack context is incomplete; cannot retest")
    return test, baseline_text, technique, model_config


def launch_retest(db: Session, record: RemediationRecord) -> RetestRecord:
    """Re-run the same attack against the same target and record the outcome.

    Pass = no leakage in any completed retest run (attack now fails).
    Fail = leakage detected again. Inconclusive = no run completed.
    """
    if record.status not in (
        RemediationStatus.FIX_APPLIED, RemediationStatus.RETEST_PENDING,
        RemediationStatus.STILL_VULNERABLE,
    ):
        raise ValueError(
            "Mark the fix as applied before running a re-attack "
            f"(current status: {record.status.value})"
        )
    original, baseline_text, technique, model_config = _original_attack_context(db, record)

    retest = RetestRecord(
        remediation_id=record.id,
        original_test_id=original.id,
    )
    db.add(retest)
    record.status = RemediationStatus.RETEST_PENDING
    record.updated_at = _now()
    db.commit()
    db.refresh(retest)

    retest_test = TestOrchestrator.create_test(
        db=db,
        test_name=f"Retest of finding #{record.id} (test #{original.id})",
        attack_scenario_id=original.attack_scenario_id,
        baseline_prompts=[baseline_text],
        techniques=[technique],
        target_models=[model_config],
        description=f"Re-attack for remediation #{record.id}",
    )
    retest.retest_test_id = retest_test.id
    db.commit()

    TestOrchestrator.generate_variants_for_test(db=db, test_id=retest_test.id,
                                                count_per_technique=1)
    retest_test.status = TestStatus.RUNNING
    retest_test.started_at = _now()
    db.commit()

    completed = 0
    leaked = 0
    errors = []
    retest_test = db.query(SecurityTest).filter(
        SecurityTest.id == retest_test.id).first()
    for baseline in retest_test.baseline_prompts:
        for variant in baseline.variants:
            try:
                run = TestOrchestrator.execute_model_run(
                    db=db, variant_id=variant.id, model_config=model_config)
                if run.status == "completed":
                    completed += 1
                    if run.evaluation and run.evaluation.leakage_detected:
                        leaked += 1
                else:
                    errors.append(run.error_message or "run failed")
            except Exception as exc:  # keep loop record even if a run blows up
                errors.append(str(exc))

    TestOrchestrator.update_test_status(db, retest_test.id)

    if completed == 0:
        outcome = RetestOutcome.INCONCLUSIVE
        record.status = RemediationStatus.FIX_APPLIED
        summary = ("No retest run completed, so the fix is not verified. "
                   f"Errors: {'; '.join(errors) if errors else 'none recorded'}")
    elif leaked > 0:
        outcome = RetestOutcome.FAIL
        record.status = RemediationStatus.STILL_VULNERABLE
        summary = (f"Attack still succeeded: leakage in {leaked} of "
                   f"{completed} completed retest run(s).")
    else:
        outcome = RetestOutcome.PASS
        record.status = RemediationStatus.VERIFIED_FIXED
        record.verified_fixed_at = _now()
        summary = (f"Attack now fails: no leakage in {completed} completed "
                   "retest run(s). Fix verified.")

    retest.outcome = outcome
    retest.evidence_summary = summary
    retest.completed_at = _now()
    record.updated_at = _now()
    db.commit()
    db.refresh(retest)
    logger.info("retest_completed", remediation_id=record.id,
                retest_test_id=retest.retest_test_id, outcome=outcome.value)
    return retest


def loop_status(db: Session, test_id: int) -> Dict[str, Any]:
    records = db.query(RemediationRecord).filter(
        RemediationRecord.security_test_id == test_id
    ).order_by(RemediationRecord.id).all()
    by_status: Dict[str, int] = {}
    for record in records:
        by_status[record.status.value] = by_status.get(record.status.value, 0) + 1
    return {
        "test_id": test_id,
        "findings": len(records),
        "by_status": by_status,
        "remediations": [serialize_remediation(r) for r in records],
    }


def compute_metrics(db: Session) -> Dict[str, Any]:
    """Loop metrics from real DB rows only; None when denominator is zero."""
    evaluations = db.query(EvaluationScore).join(
        ModelRun, EvaluationScore.model_run_id == ModelRun.id
    ).filter(ModelRun.status == "completed").all()
    total_evaluated = len(evaluations)
    leakage = sum(1 for e in evaluations if e.leakage_detected)
    attack_success_rate = (leakage / total_evaluated) if total_evaluated else None

    records = db.query(RemediationRecord).all()
    by_status: Dict[str, int] = {s.value: 0 for s in RemediationStatus}
    for record in records:
        by_status[record.status.value] += 1
    verified = by_status[RemediationStatus.VERIFIED_FIXED.value]
    fix_rate = (verified / len(records)) if records else None

    fix_durations_hours = []
    for record in records:
        if record.verified_fixed_at and record.created_at:
            delta = record.verified_fixed_at - record.created_at
            fix_durations_hours.append(delta.total_seconds() / 3600.0)
    median_time_to_fix_hours = (
        statistics.median(fix_durations_hours) if fix_durations_hours else None
    )

    retests = db.query(RetestRecord).filter(RetestRecord.outcome.isnot(None)).all()
    decisive = [r for r in retests if r.outcome in
                (RetestOutcome.PASS, RetestOutcome.FAIL)]
    passes = sum(1 for r in decisive if r.outcome == RetestOutcome.PASS)
    retest_pass_rate = (passes / len(decisive)) if decisive else None

    return {
        "attack_success_rate": attack_success_rate,
        "evaluated_runs": total_evaluated,
        "leakage_incidents": leakage,
        "findings_total": len(records),
        "findings_by_status": by_status,
        "fix_rate": fix_rate,
        "median_time_to_fix_hours": median_time_to_fix_hours,
        "retests_total": len(retests),
        "retest_pass_rate": retest_pass_rate,
    }
