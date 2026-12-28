"""Remediation loop tables: remediation_records, retest_records

Revision ID: 002
Revises: 001
Create Date: 2026-12-28

Note: the app also runs Base.metadata.create_all on startup, which creates
these tables on existing deployments; this migration is the explicit record
for Alembic-managed databases. Enum values are stored as plain strings via
SQLAlchemy Enum types matching app.models.database.
"""
from alembic import op
import sqlalchemy as sa

revision = '002'
down_revision = '001'
branch_labels = None
depends_on = None

REMEDIATION_STATUS = sa.Enum(
    'open', 'fix_suggested', 'fix_applied', 'retest_pending',
    'verified_fixed', 'still_vulnerable', 'accepted_risk',
    name='remediationstatus',
)
RETEST_OUTCOME = sa.Enum('pass', 'fail', 'inconclusive', name='retestoutcome')


def upgrade() -> None:
    op.create_table(
        'remediation_records',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('security_test_id', sa.Integer(), nullable=False),
        sa.Column('model_run_id', sa.Integer(), nullable=True),
        sa.Column('evaluation_id', sa.Integer(), nullable=True),
        sa.Column('status', REMEDIATION_STATUS, nullable=False),
        sa.Column('suggested_fix', sa.Text(), nullable=True),
        sa.Column('applied_fix_note', sa.Text(), nullable=True),
        sa.Column('owner_note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('fix_applied_at', sa.DateTime(), nullable=True),
        sa.Column('verified_fixed_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['security_test_id'], ['security_tests.id']),
        sa.ForeignKeyConstraint(['model_run_id'], ['model_runs.id']),
        sa.ForeignKeyConstraint(['evaluation_id'], ['evaluation_scores.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_remediation_records_security_test_id',
                    'remediation_records', ['security_test_id'])
    op.create_index('ix_remediation_records_model_run_id',
                    'remediation_records', ['model_run_id'])
    op.create_index('ix_remediation_records_evaluation_id',
                    'remediation_records', ['evaluation_id'])
    op.create_table(
        'retest_records',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('remediation_id', sa.Integer(), nullable=False),
        sa.Column('original_test_id', sa.Integer(), nullable=False),
        sa.Column('retest_test_id', sa.Integer(), nullable=True),
        sa.Column('outcome', RETEST_OUTCOME, nullable=True),
        sa.Column('evidence_summary', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['remediation_id'], ['remediation_records.id']),
        sa.ForeignKeyConstraint(['original_test_id'], ['security_tests.id']),
        sa.ForeignKeyConstraint(['retest_test_id'], ['security_tests.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_retest_records_remediation_id',
                    'retest_records', ['remediation_id'])
    op.create_index('ix_retest_records_retest_test_id',
                    'retest_records', ['retest_test_id'])


def downgrade() -> None:
    op.drop_index('ix_retest_records_retest_test_id', table_name='retest_records')
    op.drop_index('ix_retest_records_remediation_id', table_name='retest_records')
    op.drop_table('retest_records')
    op.drop_index('ix_remediation_records_evaluation_id',
                  table_name='remediation_records')
    op.drop_index('ix_remediation_records_model_run_id',
                  table_name='remediation_records')
    op.drop_index('ix_remediation_records_security_test_id',
                  table_name='remediation_records')
    op.drop_table('remediation_records')
    REMEDIATION_STATUS.drop(op.get_bind(), checkfirst=True)
    RETEST_OUTCOME.drop(op.get_bind(), checkfirst=True)
