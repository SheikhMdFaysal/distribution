"""Policy gate API: allow/ask/deny evaluation, rules, approvals, audit.

Evaluate and reads are public (demo governance panel). Rule edits and
approval decisions require an API key, matching delete/cancel pattern.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth import require_api_key
from app.core.rate_limit import limiter
from app.models.database import (
    ApprovalStatus, PolicyDecision, PolicyEffect, PolicyRule,
    get_session_local,
)
from app.services import policy_service as svc

router = APIRouter()


def get_db():
    db = get_session_local()()
    try:
        yield db
    finally:
        db.close()


class EvaluateRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=200)
    action: str = Field(min_length=1, max_length=200)
    resource: str = Field(min_length=1, max_length=500)
    context: Optional[dict] = None


class RuleCreate(BaseModel):
    rule_key: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    actor_pattern: str = "*"
    action_pattern: str = "*"
    resource_pattern: str = "*"
    effect: str
    reason: str = Field(min_length=1)
    priority: int = 100
    enabled: bool = True


class RuleUpdate(BaseModel):
    name: Optional[str] = None
    actor_pattern: Optional[str] = None
    action_pattern: Optional[str] = None
    resource_pattern: Optional[str] = None
    effect: Optional[str] = None
    reason: Optional[str] = None
    priority: Optional[int] = None
    enabled: Optional[bool] = None


class ApprovalDecision(BaseModel):
    approved: bool
    note: Optional[str] = None
    decided_by: Optional[str] = None


def _parse_effect(value: str) -> PolicyEffect:
    try:
        return PolicyEffect(value)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown effect: {value}. Use allow, ask, or deny.")


@router.post("/policy/evaluate")
@limiter.limit("30/minute")
def evaluate_action(request: Request, payload: EvaluateRequest,
                    db: Session = Depends(get_db)):
    decision = svc.evaluate(db, payload.actor.strip(), payload.action.strip(),
                            payload.resource.strip(), payload.context)
    return svc.serialize_decision(decision)


@router.get("/policy/rules")
def list_rules(db: Session = Depends(get_db)):
    if db.query(PolicyRule).count() == 0:
        svc.seed_default_policy_rules(db)
    rules = (db.query(PolicyRule)
             .order_by(PolicyRule.priority.asc(), PolicyRule.id.asc()).all())
    return {"rules": [svc.serialize_rule(r) for r in rules]}


@router.post("/policy/rules", status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_api_key)])
def create_rule(payload: RuleCreate, db: Session = Depends(get_db)):
    if db.query(PolicyRule).filter(
            PolicyRule.rule_key == payload.rule_key).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"Rule key already exists: {payload.rule_key}")
    rule = PolicyRule(
        rule_key=payload.rule_key, name=payload.name,
        actor_pattern=payload.actor_pattern,
        action_pattern=payload.action_pattern,
        resource_pattern=payload.resource_pattern,
        effect=_parse_effect(payload.effect), reason=payload.reason,
        priority=payload.priority, enabled=payload.enabled)
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return svc.serialize_rule(rule)


@router.patch("/policy/rules/{rule_id}",
              dependencies=[Depends(require_api_key)])
def update_rule(rule_id: int, payload: RuleUpdate,
                db: Session = Depends(get_db)):
    rule = db.query(PolicyRule).filter(PolicyRule.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Policy rule {rule_id} not found")
    data = payload.model_dump(exclude_unset=True)
    if "effect" in data and data["effect"] is not None:
        data["effect"] = _parse_effect(data["effect"])
    for field, value in data.items():
        if value is not None:
            setattr(rule, field, value)
    db.commit()
    db.refresh(rule)
    return svc.serialize_rule(rule)


@router.get("/policy/approvals")
def list_approvals(db: Session = Depends(get_db),
                   status_filter: Optional[str] = Query("pending", alias="status"),
                   limit: int = Query(50, ge=1, le=200),
                   offset: int = Query(0, ge=0)):
    query = db.query(PolicyDecision).order_by(PolicyDecision.id.desc())
    if status_filter:
        try:
            query = query.filter(
                PolicyDecision.approval_status == ApprovalStatus(status_filter))
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unknown approval status: {status_filter}")
    rows = query.offset(offset).limit(limit).all()
    return {"approvals": [svc.serialize_decision(r) for r in rows]}


@router.patch("/policy/approvals/{decision_id}",
              dependencies=[Depends(require_api_key)])
def decide_approval(decision_id: int, payload: ApprovalDecision,
                    db: Session = Depends(get_db)):
    decision = db.query(PolicyDecision).filter(
        PolicyDecision.id == decision_id).first()
    if not decision:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Policy decision {decision_id} not found")
    try:
        decision = svc.decide_approval(db, decision, payload.approved,
                                       payload.note, payload.decided_by)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=str(exc))
    return svc.serialize_decision(decision)


@router.get("/policy/audit")
def audit_log(db: Session = Depends(get_db),
              effect: Optional[str] = Query(None),
              limit: int = Query(50, ge=1, le=200),
              offset: int = Query(0, ge=0)):
    query = db.query(PolicyDecision).order_by(PolicyDecision.id.desc())
    if effect:
        query = query.filter(PolicyDecision.effect == _parse_effect(effect))
    total = query.count()
    rows = query.offset(offset).limit(limit).all()
    return {"total": total,
            "decisions": [svc.serialize_decision(r) for r in rows]}
