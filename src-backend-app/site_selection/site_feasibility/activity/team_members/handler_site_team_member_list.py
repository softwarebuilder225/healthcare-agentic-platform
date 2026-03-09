import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc, asc

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import (
    MySiteSelectionSites,
    MySiteTeamMember,
    MySiteTeamMemberAssociation,
)
from common.utils.pagination import get_pagination_dict

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ============================================
# PYDANTIC MODELS
# ============================================

class ListSiteTeamMembersForm(BaseModel):
    """Request model for listing team members for a site selection site"""
    site_selection_site_id  : int               = Field(..., description="Site Selection Site ID")
    trial_id                : int               = Field(..., description="Trial ID")
    module_id               : int               = Field(..., description="Site Selection module ID")
    user_id                 : Optional[int]     = Field(None, description="User ID making the request")
    org_id                  : Optional[int]     = Field(None, description="Organization ID")

    # Optional filters
    search                  : Optional[str]         = Field(None, description="Search across name and email fields")
    role                    : Optional[str]         = Field(None, description="Filter by role (partial match)")
    department              : Optional[str]         = Field(None, description="Filter by department (partial match)")
    is_active               : Optional[bool]        = Field(None, description="Filter by active status")
    tags                    : Optional[List[str]]   = Field(None, description="Filter by tags (any match)")

    pagination              : PaginationRequest     = Field(default_factory=PaginationRequest)

    model_config = {
        "json_schema_extra": {
            "example": {
                "site_selection_site_id": 10,
                "trial_id": 5,
                "module_id": 19,
                "search": "Smith",
                "role": "investigator",
                "is_active": True,
            }
        }
    }


class TeamMemberListItem(BaseModel):
    """Team member summary for list responses"""
    id                      : int
    association_id          : int
    site_id                 : int
    first_name              : str
    last_name               : str
    middle_name             : Optional[str]     = None
    title                   : Optional[str]     = None
    full_name               : str
    display_name            : str
    email                   : Optional[str]     = None
    phone                   : Optional[str]     = None
    mobile_phone            : Optional[str]     = None
    department              : Optional[str]     = None
    role                    : str
    job_title               : Optional[str]     = None
    is_active               : bool
    credentials             : List[str]         = []
    tags                    : List[str]         = []
    notes                   : Optional[str]     = None
    association_tags        : List[str]         = []
    association_notes       : Optional[str]     = None
    created_at              : str
    updated_at              : str


# ============================================
# HANDLER
# ============================================

async def handler(form: ListSiteTeamMembersForm, db: DBSession):
    """Handler for listing team members for a site selection site"""
    try:
        # ── Permission check ─────────────────────────────────────────────
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_module_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=form.trial_id,
            module_id=form.module_id,
            required_level=AccessLevel.VIEW,
        )
        if not has_access:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Access denied: insufficient permissions to view team members",
                data=None,
            )

        # Verify site selection site exists
        site_query = select(MySiteSelectionSites).where(
            MySiteSelectionSites.id == form.site_selection_site_id,
            MySiteSelectionSites.trial_id == form.trial_id,
            MySiteSelectionSites.module_id == form.module_id,
        )
        site_result = await db.execute(site_query)
        site = site_result.scalar_one_or_none()

        if not site:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection site not found",
                data=None
            )

        # Base filters shared by both count and data queries
        base_where = [
            MySiteTeamMember.site_id == site.site_id,
            MySiteTeamMemberAssociation.trial_id == form.trial_id,
            MySiteTeamMemberAssociation.module_id == form.module_id,
        ]

        # Optional filters
        if form.search:
            term = f"%{form.search}%"
            base_where.append(or_(
                MySiteTeamMember.first_name.ilike(term),
                MySiteTeamMember.last_name.ilike(term),
                MySiteTeamMember.email.ilike(term),
            ))
        if form.role:
            base_where.append(MySiteTeamMember.role.ilike(f"%{form.role}%"))
        if form.department:
            base_where.append(MySiteTeamMember.department.ilike(f"%{form.department}%"))
        if form.is_active is not None:
            base_where.append(MySiteTeamMember.is_active == form.is_active)
        if form.tags:
            tag_conditions = [
                func.array_to_string(MySiteTeamMember.tags, ',').ilike(f'%{tag.lower()}%')
                for tag in form.tags
            ]
            base_where.append(or_(*tag_conditions))

        # ── Count query ───────────────────────────────────────────────────
        count_query = (
            select(func.count(MySiteTeamMember.id))
            .join(
                MySiteTeamMemberAssociation,
                MySiteTeamMemberAssociation.my_site_team_member_id == MySiteTeamMember.id,
            )
            .where(and_(*base_where))
        )
        total_result = await db.execute(count_query)
        total = total_result.scalar() or 0

        # ── Sort ──────────────────────────────────────────────────────────
        sort_map = {
            "first_name": MySiteTeamMember.first_name,
            "last_name":  MySiteTeamMember.last_name,
            "role":       MySiteTeamMember.role,
            "created_at": MySiteTeamMember.created_at,
            "updated_at": MySiteTeamMember.updated_at,
        }
        sort_col = sort_map.get(
            form.pagination.sort_by or "last_name",
            MySiteTeamMember.last_name,
        )
        if (form.pagination.sort_dir or "asc").lower() == "desc":
            sort_col = desc(sort_col)
        else:
            sort_col = asc(sort_col)

        # ── Data query ────────────────────────────────────────────────────
        data_query = (
            select(MySiteTeamMember, MySiteTeamMemberAssociation)
            .join(
                MySiteTeamMemberAssociation,
                MySiteTeamMemberAssociation.my_site_team_member_id == MySiteTeamMember.id,
            )
            .where(and_(*base_where))
            .order_by(sort_col)
            .offset(form.pagination.page * form.pagination.limit)
            .limit(form.pagination.limit)
        )

        result = await db.execute(data_query)
        rows = result.all()

        members = [
            TeamMemberListItem(
                id=member.id,
                association_id=assoc.id,
                site_id=member.site_id,
                first_name=member.first_name,
                last_name=member.last_name,
                middle_name=member.middle_name,
                title=member.title,
                full_name=member.full_name,
                display_name=member.display_name,
                email=member.email,
                phone=member.phone,
                mobile_phone=member.mobile_phone,
                department=member.department,
                role=member.role,
                job_title=member.job_title,
                is_active=member.is_active,
                credentials=member.credentials or [],
                tags=member.tags or [],
                notes=member.notes,
                association_tags=assoc.tags or [],
                association_notes=assoc.notes,
                created_at=member.created_at.isoformat(),
                updated_at=member.updated_at.isoformat(),
            )
            for member, assoc in rows
        ]

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(members)} team member(s)",
            data={
                "team_members": [m.model_dump() for m in members],
                "pagination": get_pagination_dict(
                    total_count=total,
                    page=form.pagination.page,
                    limit=form.pagination.limit,
                ),
            }
        )

    except Exception as e:
        logger.error(f"Error listing team members: {str(e)}", exc_info=True)
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error listing team members: {str(e)}",
            data=None
        )


# ============================================
# TESTING
# ============================================

if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = ListSiteTeamMembersForm(
        user_id=41,
        org_id=1,
        trial_id=5,
        module_id=19,
        site_selection_site_id=10,
    )

    result = test_handler(handler, request, stage='dev', db="t")
    print(result)
