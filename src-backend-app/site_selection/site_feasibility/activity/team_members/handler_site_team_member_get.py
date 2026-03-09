import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import (
    MySiteTeamMember,
    MySiteTeamMemberAssociation,
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ============================================
# PYDANTIC MODELS
# ============================================

class GetSiteTeamMemberForm(BaseModel):
    """Request model for getting a single team member"""
    team_member_id          : int               = Field(..., description="Team member ID")
    trial_id                : int               = Field(..., description="Trial ID (for permission + visibility check)")
    module_id               : int               = Field(..., description="Site Selection module ID")
    user_id                 : Optional[int]     = Field(None, description="User ID making the request")
    org_id                  : Optional[int]     = Field(None, description="Organization ID")


class TeamMemberDetailResponse(BaseModel):
    """Full team member detail response"""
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
    qualifications          : Dict[str, Any]    = {}
    social_profiles         : Dict[str, Any]    = {}
    cv_url                  : Optional[str]     = None
    cv_filename             : Optional[str]     = None
    cv_info                 : List[str]         = []
    external_references     : Dict[str, Any]    = {}
    tags                    : List[str]         = []
    notes                   : Optional[str]     = None
    association_tags        : List[str]         = []
    association_notes       : Optional[str]     = None
    created_at              : str
    updated_at              : str


# ============================================
# HANDLER
# ============================================

async def handler(form: GetSiteTeamMemberForm, db: DBSession):
    """Handler for getting a single team member by ID"""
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

        # Fetch member joined with its association for this trial/module
        query = (
            select(MySiteTeamMember, MySiteTeamMemberAssociation)
            .join(
                MySiteTeamMemberAssociation,
                MySiteTeamMemberAssociation.my_site_team_member_id == MySiteTeamMember.id,
            )
            .where(
                MySiteTeamMember.id == form.team_member_id,
                MySiteTeamMemberAssociation.trial_id == form.trial_id,
                MySiteTeamMemberAssociation.module_id == form.module_id,
            )
        )
        result = await db.execute(query)
        row = result.one_or_none()

        if not row:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Team member not found or not accessible for this trial/module",
                data=None
            )

        member, assoc = row

        response = TeamMemberDetailResponse(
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
            qualifications=member.qualifications or {},
            social_profiles=member.social_profiles or {},
            cv_url=member.cv_url,
            cv_filename=member.cv_filename,
            cv_info=member.cv_info or [],
            external_references=member.external_references or {},
            tags=member.tags or [],
            notes=member.notes,
            association_tags=assoc.tags or [],
            association_notes=assoc.notes,
            created_at=member.created_at.isoformat(),
            updated_at=member.updated_at.isoformat(),
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Team member retrieved successfully",
            data=response.model_dump()
        )

    except Exception as e:
        logger.error(f"Error getting team member: {str(e)}", exc_info=True)
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error getting team member: {str(e)}",
            data=None
        )


# ============================================
# TESTING
# ============================================

if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = GetSiteTeamMemberForm(
        user_id=41,
        org_id=1,
        trial_id=5,
        module_id=19,
        team_member_id=1,
    )

    result = test_handler(handler, request, stage='dev', db="t")
    print(result)
