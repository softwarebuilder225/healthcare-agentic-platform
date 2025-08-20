import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.enum import SectionStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol, SectionList

logger = logging.getLogger(__name__)


class GeneralFilterValuesForm(BaseModel):
    """Request model for general filter values"""
    module              : str = Field(..., description="Module name to get filter values for")
    active_org_id       : Optional[int] = Field(None, description="Active organization ID")
    protocol_id         : Optional[int] = Field(None, description="Selected Protocol ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "module"            : "trial_finder_dashboard",
                "active_org_id"     : 1,
            }
        }
    }


async def handler(form: GeneralFilterValuesForm, db: DBSession):
    """FastAPI async handler for general filter values"""
    try:
        org_id = form.active_org_id
        module = form.module
        
        # Initialize output
        output = {}
        
        if module == 'my_protocol_dashboard':
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(MyProtocol.tags, ','), 
                    ','
                )))
            ).where(MyProtocol.org_id == org_id).distinct()
            
            tags_result = await db.execute(tags_query)
            unique_tags = [tag[0] for tag in tags_result.fetchall()]
            
            output = {
                 'tags': unique_tags,
                'status' : [
                    { 'value': 'draft'          , 'label': 'Draft' },
                    { 'value': 'in_progress'    , 'label': 'In Progress'},
                    { 'value': 'in_review'      , 'label': 'In Review'},
                    { 'value': 'approved'       , 'label': 'Approved'},
                    { 'value': 'finalized'      , 'label': 'Finalized'},
                    { 'value': 'archived'       , 'label': 'Archived'}
                ]
            }

        elif module == 'sections_dashboard':
            if not form.protocol_id:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="protocol_id is required for sections_dashboard",
                    data=None
                )

            # Build the expression for flattening and lowering tags
            flattened_tags = func.array_to_string(SectionList.tags, ',', '')
            unnested_tags = func.unnest(func.string_to_array(flattened_tags, ','))
            lowered_tags = func.lower(unnested_tags)

            # Build the query
            stmt = select(lowered_tags).distinct().where(
                SectionList.protocol_id == form.protocol_id
            )

            # Execute the query asynchronously
            result = await db.execute(stmt)
            unique_tags = [row[0] for row in result.fetchall()]

            output = {
                'tags': unique_tags,
                'status': [
                    {'value': status.value, 'label': status.value.replace('_', ' ').title()}
                    for status in SectionStatus
                ]
            }

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Filter values retrieved successfully",
            data=output
        )

    except Exception as e:
        logger.error(f"Error in general filter values handler: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving filter values: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = GeneralFilterValuesForm(
        org_id= 1,
        module="my_protocol_dashboard",
        active_org_id=1,
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
