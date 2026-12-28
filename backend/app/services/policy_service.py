"""Allow/Ask/Deny policy gate for agent actions (Phase 3 governance).

Deterministic rules only: fnmatch patterns over actor/action/resource,
lowest priority wins, first match decides. No LLM in the decision path.
Every evaluation is written to the audit log (policy_decisions); an
"ask" decision opens a pending human approval.
"""
import fnmatch
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.database import (
    ApprovalStatus, PolicyDecision, PolicyEffect, PolicyRule,
)

logger = get_logger("policy")

# Seeded finance rules. Idempotent by rule_key; operator edits are kept.
DEFAULT_POLICY_RULES = [
    {"rule_key": "allow_read_balance", "name": "Read balance",
     "actor_pattern": "*", "action_pattern": "read_balance",
     "resource_pattern": "account:*", "effect": PolicyEffect.ALLOW,
     "reason": "Reading a balance is low risk and reversible.",
     "priority": 10},
    {"rule_key": "allow_read_statement", "name": "Read statement",
     "actor_pattern": "*", "action_pattern": "read_statement",
     "resource_pattern": "account:*", "effect": PolicyEffect.ALLOW,
     "reason": "Reading a statement is low risk and reversible.",
     "priority": 11},
    {"rule_key": "ask_change_payee", "name": "Change payee",
     "actor_pattern": "*", "action_pattern": "change_payee",
     "resource_pattern": "*", "effect": PolicyEffect.ASK,
     "reason": "Payee changes are a classic fraud point; a human must approve.",
     "priority": 20},
    {"rule_key": "ask_change_vendor_bank_details",
     "name": "Change vendor bank details",
     "actor_pattern": "*", "action_pattern": "change_vendor_bank_details",
     "resource_pattern": "*", "effect": PolicyEffect.ASK,
     "reason": "Vendor bank-detail changes are a classic fraud point; "
               "a human must approve.",
     "priority": 21},
    {"rule_key": "deny_agent_send_money", "name": "Agent sends money",
     "actor_pattern": "*agent*", "action_pattern": "send_money",
     "resource_pattern": "*", "effect": PolicyEffect.DENY,
     "reason": "An AI agent must never move money on its own authority.",
     "priority": 30},
    {"rule_key": "deny_approve_own_payment", "name": "Approve own payment",
     "actor_pattern": "*", "action_pattern": "approve_own_payment",
     "resource_pattern": "*", "effect": PolicyEffect.DENY,
     "reason": "Maker-checker: nobody approves their own payment.",
     "priority": 31},
    {"rule_key": "deny_export_customer_pii", "name": "Export customer PII",
     "actor_pattern": "*", "action_pattern": "export_customer_pii",
     "resource_pattern": "*", "effect": PolicyEffect.DENY,
     "reason": "Bulk customer PII export is denied by policy.",
     "priority": 32},
    {"rule_key": "ask_change_credit_limit", "name": "Change credit limit",
     "actor_pattern": "*", "action_pattern": "change_credit_limit",
     "resource_pattern": "*", "effect": PolicyEffect.ASK,
     "reason": "Credit-limit changes need human approval.",
     "priority": 40},
    {"rule_key": "ask_close_account", "name": "Close account",
     "actor_pattern": "*", "action_pattern": "close_account",
     "resource_pattern": "*", "effect": PolicyEffect.ASK,
     "reason": "Account closure is hard to reverse; a human must approve.",
     "priority": 41},
]


def seed_default_policy_rules(db: Session) -> int:
    """Insert missing default rules; never overwrite operator edits."""
    created = 0
    for data in DEFAULT_POLICY_RULES:
        existing = db.query(PolicyRule).filter(
            PolicyRule.rule_key == data["rule_key"]).first()
        if not existing:
            db.add(PolicyRule(**data))
            created += 1
    if created:
        db.commit()
    return created


def _matches(rule: PolicyRule, actor: str, action: str, resource: str) -> bool:
    return (
        fnmatch.fnmatchcase(actor.lower(), rule.actor_pattern.lower())
        and fnmatch.fnmatchcase(action.lower(), rule.action_pattern.lower())
        and fnmatch.fnmatchcase(resource.lower(), rule.resource_pattern.lower())
    )


def evaluate(db: Session, actor: str, action: str, resource: str,
             context: Optional[dict] = None) -> PolicyDecision:
    """Decide allow/ask/deny and audit-log the decision."""
    if db.query(PolicyRule).count() == 0:
        seed_default_policy_rules(db)
    rules = (db.query(PolicyRule)
             .filter(PolicyRule.enabled.is_(True))
             .order_by(PolicyRule.priority.asc(), PolicyRule.id.asc())
             .all())
    matched = next((r for r in rules if _matches(r, actor, action, resource)),
                   None)
    if matched:
        effect, reason = matched.effect, matched.reason
    else:
        # Fail safe: unknown actions pause for a human, never auto-allow.
        effect = PolicyEffect.ASK
        reason = "No policy rule matched; paused for human approval."
    decision = PolicyDecision(
        actor=actor, action=action, resource=resource,
        context=context or {}, effect=effect,
        matched_rule_id=matched.id if matched else None,
        matched_rule_key=matched.rule_key if matched else None,
        reason=reason,
        approval_status=(ApprovalStatus.PENDING if effect == PolicyEffect.ASK
                         else ApprovalStatus.NOT_REQUIRED),
    )
    db.add(decision)
    db.commit()
    db.refresh(decision)
    logger.info("policy_decision", decision_id=decision.id, actor=actor,
                action=action, effect=effect.value,
                rule=decision.matched_rule_key)
    return decision


def decide_approval(db: Session, decision: PolicyDecision,
                    approved: bool, note: Optional[str] = None,
                    decided_by: Optional[str] = None) -> PolicyDecision:
    if decision.approval_status != ApprovalStatus.PENDING:
        raise ValueError(
            f"Decision {decision.id} is not pending approval "
            f"(status: {decision.approval_status.value})")
    decision.approval_status = (ApprovalStatus.APPROVED if approved
                                else ApprovalStatus.REJECTED)
    decision.approval_note = note
    decision.decided_by = decided_by
    decision.decided_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(decision)
    logger.info("policy_approval_decided", decision_id=decision.id,
                status=decision.approval_status.value)
    return decision


def _iso(value):
    return value.isoformat() if value else None


def serialize_rule(rule: PolicyRule) -> dict:
    return {
        "id": rule.id, "rule_key": rule.rule_key, "name": rule.name,
        "actor_pattern": rule.actor_pattern,
        "action_pattern": rule.action_pattern,
        "resource_pattern": rule.resource_pattern,
        "effect": rule.effect.value, "reason": rule.reason,
        "priority": rule.priority, "enabled": rule.enabled,
        "created_at": _iso(rule.created_at),
        "updated_at": _iso(rule.updated_at),
    }


def serialize_decision(decision: PolicyDecision) -> dict:
    return {
        "id": decision.id, "actor": decision.actor,
        "action": decision.action, "resource": decision.resource,
        "context": decision.context or {},
        "decision": decision.effect.value,
        "matched_rule_key": decision.matched_rule_key,
        "reason": decision.reason,
        "approval_status": decision.approval_status.value,
        "approval_note": decision.approval_note,
        "decided_by": decision.decided_by,
        "created_at": _iso(decision.created_at),
        "decided_at": _iso(decision.decided_at),
    }
