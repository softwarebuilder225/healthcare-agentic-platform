import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteProtocolForm(BaseModel):
    """Request model for deleting a protocol"""
    user_id: int = Field(..., description="ID of the user requesting the deletion")
    org_id: int = Field(..., description="Organization ID")
    protocol_uq_id: str = Field(..., description="Unique protocol ID to delete")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "protocol_uq_id": "KP-A1B2C3D4"
            }
        }
    }


async def handler(form: DeleteProtocolForm, db: DBSession):
    try:
        # Find the protocol by unique ID and org_id
        query = select(MyProtocol).where(
            MyProtocol.protocol_uq_id == form.protocol_uq_id,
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
        
        # Delete the protocol directly without relying on cascade
        # This avoids issues with missing related tables
        delete_stmt = delete(MyProtocol).where(
            MyProtocol.protocol_uq_id == form.protocol_uq_id,
            MyProtocol.org_id == form.org_id
        )
        
        await db.execute(delete_stmt)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocol deleted successfully",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error deleting protocol: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting protocol: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    from datetime import datetime, timezone
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = DeleteProtocolForm(
        user_id=1,
        org_id=1,
        protocol_uq_id="KP-2AFC8629"
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
