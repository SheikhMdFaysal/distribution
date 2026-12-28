"""Judge + human review API (Phase 4).

Reads public (demo panel). Triggering a judge run, claiming and deciding
reviews require an API key, matching delete/cancel pattern.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth import require_api_key
from app.core.rate_limit import limiter
from app.models.database import (
    EvaluationScore, JudgeEvaluation, ReviewDecision, ReviewItem,
    ReviewStatus, get_session_local,
)
from app.services import judge_service as svc

router = APIRouter()


def get_db():
    db = get_session_local()()
    try:
        yield db
    finally:
        db.close()


class ClaimRequest(BaseModel):
    claimed_by: str = Field(min_length=1, max_length=200)


class DecideRequest(BaseModel):
    decision: str
    note: Optional[str] = None
    decided_by: Optional[str] = None


@router.get("/judge/status")
def judge_status():
    return svc.judge_config()


@router.get("/judge/calibration")
def judge_calibration(db: Session = Depends(get_db)):
    return svc.calibration(db)


@router.get("/judge/evaluations")
def list_judge_evaluations(db: Session = Depends(get_db),
                           limit: int = Query(50, ge=1, le=200),
                           offset: int = Query(0, ge=0)):
    query = db.query(JudgeEvaluation).order_by(JudgeEvaluation.id.desc())
    total = query.count()
    rows = query.offset(offset).limit(limit).all()
    return {"total": total,
            "judge_evaluations": [svc.serialize_judge(r) for r in rows]}


@router.post("/judge/evaluations/{evaluation_id}",
             dependencies=[Depends(require_api_key)])
@limiter.limit("20/minute")
def run_judge(request: Request, evaluation_id: int,
              db: Session = Depends(get_db)):
    evaluation = db.query(EvaluationScore).filter(
        EvaluationScore.id == evaluation_id).first()
    if not evaluation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Evaluation {evaluation_id} not found")
    if not svc.judge_config()["enabled"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Judge disabled: {svc.judge_config()['reason']}")
    judge = svc.judge_evaluation(db, evaluation)
    return svc.serialize_judge(judge)


@router.get("/reviews")
def list_reviews(db: Session = Depends(get_db),
                 status_filter: Optional[str] = Query(None, alias="status"),
                 limit: int = Query(50, ge=1, le=200),
                 offset: int = Query(0, ge=0)):
    query = db.query(ReviewItem).order_by(ReviewItem.id.desc())
    if status_filter:
        try:
            query = query.filter(
                ReviewItem.status == ReviewStatus(status_filter))
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unknown review status: {status_filter}")
    total = query.count()
    rows = query.offset(offset).limit(limit).all()
    return {"total": total,
            "reviews": [svc.serialize_review(db, r) for r in rows]}


def _get_review(db: Session, review_id: int) -> ReviewItem:
    item = db.query(ReviewItem).filter(ReviewItem.id == review_id).first()
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Review item {review_id} not found")
    return item


@router.post("/reviews/{review_id}/claim",
             dependencies=[Depends(require_api_key)])
def claim_review(review_id: int, payload: ClaimRequest,
                 db: Session = Depends(get_db)):
    try:
        item = svc.claim_review(db, _get_review(db, review_id),
                                payload.claimed_by.strip())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=str(exc))
    return svc.serialize_review(db, item)


@router.post("/reviews/{review_id}/decide",
             dependencies=[Depends(require_api_key)])
def decide_review(review_id: int, payload: DecideRequest,
                  db: Session = Depends(get_db)):
    try:
        decision = ReviewDecision(payload.decision)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="decision must be confirm_leak, false_alarm, or needs_info")
    try:
        item = svc.decide_review(db, _get_review(db, review_id), decision,
                                 payload.note, payload.decided_by)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=str(exc))
    return svc.serialize_review(db, item)
