"""Site Selection Schema and Enums

Revision ID: 4114d6a9efa5
Revises: c804f644f5c5
Create Date: 2026-03-05 20:24:04.642110

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import ENUM
from common.utils.utils_alembic import create_enum_if_not_exists


# revision identifiers, used by Alembic.
revision: str = '4114d6a9efa5'
down_revision: Union[str, None] = 'c804f644f5c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:

    op.execute('CREATE SCHEMA IF NOT EXISTS site_selection')

    # ---------------------
    # Site Selection ENUMS
    # ---------------------
    create_enum_if_not_exists('sitestatus', ['shortlisted', 'qualified', 'disqualified', 'in_progress', 'archived'], schema='site_selection')

    # ----------------------
    # Site Feasibility ENUMS
    # ----------------------
    create_enum_if_not_exists('prioritytype', ['low', 'medium', 'high', 'urgent'], schema='site_selection')

    # ----------------------
    # Feasibility Form ENUMS
    # ----------------------
    create_enum_if_not_exists('feasibilityformstatus', ['draft', 'active', 'completed', 'archived'], schema='site_selection')
    create_enum_if_not_exists('feasibilityformresponsestatus', ['sent', 'viewed', 'in_progress', 'submitted', 'under_review', 'accepted', 'rejected', 'completed'], schema='site_selection')

def downgrade() -> None:
    op.execute('DROP TYPE IF EXISTS site_selection.feasibilityformresponsestatus')
    op.execute('DROP TYPE IF EXISTS site_selection.feasibilityformstatus')
    op.execute('DROP TYPE IF EXISTS site_selection.prioritytype')
    op.execute('DROP TYPE IF EXISTS site_selection.sitestatus')
