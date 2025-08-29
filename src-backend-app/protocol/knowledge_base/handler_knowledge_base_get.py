import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from fastapi import HTTPException

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBase

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetKnowledgeBaseForm(BaseModel):
    """Form for fetching knowledge base entries for a protocol."""
    protocol_id         : int = Field(..., description="Protocol ID to fetch knowledge base entries for")

    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")

    model_config = {
        "json_schema_extra": {
            "example": {
                "protocol_id": 2,
                "user_id": 1,
                "org_id": 1
            }
        }
    }

class KnowledgeBaseItemResponse(BaseModel):
    """Response model for knowledge base entries"""
    id              : int
    protocol_id     : int
    document_name   : str
    source_type     : str
    tags            : Optional[List[str]] = None
    notes           : Optional[str] = None
    is_active       : bool



async def handler(form: GetKnowledgeBaseForm, db: DBSession) -> Dict[str, Any]:
    """
    Fetches knowledge base entries for a given protocol ID.
    """
    try:
        # First verify protocol exists and belongs to organization
        protocol_query = select(MyProtocol).where(
            MyProtocol.id == form.protocol_id,
            MyProtocol.org_id == form.org_id
        )
        protocol_result = await db.execute(protocol_query)
        protocol = protocol_result.scalar_one_or_none()
        
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        

        # Fetch active knowledge base entries for the protocol
        stmt = (
            select(KnowledgeBase) 
            .where(
                KnowledgeBase.protocol_id == form.protocol_id,
                KnowledgeBase.is_active.is_(True)
            )
        )
        result = await db.execute(stmt)
        records = result.scalars().all()

       # Convert SQLAlchemy objects to validated response models
        knowledge_base_items = []
        for kb in records:
            item = KnowledgeBaseItemResponse(
                id=kb.id,
                protocol_id=kb.protocol_id,
                document_name=kb.title or "",
                source_type=kb.source_type,
                tags=kb.tags if kb.tags else None,
                notes=kb.notes,
                is_active=kb.is_active,
            )
            knowledge_base_items.append(item.model_dump())

        if not knowledge_base_items:
            return StandardResponse(
                status=ResponseStatus.ERROR, 
                message="No knowledge base entries found for this protocol", 
                data=None
            )

        return StandardResponse(
            status=ResponseStatus.SUCCESS, 
            data=knowledge_base_items, 
            message="Knowledge base entries fetched successfully"
        )

    except Exception as e:
        logger.error(f"Error fetching knowledge base entries: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")


if __name__ == "__main__":
    import os
    from common.utils.utils_test import test_handler

    os.environ['TYPE'] = 'portal'
    os.environ['STAGE'] = 'dev'

    request = GetKnowledgeBaseForm(
        protocol_id=1,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)