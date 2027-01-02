"""안건을 펼치는 공간

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa


revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('meeting_items', sa.Column('board', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('meeting_items', 'board')
