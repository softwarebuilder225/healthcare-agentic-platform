import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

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

class DeleteSiteTeamMemberForm(BaseModel):
    """Request model for deleting a team member.

    This removes the association between the member and the trial/module.
    If no other associations remain, the MySiteTeamMember record is also deleted.
    """
    team_member_id          : int               = Field(..., description="Team member ID to delete")
    trial_id                : int               = Field(..., description="Trial ID (for permission + association check)")
    module_id               : int               = Field(..., description="Site Selection module ID")
    user_id                 : Optional[int]     = Field(None, description="User ID making the request")
    org_id                  : Optional[int]     = Field(None, description="Organization ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "team_member_id": 1,
                "trial_id": 5,
                "module_id": 19,
            }
        }
    }


# ============================================
# HANDLER
# ============================================

async def handler(form: DeleteSiteTeamMemberForm, db: DBSession):
    """Handler for deleting a team member.

    Removes the MySiteTeamMemberAssociation for this trial/module.
    If the member has no remaining associations, the MySiteTeamMember record
    is also deleted (cascade clean-up).
    """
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
                message="Access denied: insufficient permissions to delete team members",
                data=None,
            )

        # Find the association for this trial/module
        assoc_query = select(MySiteTeamMemberAssociation).where(
            MySiteTeamMemberAssociation.my_site_team_member_id == form.team_member_id,
            MySiteTeamMemberAssociation.trial_id == form.trial_id,
            MySiteTeamMemberAssociation.module_id == form.module_id,
        )
        assoc_result = await db.execute(assoc_query)
        assoc = assoc_result.scalar_one_or_none()

        if not assoc:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Team member not found or not accessible for this trial/module",
                data=None
            )

        # Delete the association
        await db.execute(
            delete(MySiteTeamMemberAssociation).where(
                MySiteTeamMemberAssociation.id == assoc.id
            )
        )
        await db.flush()

        # Check whether any other associations remain for this member
        remaining_query = select(MySiteTeamMemberAssociation).where(
            MySiteTeamMemberAssociation.my_site_team_member_id == form.team_member_id
        )
        remaining_result = await db.execute(remaining_query)
        remaining = remaining_result.scalars().first()

        if not remaining:
            # No other trial/module references — safe to delete the member record
            await db.execute(
                delete(MySiteTeamMember).where(
                    MySiteTeamMember.id == form.team_member_id
                )
            )
            logger.info(f"Deleted team member {form.team_member_id} (no remaining associations)")
        else:
            logger.info(f"Removed association for team member {form.team_member_id} from trial {form.trial_id}/module {form.module_id}; member still linked to other trials")

        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Team member removed successfully",
            data=None
        )

    except Exception as e:
        logger.error(f"Error deleting team member: {str(e)}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting team member: {str(e)}",
            data=None
        )


# ============================================
# TESTING
# ============================================

if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = DeleteSiteTeamMemberForm(
        user_id=41,
        org_id=1,
        trial_id=5,
        module_id=19,
        team_member_id=1,
    )

    result = test_handler(handler, request, stage='dev', db="t")
    print(result)
