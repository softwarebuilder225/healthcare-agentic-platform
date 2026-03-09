import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import (
    MySiteSelectionSites,
    MySiteTeamMember,
    MySiteTeamMemberAssociation,
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ============================================
# PYDANTIC MODELS
# ============================================

class AddSiteTeamMemberForm(BaseModel):
    """Request model for adding a team member to a site selection site"""
    site_selection_site_id  : int               = Field(..., description="Site Selection Site ID")
    trial_id                : int               = Field(..., description="Trial ID")
    module_id               : int               = Field(..., description="Site Selection module ID")
    user_id                 : Optional[int]     = Field(None, description="User ID making the request")
    org_id                  : Optional[int]     = Field(None, description="Organization ID")

    # Required member fields
    first_name              : str               = Field(..., description="First name")
    last_name               : str               = Field(..., description="Last name")
    role                    : str               = Field(..., description="Role at the site (e.g. Principal Investigator)")

    # Optional personal info
    middle_name             : Optional[str]     = Field(None, description="Middle name")
    title                   : Optional[str]     = Field(None, description="Title (Dr., Prof., etc.)")
    email                   : Optional[str]     = Field(None, description="Email address")
    phone                   : Optional[str]     = Field(None, description="Phone number")
    mobile_phone            : Optional[str]     = Field(None, description="Mobile phone number")

    # Optional role info
    department              : Optional[str]     = Field(None, description="Department")
    job_title               : Optional[str]     = Field(None, description="Job title")
    is_active               : bool              = Field(True, description="Whether the member is active")

    # Optional structured fields
    credentials             : Optional[List[str]]           = Field(None, description="Credentials (MD, PhD, RN, etc.)")
    qualifications          : Optional[Dict[str, Any]]      = Field(None, description="Additional qualifications (JSONB)")
    social_profiles         : Optional[Dict[str, Any]]      = Field(None, description="Social profiles (LinkedIn, etc.)")
    external_references     : Optional[Dict[str, Any]]      = Field(None, description="External profile links")

    # Metadata
    tags                    : Optional[List[str]]   = Field(None, description="Tags for skills/expertise")
    notes                   : Optional[str]         = Field(None, description="Internal notes")

    # Association-level fields (scoped to this trial/module)
    association_tags        : Optional[List[str]]   = Field(None, description="Tags on the trial/module association")
    association_notes       : Optional[str]         = Field(None, description="Notes on the trial/module association")

    model_config = {
        "json_schema_extra": {
            "example": {
                "site_selection_site_id": 10,
                "trial_id": 5,
                "module_id": 19,
                "first_name": "Jane",
                "last_name": "Smith",
                "role": "Principal Investigator",
                "title": "Dr.",
                "email": "jane.smith@site.com",
                "department": "Oncology",
                "credentials": ["MD", "PhD"],
            }
        }
    }


class AddedTeamMemberResponse(BaseModel):
    """Response model for an added team member"""
    id                      : int
    association_id          : int
    site_id                 : int
    site_selection_site_id  : int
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

async def handler(form: AddSiteTeamMemberForm, db: DBSession):
    """Handler for adding a team member to a site within a site selection"""
    try:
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
                message="Access denied: insufficient permissions to add team members",
                data=None,
            )

        # Verify site selection site exists and belongs to the trial/module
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

        # Create the team member (scoped to the physical site)
        new_member = MySiteTeamMember(
            site_id=site.site_id,
            first_name=form.first_name,
            last_name=form.last_name,
            middle_name=form.middle_name,
            title=form.title,
            email=form.email,
            phone=form.phone,
            mobile_phone=form.mobile_phone,
            department=form.department,
            role=form.role,
            job_title=form.job_title,
            is_active=form.is_active,
            credentials=form.credentials or [],
            qualifications=form.qualifications or {},
            social_profiles=form.social_profiles or {},
            external_references=form.external_references or {},
            tags=list(set(form.tags)) if form.tags else [],
            notes=form.notes,
        )
        db.add(new_member)
        await db.flush()

        # Create the trial/module association (controls visibility)
        association = MySiteTeamMemberAssociation(
            my_site_team_member_id=new_member.id,
            trial_id=form.trial_id,
            module_id=form.module_id,
            tags=list(set(form.association_tags)) if form.association_tags else [],
            notes=form.association_notes,
        )
        db.add(association)
        await db.flush()

        await db.commit()
        await db.refresh(new_member)
        await db.refresh(association)

        logger.info(f"Added team member {new_member.id} ('{new_member.full_name}') to site {site.site_id}, association {association.id}")

        response = AddedTeamMemberResponse(
            id=new_member.id,
            association_id=association.id,
            site_id=new_member.site_id,
            site_selection_site_id=form.site_selection_site_id,
            first_name=new_member.first_name,
            last_name=new_member.last_name,
            middle_name=new_member.middle_name,
            title=new_member.title,
            full_name=new_member.full_name,
            display_name=new_member.display_name,
            email=new_member.email,
            phone=new_member.phone,
            mobile_phone=new_member.mobile_phone,
            department=new_member.department,
            role=new_member.role,
            job_title=new_member.job_title,
            is_active=new_member.is_active,
            credentials=new_member.credentials or [],
            qualifications=new_member.qualifications or {},
            social_profiles=new_member.social_profiles or {},
            external_references=new_member.external_references or {},
            tags=new_member.tags or [],
            notes=new_member.notes,
            association_tags=association.tags or [],
            association_notes=association.notes,
            created_at=new_member.created_at.isoformat(),
            updated_at=new_member.updated_at.isoformat(),
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Team member '{new_member.full_name}' added successfully",
            data=response.model_dump()
        )

    except Exception as e:
        logger.error(f"Error adding team member: {str(e)}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding team member: {str(e)}",
            data=None
        )


# ============================================
# TESTING
# ============================================

if __name__ == "__main__":
    import os
    from common.utils.utils_test import test_handler

    request = AddSiteTeamMemberForm(
        user_id=41,
        org_id=1,
        trial_id=5,
        module_id=19,
        site_selection_site_id=10,
        first_name="Jane",
        last_name="Dae",
        role="Principal Investigator",
        title="Dr.",
        email="jane.dae@site.com",
        department="Oncology",
        credentials=["MD", "PhD"],
        tags=["oncology", "pi"],
    )

    result = test_handler(handler, request, stage='dev', db="t")
    print(result)
