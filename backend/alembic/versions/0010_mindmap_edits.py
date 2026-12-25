"""마인드맵 되돌리기: 가지를 바꾸기 전 모습

Revision ID: 0010
Revises: 0009
"""
from alembic import op
import sqlalchemy as sa


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'mindmap_edits',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('mindmap_id', sa.Integer(), sa.ForeignKey('mindmaps.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('nodes', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_mindmap_edits_mindmap_id', 'mindmap_edits', ['mindmap_id'])


def downgrade() -> None:
    op.drop_table('mindmap_edits')
