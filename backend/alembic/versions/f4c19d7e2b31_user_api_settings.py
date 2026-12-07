"""per-user LLM API settings

Revision ID: f4c19d7e2b31
Revises: cce36f73994a
Create Date: 2026-12-07 09:20:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f4c19d7e2b31'
down_revision: Union[str, None] = 'cce36f73994a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'user_api_settings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('provider', sa.String(length=32), nullable=False),
        sa.Column('base_url', sa.String(length=255), nullable=False),
        sa.Column('model', sa.String(length=160), nullable=False),
        sa.Column('api_key_encrypted', sa.Text(), nullable=False),
        sa.Column('key_hint', sa.String(length=24), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('user_api_settings', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_user_api_settings_user_id'), ['user_id'], unique=False)
        batch_op.create_index(
            'ix_user_api_settings_user_provider', ['user_id', 'provider'], unique=True
        )


def downgrade() -> None:
    with op.batch_alter_table('user_api_settings', schema=None) as batch_op:
        batch_op.drop_index('ix_user_api_settings_user_provider')
        batch_op.drop_index(batch_op.f('ix_user_api_settings_user_id'))
    op.drop_table('user_api_settings')
