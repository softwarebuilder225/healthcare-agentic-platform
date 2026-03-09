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

class EditSiteTeamMemberForm(BaseModel):
    """Request model for fully editing a team member (PUT).
    IDs are injected by the route. All other fields are optional;
    provided values overwrite existing data.
    """
    team_member_id          : Optional[int]     = Field(None, description="Team member ID (injected from path)")
    trial_id                : Optional[int]     = Field(None, description="Trial ID (injected from form)")
    module_id               : Optional[int]     = Field(None, description="Site Selection module ID (injected from form)")
    user_id                 : Optional[int]     = Field(None, description="User ID making the request")
    org_id                  : Optional[int]     = Field(None, description="Organization ID")

    # Member fields
    first_name              : Optional[str]             = Field(None, description="First name")
    last_name               : Optional[str]             = Field(None, description="Last name")
    middle_name             : Optional[str]             = Field(None, description="Middle name")
    title                   : Optional[str]             = Field(None, description="Title (Dr., Prof., etc.)")
    email                   : Optional[str]             = Field(None, description="Email address")
    phone                   : Optional[str]             = Field(None, description="Phone number")
    mobile_phone            : Optional[str]             = Field(None, description="Mobile phone number")
    department              : Optional[str]             = Field(None, description="Department")
    role                    : Optional[str]             = Field(None, description="Role at the site")
    job_title               : Optional[str]             = Field(None, description="Job title")
    is_active               : Optional[bool]            = Field(None, description="Whether the member is active")
    credentials             : Optional[List[str]]       = Field(None, description="Credentials (replaces existing)")
    qualifications          : Optional[Dict[str, Any]]  = Field(None, description="Qualifications JSONB (replaces existing)")
    social_profiles         : Optional[Dict[str, Any]]  = Field(None, description="Social profiles JSONB (replaces existing)")
    external_references     : Optional[Dict[str, Any]]  = Field(None, description="External references JSONB (replaces existing)")
    tags                    : Optional[List[str]]       = Field(None, description="Tags (replaces existing; deduped)")
    notes                   : Optional[str]             = Field(None, description="Internal notes")

    # Association-level fields
    association_tags        : Optional[List[str]]   = Field(None, description="Association tags (replaces existing; deduped)")
    association_notes       : Optional[str]         = Field(None, description="Association notes")

    model_config = {
        "arbitrary_types_allowed": True,
        "json_schema_extra": {
            "example": {
                "trial_id": 5,
                "module_id": 19,
                "first_name": "Jane",
                "last_name": "Smith",
                "role": "Principal Investigator",
                "title": "Dr.",
                "email": "jane.smith@newsite.com",
                "department": "Oncology",
                "is_active": True,
                "credentials": ["MD", "PhD"],
                "tags": ["oncology", "pi"],
                "association_notes": "Primary contact for this trial",
            }
        }
    }


class EditedTeamMemberResponse(BaseModel):
    """Response model for an edited team member"""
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

async def handler(
    form: Optional[EditSiteTeamMemberForm],
    db: DBSession,
    error: Optional[str] = None,
):
    """Handler for fully editing a team member via PUT"""
    try:
        if error:
            logger.error(f"Request parsing error: {error}")
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )

        if form is None:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Invalid request data",
                data=None
            )

        if not form.org_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Organization ID is required",
                data=None
            )

        # ── Permission check ─────────────────────────────────────────────
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_module_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=form.trial_id,
            module_id=form.module_id,
            required_level=AccessLevel.MEMBER,
        )
        if not has_access:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Access denied: insufficient permissions to edit team members",
                data=None,
            )

        # Fetch member and its association for this trial/module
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

        # Apply all provided field updates
        simple_fields = [
            "first_name", "last_name", "middle_name", "title", "email",
            "phone", "mobile_phone", "department", "role", "job_title",
            "is_active", "credentials", "qualifications", "social_profiles",
            "external_references", "notes",
        ]
        for field in simple_fields:
            val = getattr(form, field, None)
            if val is not None:
                setattr(member, field, val)

        if form.tags is not None:
            member.tags = list(set(form.tags))

        if form.association_tags is not None:
            assoc.tags = list(set(form.association_tags))
        if form.association_notes is not None:
            assoc.notes = form.association_notes

        await db.commit()
        await db.refresh(member)
        await db.refresh(assoc)

        logger.info(f"Edited team member {member.id} ('{member.full_name}')")

        response = EditedTeamMemberResponse(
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
            message=f"Team member '{member.full_name}' edited successfully",
            data=response.model_dump()
        )

    except Exception as e:
        logger.error(f"Error editing team member: {str(e)}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error editing team member: {str(e)}",
            data=None
        )


# ============================================
# TESTING
# ============================================

if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = EditSiteTeamMemberForm(
        user_id=41,
        org_id=1,
        trial_id=5,
        module_id=19,
        team_member_id=1,
        first_name="Jane",
        last_name="Smith",
        role="Principal Investigator",
        email="jane.smith@updated.com",
        is_active=True,
    )

    result = test_handler(handler, request, stage='dev', db="t")
    print(result)
