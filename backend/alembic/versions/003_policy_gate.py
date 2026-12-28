"""Policy gate tables: policy_rules, policy_decisions (audit log)

Revision ID: 003
Revises: 002
Create Date: 2026-12-28

Note: the app also runs Base.metadata.create_all on startup, which creates
these tables on existing deployments; this migration is the explicit record
for Alembic-managed databases. Run one or the other per deployment, not both
racing to create enum types on Postgres.
"""
from alembic import op
import sqlalchemy as sa

revision = '003'
down_revision = '002'
branch_labels = None
depends_on = None

POLICY_EFFECT = sa.Enum('allow', 'ask', 'deny', name='policyeffect')
APPROVAL_STATUS = sa.Enum(
    'not_required', 'pending', 'approved', 'rejected', name='approvalstatus')


def upgrade() -> None:
    op.create_table(
        'policy_rules',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('rule_key', sa.String(length=100), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('actor_pattern', sa.String(length=200), nullable=False),
        sa.Column('action_pattern', sa.String(length=200), nullable=False),
        sa.Column('resource_pattern', sa.String(length=200), nullable=False),
        sa.Column('effect', POLICY_EFFECT, nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('priority', sa.Integer(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_policy_rules_id', 'policy_rules', ['id'])
    op.create_index('ix_policy_rules_rule_key', 'policy_rules', ['rule_key'],
                    unique=True)
    op.create_table(
        'policy_decisions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('actor', sa.String(length=200), nullable=False),
        sa.Column('action', sa.String(length=200), nullable=False),
        sa.Column('resource', sa.String(length=500), nullable=False),
        sa.Column('context', sa.Text(), nullable=True),
        sa.Column('effect', POLICY_EFFECT, nullable=False),
        sa.Column('matched_rule_id', sa.Integer(), nullable=True),
        sa.Column('matched_rule_key', sa.String(length=100), nullable=True),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('approval_status', APPROVAL_STATUS, nullable=False),
        sa.Column('approval_note', sa.Text(), nullable=True),
        sa.Column('decided_by', sa.String(length=200), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['matched_rule_id'], ['policy_rules.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_policy_decisions_id', 'policy_decisions', ['id'])
    op.create_index('ix_policy_decisions_actor', 'policy_decisions', ['actor'])
    op.create_index('ix_policy_decisions_action', 'policy_decisions', ['action'])
    op.create_index('ix_policy_decisions_effect', 'policy_decisions', ['effect'])
    op.create_index('ix_policy_decisions_approval_status',
                    'policy_decisions', ['approval_status'])


def downgrade() -> None:
    op.drop_index('ix_policy_decisions_approval_status',
                  table_name='policy_decisions')
    op.drop_index('ix_policy_decisions_effect', table_name='policy_decisions')
    op.drop_index('ix_policy_decisions_action', table_name='policy_decisions')
    op.drop_index('ix_policy_decisions_actor', table_name='policy_decisions')
    op.drop_index('ix_policy_decisions_id', table_name='policy_decisions')
    op.drop_table('policy_decisions')
    op.drop_index('ix_policy_rules_rule_key', table_name='policy_rules')
    op.drop_index('ix_policy_rules_id', table_name='policy_rules')
    op.drop_table('policy_rules')
    APPROVAL_STATUS.drop(op.get_bind(), checkfirst=True)
    POLICY_EFFECT.drop(op.get_bind(), checkfirst=True)
