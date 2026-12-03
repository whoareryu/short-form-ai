"""editing follow-ups

Revision ID: d99d9e2ae865
Revises: e6dc18712008
Create Date: 2026-12-03 14:13:13.412225

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'd99d9e2ae865'
down_revision: Union[str, None] = 'e6dc18712008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 기존 행이 있어도 되도록 NULL 허용으로 추가하고 채운 뒤 NOT NULL로 바꾼다
    op.add_column('editing_jobs', sa.Column('available_at', sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE editing_jobs SET available_at = created_at")
    op.alter_column('editing_jobs', 'available_at', nullable=False)
    op.drop_index(op.f('ix_editing_jobs_status_created_at'), table_name='editing_jobs')
    op.create_index('ix_editing_jobs_status_available_at', 'editing_jobs', ['status', 'available_at', 'created_at'], unique=False)

    op.add_column('editing_projects', sa.Column('protagonist_person_ids', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.execute(
        "UPDATE editing_projects SET protagonist_person_ids = CASE WHEN protagonist_person_id IS NULL "
        "THEN '[]'::jsonb ELSE jsonb_build_array(protagonist_person_id) END"
    )
    op.alter_column('editing_projects', 'protagonist_person_ids', nullable=False)
    op.drop_column('editing_projects', 'protagonist_person_id')
    op.add_column('editing_projects', sa.Column('failure_code', sa.String(length=20), nullable=True))
    op.add_column('editing_projects', sa.Column('failed_stage', sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column('editing_projects', 'failed_stage')
    op.drop_column('editing_projects', 'failure_code')
    op.add_column('editing_projects', sa.Column('protagonist_person_id', sa.VARCHAR(length=255), autoincrement=False, nullable=True))
    op.execute("UPDATE editing_projects SET protagonist_person_id = protagonist_person_ids ->> 0")  # 첫 번째만 남는다
    op.drop_column('editing_projects', 'protagonist_person_ids')

    op.drop_index('ix_editing_jobs_status_available_at', table_name='editing_jobs')
    op.create_index(op.f('ix_editing_jobs_status_created_at'), 'editing_jobs', ['status', 'created_at'], unique=False)
    op.drop_column('editing_jobs', 'available_at')
