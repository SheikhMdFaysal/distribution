"""Remediation loop API: findings, retests, metrics.

Reads are public (dashboard). Mutations require an API key, matching the
delete/cancel pattern. Launching a retest spends model API money, so it
also counts against the Phase 1 per-IP daily run quota.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import require_api_key
from app.core.quota import enforce_run_quota
from app.core.rate_limit import limiter
from app.models.database import (
    RemediationRecord, RemediationStatus, SecurityTest, get_session_local,
)
from app.services import remediation_service as svc

router = APIRouter()


def get_db():
    db = get_session_local()()
    try:
        yield db
    finally:
        db.close()


class RemediationCreate(BaseModel):
    security_test_id: int
    model_run_id: Optional[int] = None
    evaluation_id: Optional[int] = None
    suggested_fix: Optional[str] = None
    owner_note: Optional[str] = None


class RemediationUpdate(BaseModel):
    status: Optional[str] = None
    suggested_fix: Optional[str] = None
    applied_fix_note: Optional[str] = None
    owner_note: Optional[str] = None


def _get_record(db: Session, remediation_id: int) -> RemediationRecord:
    record = db.query(RemediationRecord).filter(
        RemediationRecord.id == remediation_id).first()
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Remediation {remediation_id} not found")
    return record


@router.post("/remediations", status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_api_key)])
def create_remediation(payload: RemediationCreate, db: Session = Depends(get_db)):
    try:
        record = svc.create_remediation(
            db,
            security_test_id=payload.security_test_id,
            model_run_id=payload.model_run_id,
            evaluation_id=payload.evaluation_id,
            suggested_fix=payload.suggested_fix,
            owner_note=payload.owner_note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=str(exc))
    return svc.serialize_remediation(record)


@router.get("/remediations")
def list_remediations(
    db: Session = Depends(get_db),
    security_test_id: Optional[int] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    query = db.query(RemediationRecord).order_by(RemediationRecord.id.desc())
    if security_test_id is not None:
        query = query.filter(RemediationRecord.security_test_id == security_test_id)
    if status_filter:
        try:
            query = query.filter(
                RemediationRecord.status == RemediationStatus(status_filter))
        except ValueError:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"Unknown status: {status_filter}")
    records = query.offset(offset).limit(limit).all()
    return {"remediations": [svc.serialize_remediation(r) for r in records]}


@router.get("/remediations/metrics")
def remediation_metrics(db: Session = Depends(get_db)):
    return svc.compute_metrics(db)


@router.get("/remediations/{remediation_id}")
def get_remediation(remediation_id: int, db: Session = Depends(get_db)):
    return svc.serialize_remediation(_get_record(db, remediation_id))


@router.patch("/remediations/{remediation_id}",
              dependencies=[Depends(require_api_key)])
def update_remediation(remediation_id: int, payload: RemediationUpdate,
                       db: Session = Depends(get_db)):
    record = _get_record(db, remediation_id)
    new_status = None
    if payload.status is not None:
        try:
            new_status = RemediationStatus(payload.status)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"Unknown status: {payload.status}")
    try:
        record = svc.update_remediation(
            db, record, status=new_status,
            suggested_fix=payload.suggested_fix,
            applied_fix_note=payload.applied_fix_note,
            owner_note=payload.owner_note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=str(exc))
    return svc.serialize_remediation(record)


@router.post("/remediations/{remediation_id}/retest",
             dependencies=[Depends(require_api_key)])
@limiter.limit("5/minute")
def launch_retest(request: Request, remediation_id: int,
                  db: Session = Depends(get_db)):
    record = _get_record(db, remediation_id)
    enforce_run_quota(request)
    try:
        retest = svc.launch_retest(db, record)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=str(exc))
    return {
        "retest": svc.serialize_retest(retest),
        "remediation": svc.serialize_remediation(record),
    }


@router.get("/security-tests/{test_id}/loop-status")
def test_loop_status(test_id: int, db: Session = Depends(get_db)):
    if not db.query(SecurityTest).filter(SecurityTest.id == test_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Security test {test_id} not found")
    return svc.loop_status(db, test_id)
