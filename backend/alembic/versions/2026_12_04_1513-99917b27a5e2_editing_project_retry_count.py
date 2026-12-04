"""editing project retry count

Revision ID: 99917b27a5e2
Revises: d99d9e2ae865
Create Date: 2026-12-04 15:13:49.382111

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '99917b27a5e2'
down_revision: Union[str, None] = 'd99d9e2ae865'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 기존 행이 있어도 되도록 NULL 허용으로 추가하고 0으로 채운 뒤 NOT NULL로 바꾼다
    op.add_column('editing_projects', sa.Column('retry_count', sa.Integer(), nullable=True))
    op.execute("UPDATE editing_projects SET retry_count = 0")
    op.alter_column('editing_projects', 'retry_count', nullable=False)


def downgrade() -> None:
    op.drop_column('editing_projects', 'retry_count')
