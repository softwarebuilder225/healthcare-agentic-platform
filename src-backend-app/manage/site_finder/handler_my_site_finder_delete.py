import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_finder.my_site_finder import MySiteFinder


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteSiteFinderForm(BaseModel):
    """Request model for deleting a site finder"""
    user_id: int = Field(..., description="ID of the user requesting the deletion")
    org_id: int = Field(..., description="Organization ID")
    site_finder_id: int = Field(..., description="Site Finder ID to delete")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_finder_id": 1
            }
        }
    }


async def handler(form: DeleteSiteFinderForm, db: DBSession):
    try:
        # Find the site finder by ID and org_id
        query = select(MySiteFinder).where(
            MySiteFinder.id == form.site_finder_id,
            MySiteFinder.org_id == form.org_id
        )
        
        result = await db.execute(query)
        site_finder = result.scalar_one_or_none()
        
        if not site_finder:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site finder not found or access denied",
                data=None
            )
        
        # Delete the site finder directly without relying on cascade
        # This avoids issues with missing related tables
        delete_stmt = delete(MySiteFinder).where(
            MySiteFinder.id == form.site_finder_id,
            MySiteFinder.org_id == form.org_id
        )
        
        await db.execute(delete_stmt)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Site finder deleted successfully",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error deleting site finder: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting site finder: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = DeleteSiteFinderForm(
        user_id=1,
        org_id=1,
        site_finder_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)