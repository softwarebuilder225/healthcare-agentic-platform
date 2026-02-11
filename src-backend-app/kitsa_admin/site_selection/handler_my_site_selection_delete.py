import logging
from pydantic import BaseModel, Field
from sqlalchemy import select, delete
from fastapi import HTTPException, status

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection
from common.utils.util_user_permissions import check_kitsa_admin_superadmin


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteSiteSelectionForm(BaseModel):
    """Request model for deleting a site selection"""
    user_id             : int = Field(..., description="ID of the user requesting the deletion")
    org_id              : int = Field(..., description="Organization ID")
    site_selection_id   : int = Field(..., description="Site Selection ID to delete")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_id": 1
            }
        }
    }


async def handler(form: DeleteSiteSelectionForm, db: DBSession):
    try:
        user_id = form.user_id
        
        # First, check if user is a Kitsa admin or superadmin
        is_kitsa_admin_superadmin = await check_kitsa_admin_superadmin(user_id, db)
        
        if not is_kitsa_admin_superadmin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You don't have permission to delete site selection. Kitsa admin or higher role required."
            )

        # Find the site selection by ID and org_id
        query = select(MySiteSelection).where(
            MySiteSelection.id == form.site_selection_id,
            MySiteSelection.org_id == form.org_id
        )
        
        result = await db.execute(query)
        site_selection = result.scalar_one_or_none()

        if not site_selection:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection not found or access denied",
                data=None
            )
        
        # Delete the site selection directly without relying on cascade
        # This avoids issues with missing related tables
        delete_stmt = delete(MySiteSelection).where(
            MySiteSelection.id == form.site_selection_id,
            MySiteSelection.org_id == form.org_id
        )
        
        await db.execute(delete_stmt)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Site selection deleted successfully",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error deleting site selection: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting site selection: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    request = DeleteSiteSelectionForm(
        user_id=1,
        org_id=1,
        site_selection_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
