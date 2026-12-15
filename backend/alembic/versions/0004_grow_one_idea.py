"""grow one idea: ideas.growing_since, clusters.idea_id

기록 중 하나를 골라 더블 다이아몬드를 시작하는 구조로 바꾼다.
기존 데이터(베타 전)는 묶음의 idea_id를 비워 둔다.

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('ideas', sa.Column('growing_since', sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table('clusters') as b:
        b.add_column(sa.Column('idea_id', sa.Integer(), nullable=True))
        b.create_index('ix_clusters_idea_id', ['idea_id'])
        b.create_foreign_key('fk_clusters_idea_id', 'ideas', ['idea_id'], ['id'])


def downgrade() -> None:
    with op.batch_alter_table('clusters') as b:
        b.drop_constraint('fk_clusters_idea_id', type_='foreignkey')
        b.drop_index('ix_clusters_idea_id')
        b.drop_column('idea_id')
    op.drop_column('ideas', 'growing_since')
