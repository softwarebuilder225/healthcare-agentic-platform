"""Initial DB & Schema

Revision ID: 909c7a3463d8
Revises: 
Create Date: 2026-02-09 17:33:03.161335

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '909c7a3463d8'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute('CREATE SCHEMA IF NOT EXISTS kitsa')
    op.execute('CREATE SCHEMA IF NOT EXISTS my_trials')

    op.execute('CREATE EXTENSION IF NOT EXISTS postgis')
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

def downgrade() -> None:
    pass
