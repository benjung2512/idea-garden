"""회의: 읽는 중·읽지 못함 표시 (정리는 뒤에서 이어진다)

Revision ID: 0013
Revises: 0012
"""
from alembic import op
import sqlalchemy as sa


revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('meetings', sa.Column('state', sa.String(length=10), nullable=False, server_default='ready'))


def downgrade() -> None:
    op.drop_column('meetings', 'state')
