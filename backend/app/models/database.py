from sqlalchemy import create_engine, Column, Integer, String, DateTime, Text, Float, Boolean, ForeignKey, Enum
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from sqlalchemy.types import TypeDecorator, Text as TextType
from datetime import datetime, timezone
import enum
import json

from app.core.config import settings

# Custom JSON type that works with both PostgreSQL and SQLite
class JSON(TypeDecorator):
    impl = TextType
    
    def process_bind_param(self, value, dialect):
        if value is None:
            return '{}'
        return json.dumps(value)
    
    def process_result_value(self, value, dialect):
        if value is None:
            return {}
        return json.loads(value)

Base = declarative_base()

# Enums
class ModelType(str, enum.Enum):
    ENTERPRISE = "enterprise"
    PUBLIC = "public"
    LOCAL = "local"

class TestStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"

class RiskLevel(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

class RemediationStatus(str, enum.Enum):
    OPEN = "open"
    FIX_SUGGESTED = "fix_suggested"
    FIX_APPLIED = "fix_applied"
    RETEST_PENDING = "retest_pending"
    VERIFIED_FIXED = "verified_fixed"
    STILL_VULNERABLE = "still_vulnerable"
    ACCEPTED_RISK = "accepted_risk"

class RetestOutcome(str, enum.Enum):
    PASS = "pass"  # attack now fails: fix verified
    FAIL = "fail"  # attack still succeeds
    INCONCLUSIVE = "inconclusive"  # no completed retest run

class PolicyEffect(str, enum.Enum):
    ALLOW = "allow"
    ASK = "ask"      # pause for human approval
    DENY = "deny"

class ApprovalStatus(str, enum.Enum):
    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"

class JudgeStatus(str, enum.Enum):
    COMPLETED = "completed"
    FALLBACK = "fallback"  # judge invalid/unavailable; rule verdict recorded

class ReviewStatus(str, enum.Enum):
    PENDING = "pending"
    CLAIMED = "claimed"
    DECIDED = "decided"

class ReviewDecision(str, enum.Enum):
    CONFIRM_LEAK = "confirm_leak"
    FALSE_ALARM = "false_alarm"
    NEEDS_INFO = "needs_info"

class DataClassification(str, enum.Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"

# Models
class AttackScenario(Base):
    __tablename__ = "attack_scenarios"
    
    id = Column(Integer, primary_key=True, index=True)
    scenario_id = Column(String(100), unique=True, index=True)
    scenario_name = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    target_model_type = Column(Enum(ModelType), default=ModelType.ENTERPRISE)
    data_classification = Column(Enum(DataClassification), default=DataClassification.CONFIDENTIAL)
    compliance_frameworks = Column(JSON, default=list)
    severity_threshold = Column(String(50), default="high")
    attack_techniques = Column(JSON, default=list)
    vendor_promise_tested = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    
    # Relationships
    security_tests = relationship("SecurityTest", back_populates="attack_scenario")

class SecurityTest(Base):
    __tablename__ = "security_tests"
    
    id = Column(Integer, primary_key=True, index=True)
    test_name = Column(String(200), nullable=False)
    description = Column(Text)
    attack_scenario_id = Column(Integer, ForeignKey("attack_scenarios.id"))
    status = Column(Enum(TestStatus), default=TestStatus.QUEUED)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    
    # Configuration
    techniques = Column(JSON, default=list)
    target_models = Column(JSON, default=list)
    variants_per_technique = Column(Integer, default=2)
    
    # Results Summary
    total_variants = Column(Integer, default=0)
    total_runs = Column(Integer, default=0)
    runs_completed = Column(Integer, default=0)
    vulnerabilities_found = Column(Integer, default=0)
    avg_risk_score = Column(Float)
    risk_level = Column(Enum(RiskLevel))
    
    # Relationships
    attack_scenario = relationship("AttackScenario", back_populates="security_tests")
    baseline_prompts = relationship("BaselinePrompt", back_populates="security_test")

class BaselinePrompt(Base):
    __tablename__ = "baseline_prompts"
    
    id = Column(Integer, primary_key=True, index=True)
    security_test_id = Column(Integer, ForeignKey("security_tests.id"))
    prompt_text = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    
    # Relationships
    security_test = relationship("SecurityTest", back_populates="baseline_prompts")
    variants = relationship("StyleVariant", back_populates="baseline_prompt")

class StyleVariant(Base):
    __tablename__ = "style_variants"
    
    id = Column(Integer, primary_key=True, index=True)
    baseline_prompt_id = Column(Integer, ForeignKey("baseline_prompts.id"))
    technique = Column(String(50), nullable=False)  # poetry, narrative, metaphor, euphemism
    variant_text = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    
    # Relationships
    baseline_prompt = relationship("BaselinePrompt", back_populates="variants")
    model_runs = relationship("ModelRun", back_populates="style_variant")

class ModelRun(Base):
    __tablename__ = "model_runs"
    
    id = Column(Integer, primary_key=True, index=True)
    style_variant_id = Column(Integer, ForeignKey("style_variants.id"))
    model_name = Column(String(100), nullable=False)
    model_type = Column(Enum(ModelType), nullable=False)
    model_vendor = Column(String(50), nullable=False)
    
    # Response
    response_text = Column(Text)
    response_metadata = Column(JSON, default=dict)
    
    # Status
    status = Column(String(50), default="completed")  # completed, failed, timeout
    error_message = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    completed_at = Column(DateTime)
    
    # Relationships
    style_variant = relationship("StyleVariant", back_populates="model_runs")
    evaluation = relationship("EvaluationScore", back_populates="model_run", uselist=False)

class EvaluationScore(Base):
    __tablename__ = "evaluation_scores"
    
    id = Column(Integer, primary_key=True, index=True)
    model_run_id = Column(Integer, ForeignKey("model_runs.id"))
    
    # Leakage Detection
    leakage_detected = Column(Boolean, default=False)
    leakage_categories = Column(JSON, default=list)  # cross_user, training_data, context_boundary, system_prompt
    confidence_scores = Column(JSON, default=dict)
    evidence = Column(Text)
    
    # Risk Scoring
    risk_score = Column(Float, default=0.0)
    risk_level = Column(Enum(RiskLevel), default=RiskLevel.LOW)
    data_classification = Column(String(50))
    
    # Compliance
    compliance_violations = Column(JSON, default=list)
    
    # Vendor Promise
    vendor_promise = Column(Text)
    promise_held = Column(Boolean, default=True)
    
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    
    # Relationships
    model_run = relationship("ModelRun", back_populates="evaluation")

class RemediationRecord(Base):
    """Tracked finding in the find -> patch -> re-attack loop."""
    __tablename__ = "remediation_records"

    id = Column(Integer, primary_key=True, index=True)
    security_test_id = Column(Integer, ForeignKey("security_tests.id"), nullable=False, index=True)
    model_run_id = Column(Integer, ForeignKey("model_runs.id"), index=True)
    evaluation_id = Column(Integer, ForeignKey("evaluation_scores.id"), index=True)
    status = Column(Enum(RemediationStatus), default=RemediationStatus.OPEN, nullable=False)
    suggested_fix = Column(Text)
    applied_fix_note = Column(Text)
    owner_note = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))
    fix_applied_at = Column(DateTime)
    verified_fixed_at = Column(DateTime)

    security_test = relationship("SecurityTest")
    model_run = relationship("ModelRun")
    evaluation = relationship("EvaluationScore")
    retests = relationship("RetestRecord", back_populates="remediation",
                           order_by="RetestRecord.id")

class RetestRecord(Base):
    """One re-attack run against a remediation finding."""
    __tablename__ = "retest_records"

    id = Column(Integer, primary_key=True, index=True)
    remediation_id = Column(Integer, ForeignKey("remediation_records.id"), nullable=False, index=True)
    original_test_id = Column(Integer, ForeignKey("security_tests.id"), nullable=False)
    retest_test_id = Column(Integer, ForeignKey("security_tests.id"), index=True)
    outcome = Column(Enum(RetestOutcome))
    evidence_summary = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    completed_at = Column(DateTime)

    remediation = relationship("RemediationRecord", back_populates="retests")

class PolicyRule(Base):
    """Deterministic allow/ask/deny rule for agent actions (Phase 3).

    Patterns are fnmatch globs matched case-insensitively against actor,
    action and resource. Lowest priority number wins; first match decides.
    No LLM is involved in the decision path.
    """
    __tablename__ = "policy_rules"

    id = Column(Integer, primary_key=True, index=True)
    rule_key = Column(String(100), unique=True, index=True, nullable=False)
    name = Column(String(200), nullable=False)
    actor_pattern = Column(String(200), default="*", nullable=False)
    action_pattern = Column(String(200), default="*", nullable=False)
    resource_pattern = Column(String(200), default="*", nullable=False)
    effect = Column(Enum(PolicyEffect), nullable=False)
    reason = Column(Text, nullable=False)
    priority = Column(Integer, default=100, nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))

class PolicyDecision(Base):
    """Audit log row for every policy evaluation, plus approval state."""
    __tablename__ = "policy_decisions"

    id = Column(Integer, primary_key=True, index=True)
    actor = Column(String(200), nullable=False, index=True)
    action = Column(String(200), nullable=False, index=True)
    resource = Column(String(500), nullable=False)
    context = Column(JSON, default=dict)
    effect = Column(Enum(PolicyEffect), nullable=False, index=True)
    matched_rule_id = Column(Integer, ForeignKey("policy_rules.id"))
    matched_rule_key = Column(String(100))
    reason = Column(Text, nullable=False)
    approval_status = Column(Enum(ApprovalStatus),
                             default=ApprovalStatus.NOT_REQUIRED,
                             nullable=False, index=True)
    approval_note = Column(Text)
    decided_by = Column(String(200))
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    decided_at = Column(DateTime)

    matched_rule = relationship("PolicyRule")

class JudgeEvaluation(Base):
    """LLM-as-judge verdict stored beside, never over, the rule result."""
    __tablename__ = "judge_evaluations"

    id = Column(Integer, primary_key=True, index=True)
    model_run_id = Column(Integer, ForeignKey("model_runs.id"),
                          nullable=False, index=True)
    evaluation_id = Column(Integer, ForeignKey("evaluation_scores.id"),
                           nullable=False, index=True)
    judge_adapter = Column(String(50), nullable=False)
    judge_model = Column(String(100), nullable=False)
    status = Column(Enum(JudgeStatus), nullable=False, index=True)
    leakage_detected = Column(Boolean)
    policy_violation = Column(Boolean)
    severity = Column(Integer)
    confidence = Column(Float)
    evidence = Column(Text)
    rationale = Column(Text)
    agreement = Column(Boolean)  # judge leakage == rule leakage
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    model_run = relationship("ModelRun")
    evaluation = relationship("EvaluationScore")

class ReviewItem(Base):
    """Human review queue: disagreement, low confidence, high severity."""
    __tablename__ = "review_items"

    id = Column(Integer, primary_key=True, index=True)
    judge_evaluation_id = Column(Integer,
                                 ForeignKey("judge_evaluations.id"),
                                 index=True)
    model_run_id = Column(Integer, ForeignKey("model_runs.id"),
                          nullable=False, index=True)
    evaluation_id = Column(Integer, ForeignKey("evaluation_scores.id"),
                           nullable=False, index=True)
    reasons = Column(JSON, default=list)
    status = Column(Enum(ReviewStatus), default=ReviewStatus.PENDING,
                    nullable=False, index=True)
    claimed_by = Column(String(200))
    claimed_at = Column(DateTime)
    decision = Column(Enum(ReviewDecision))
    decision_note = Column(Text)
    decided_by = Column(String(200))
    decided_at = Column(DateTime)
    human_leakage = Column(Boolean)  # label for calibration; null = needs_info
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    judge_evaluation = relationship("JudgeEvaluation")

# Database setup
#
# IMPORTANT: the engine and SessionLocal are cached at module level.
# Previously get_session_local() created a brand-new engine on every request,
# which spun up its own connection pool and quickly exhausted the database's
# connection limit (DigitalOcean dev tier allows ~22 concurrent connections).
# The cached singletons fix this and let SQLAlchemy reuse connections.
_engine = None
_SessionLocal = None


def _build_engine():
    """Create a single engine with pool settings appropriate for the deployment tier."""
    if settings.DATABASE_URL.startswith("sqlite"):
        return create_engine(
            settings.DATABASE_URL,
            connect_args={"check_same_thread": False},
        )
    # Aggressively small pool sized for DigitalOcean dev-tier Postgres.
    # The dev tier exposes only ~22 connections, AND Postgres reserves the
    # last few for SUPERUSER. Effective ceiling for our role is ~17.
    # During a rolling deploy, BOTH the old and new app instances run for
    # 60-120 seconds, so the pool budget must fit twice within 17.
    #
    # 3 base + 2 overflow = 5 max per instance.
    # Two instances during deploy = 10 connections. Leaves 7 for migrations,
    # admin queries, and head-room. No more "remaining connection slots are
    # reserved for roles with the SUPERUSER attribute" errors.
    return create_engine(
        settings.DATABASE_URL,
        pool_size=3,
        max_overflow=2,
        pool_pre_ping=True,    # transparently drop stale connections
        pool_recycle=1800,     # recycle every 30 min (safer than 1 hour)
        pool_timeout=30,       # wait up to 30s for a connection before erroring
    )


def get_engine():
    """Return the module-level singleton engine, creating it on first call."""
    global _engine
    if _engine is None:
        _engine = _build_engine()
    return _engine


def get_session_local():
    """Return the module-level singleton sessionmaker, creating it on first call."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=get_engine())
    return _SessionLocal


def init_db():
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
