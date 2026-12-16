"""problem_cards.lens: Discover 갈래 질문에서 나온 카드

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('problem_cards', sa.Column('lens', sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column('problem_cards', 'lens')
