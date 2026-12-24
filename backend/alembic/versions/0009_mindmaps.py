"""마인드맵 (더블 다이아몬드 앞의 1차 발산)

Revision ID: 0009
Revises: 0008
"""
from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'mindmaps',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('origin', sa.String(length=10), nullable=False),
        sa.Column('file_name', sa.String(length=200), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_mindmaps_user_id', 'mindmaps', ['user_id'])
    op.create_table(
        'mindmap_nodes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('mindmap_id', sa.Integer(), sa.ForeignKey('mindmaps.id', ondelete='CASCADE'), nullable=False),
        sa.Column('parent_id', sa.Integer(), sa.ForeignKey('mindmap_nodes.id', ondelete='CASCADE'), nullable=True),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('source', sa.String(length=10), nullable=False),
        sa.Column('idea_id', sa.Integer(), sa.ForeignKey('ideas.id', ondelete='SET NULL'), nullable=True),
        sa.Column('card_id', sa.Integer(), sa.ForeignKey('problem_cards.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    for col in ('mindmap_id', 'parent_id', 'idea_id'):
        op.create_index(f'ix_mindmap_nodes_{col}', 'mindmap_nodes', [col])


def downgrade() -> None:
    op.drop_table('mindmap_nodes')
    op.drop_table('mindmaps')
