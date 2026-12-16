"""Deliver 테스트 질문 보강: 보여 줄 사람(audience), 기준 달성 여부(met), 기억에 남는 반응(quote)

Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('solution_tests', sa.Column('audience', sa.Text(), nullable=True))
    op.add_column('solution_tests', sa.Column('met', sa.String(length=10), nullable=True))
    op.add_column('solution_tests', sa.Column('quote', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('solution_tests', 'quote')
    op.drop_column('solution_tests', 'met')
    op.drop_column('solution_tests', 'audience')
