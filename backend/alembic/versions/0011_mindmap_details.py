"""마인드맵 가지의 세부 내용: 핵심 한 문장과 세부 아이디어

Revision ID: 0011
Revises: 0010
"""
from alembic import op
import sqlalchemy as sa


revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('mindmap_nodes', sa.Column('core', sa.Text(), nullable=True))
    op.add_column('mindmap_nodes', sa.Column('points', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('mindmap_nodes', 'points')
    op.drop_column('mindmap_nodes', 'core')
