import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials as MyProtocol
from common.sqlalchemy_models.my_trials._general.enum import MyTrialsStatus as ProtocolStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateProtocolForm(BaseModel):
    """Request model for updating a protocol"""
    protocol_id     : Optional[int] = Field(None, description="Protocol ID to update")
    org_id          : Optional[int] = Field(None, description="Organization ID")
    tags            : Optional[List[str]] = Field(None, description="Tags to update")
    status          : Optional[str] = Field(None, description="Protocol status to update")
    notes           : Optional[str] = Field(None, description="Notes to update")

    model_config = {
        "json_schema_extra": {
            "example": {
                "protocol_id": 1,
                "tags": ["oncology", "phase-3", "updated"],
                "status": "in_progress",
                "notes": "Updated protocol with new requirements"
            }
        }
    }


async def handler(form: UpdateProtocolForm, db: DBSession):
    try:
        # Find the protocol by ID and org_id
        query = select(MyProtocol).where(
            MyProtocol.id == form.protocol_id,
            MyProtocol.org_id == form.org_id
        )
        
        result = await db.execute(query)
        protocol = result.scalar_one_or_none()
        
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        
        # Update tags if provided
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            protocol.tags = list(set(form.tags))
        
        # Update status if provided
        if form.status is not None:
            protocol.status = form.status
        
        # Update notes if provided
        if form.notes is not None:
            protocol.notes = form.notes
        
        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Protocol updated successfully.",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating protocol: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating protocol: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = UpdateProtocolForm(
        org_id=1,
        protocol_id=3,
        tags=["oncology", "phase-3"],
        status="in_progress",
        notes="Updated protocol with additional requirements"
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
