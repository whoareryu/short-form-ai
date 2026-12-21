"""admin_audit_logs.actor_user_id NULL 허용: 회원 삭제(scripts/delete_user.py)가 행은 남기고 사용자만 끊는다

Revision ID: 5622b22f1f38
Revises: 5544fafc4333
Create Date: 2026-12-21 20:52:36.420244

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '5622b22f1f38'
down_revision: Union[str, None] = '5544fafc4333'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 내릴 때 NULL 행을 지우지 않고(보존 의무 기록) 빈 UUID로 채운다
NIL_UUID = '00000000-0000-0000-0000-000000000000'


def upgrade() -> None:
    op.alter_column('admin_audit_logs', 'actor_user_id',
               existing_type=sa.UUID(),
               nullable=True)


def downgrade() -> None:
    op.execute(f"UPDATE admin_audit_logs SET actor_user_id = '{NIL_UUID}' WHERE actor_user_id IS NULL")
    op.alter_column('admin_audit_logs', 'actor_user_id',
               existing_type=sa.UUID(),
               nullable=False)
