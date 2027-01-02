"""짧은 길: 단계마다 추천에서 고른 것

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa


revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('ideas', sa.Column('quick', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('ideas', 'quick')
