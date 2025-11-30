import logging
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteMyTrialsForm(BaseModel):
    """Request model for deleting a trial"""
    user_id: int = Field(..., description="ID of the user requesting the deletion")
    org_id: int = Field(..., description="Organization ID")
    my_trials_id: int = Field(..., description="Trial ID to delete")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "my_trials_id": 1
            }
        }
    }


async def handler(form: DeleteMyTrialsForm, db: DBSession):
    try:
        # Find the trial by ID and org_id
        query = select(MyTrials).where(
            MyTrials.id == form.my_trials_id,
            MyTrials.org_id == form.org_id
        )
        
        result = await db.execute(query)
        trial = result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found or access denied",
                data=None
            )
        
        # Delete the trial directly without relying on cascade
        # This avoids issues with missing related tables
        delete_stmt = delete(MyTrials).where(
            MyTrials.id == form.my_trials_id,
            MyTrials.org_id == form.org_id
        )
        
        await db.execute(delete_stmt)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Trial deleted successfully",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error deleting trial: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting trial: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = DeleteMyTrialsForm(
        user_id=41,
        org_id=1,
        my_trials_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
