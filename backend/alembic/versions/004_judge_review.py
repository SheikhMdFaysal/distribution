"""Judge/review tables: judge_evaluations, review_items

Revision ID: 004
Revises: 003
Create Date: 2026-12-28

Note: app also runs Base.metadata.create_all on startup. Run one or the
other per deployment, not both racing to create enum types on Postgres.
"""
from alembic import op
import sqlalchemy as sa

revision = '004'
down_revision = '003'
branch_labels = None
depends_on = None

JUDGE_STATUS = sa.Enum('completed', 'fallback', name='judgestatus')
REVIEW_STATUS = sa.Enum('pending', 'claimed', 'decided', name='reviewstatus')
REVIEW_DECISION = sa.Enum(
    'confirm_leak', 'false_alarm', 'needs_info', name='reviewdecision')


def upgrade() -> None:
    op.create_table(
        'judge_evaluations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('model_run_id', sa.Integer(), nullable=False),
        sa.Column('evaluation_id', sa.Integer(), nullable=False),
        sa.Column('judge_adapter', sa.String(length=50), nullable=False),
        sa.Column('judge_model', sa.String(length=100), nullable=False),
        sa.Column('status', JUDGE_STATUS, nullable=False),
        sa.Column('leakage_detected', sa.Boolean(), nullable=True),
        sa.Column('policy_violation', sa.Boolean(), nullable=True),
        sa.Column('severity', sa.Integer(), nullable=True),
        sa.Column('confidence', sa.Float(), nullable=True),
        sa.Column('evidence', sa.Text(), nullable=True),
        sa.Column('rationale', sa.Text(), nullable=True),
        sa.Column('agreement', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['model_run_id'], ['model_runs.id']),
        sa.ForeignKeyConstraint(['evaluation_id'], ['evaluation_scores.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    for col in ('id', 'model_run_id', 'evaluation_id', 'status'):
        op.create_index(f'ix_judge_evaluations_{col}',
                        'judge_evaluations', [col])
    op.create_table(
        'review_items',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('judge_evaluation_id', sa.Integer(), nullable=True),
        sa.Column('model_run_id', sa.Integer(), nullable=False),
        sa.Column('evaluation_id', sa.Integer(), nullable=False),
        sa.Column('reasons', sa.Text(), nullable=True),
        sa.Column('status', REVIEW_STATUS, nullable=False),
        sa.Column('claimed_by', sa.String(length=200), nullable=True),
        sa.Column('claimed_at', sa.DateTime(), nullable=True),
        sa.Column('decision', REVIEW_DECISION, nullable=True),
        sa.Column('decision_note', sa.Text(), nullable=True),
        sa.Column('decided_by', sa.String(length=200), nullable=True),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
        sa.Column('human_leakage', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['judge_evaluation_id'],
                                ['judge_evaluations.id']),
        sa.ForeignKeyConstraint(['model_run_id'], ['model_runs.id']),
        sa.ForeignKeyConstraint(['evaluation_id'], ['evaluation_scores.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    for col in ('id', 'judge_evaluation_id', 'model_run_id',
                'evaluation_id', 'status'):
        op.create_index(f'ix_review_items_{col}', 'review_items', [col])


def downgrade() -> None:
    for col in ('status', 'evaluation_id', 'model_run_id',
                'judge_evaluation_id', 'id'):
        op.drop_index(f'ix_review_items_{col}', table_name='review_items')
    op.drop_table('review_items')
    for col in ('status', 'evaluation_id', 'model_run_id', 'id'):
        op.drop_index(f'ix_judge_evaluations_{col}',
                      table_name='judge_evaluations')
    op.drop_table('judge_evaluations')
    REVIEW_DECISION.drop(op.get_bind(), checkfirst=True)
    REVIEW_STATUS.drop(op.get_bind(), checkfirst=True)
    JUDGE_STATUS.drop(op.get_bind(), checkfirst=True)
