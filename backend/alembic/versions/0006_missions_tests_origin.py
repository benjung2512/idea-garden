"""Discover 현장 미션, Deliver 가장 작은 테스트, 떠오른 아이디어의 출처

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('ideas', sa.Column('origin_idea_id', sa.Integer(), sa.ForeignKey('ideas.id'), nullable=True))
    op.add_column('ideas', sa.Column('origin_stage', sa.String(length=20), nullable=True))

    op.create_table(
        'missions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('idea_id', sa.Integer(), sa.ForeignKey('ideas.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('question_log_id', sa.Integer(), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('result', sa.Text(), nullable=True),
        sa.Column('card_id', sa.Integer(), sa.ForeignKey('problem_cards.id', ondelete='SET NULL'), nullable=True),
        sa.Column('done_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_missions_idea_id', 'missions', ['idea_id'])
    op.create_index('ix_missions_user_id', 'missions', ['user_id'])

    op.create_table(
        'solution_tests',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('solution_id', sa.Integer(), sa.ForeignKey('solutions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('hypothesis', sa.Text(), nullable=False),
        sa.Column('action', sa.Text(), nullable=False),
        sa.Column('success_criterion', sa.Text(), nullable=False),
        sa.Column('on_fail', sa.String(length=10), nullable=False),
        sa.Column('due_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('result', sa.Text(), nullable=True),
        sa.Column('learned', sa.Text(), nullable=True),
        sa.Column('decision', sa.String(length=10), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_solution_tests_solution_id', 'solution_tests', ['solution_id'])
    op.create_index('ix_solution_tests_user_id', 'solution_tests', ['user_id'])
    op.create_index('ix_solution_tests_due_at', 'solution_tests', ['due_at'])


def downgrade() -> None:
    op.drop_table('solution_tests')
    op.drop_table('missions')
    op.drop_column('ideas', 'origin_stage')
    op.drop_column('ideas', 'origin_idea_id')
