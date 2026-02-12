"""
Handler: Get Section Detail
Get detailed information for a specific section
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
from common.sqlalchemy_models.my_trials._main.my_trial_workflow_stages import MyTrialWorkflowStage


class SectionDetailForm(BaseModel):
    """Form for getting section details"""
    section_id: int = Field(..., description="Section ID to retrieve")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: SectionDetailForm, db: AsyncSession) -> StandardResponse:
    """
    Get detailed information for a specific section
    
    Args:
        form: Section detail form data
        db: Database session
        
    Returns:
        StandardResponse with section details
    """
    try:
        # Get section
        result = await db.execute(
            select(MyTrialSection).where(
                MyTrialSection.id == form.section_id
            )
        )
        section = result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Section not found",
                data=None
            )
        
        # Count workflow stages
        stage_result = await db.execute(
            select(func.count(MyTrialWorkflowStage.id)).where(
                MyTrialWorkflowStage.section_id == form.section_id
            )
        )
        stage_count = stage_result.scalar() or 0
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Section retrieved successfully",
            data={
                "id": section.id,
                "trial_id": section.trial_id,
                "module_id": section.module_id,
                "deliverable_id": section.deliverable_id,
                "name": section.name,
                "description": section.description,
                "sequence_order": section.sequence_order,
                "workflow_stage_count": stage_count,
                "created_at": section.created_at.isoformat() if section.created_at else None,
                "updated_at": section.updated_at.isoformat() if section.updated_at else None
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to get section details: {str(e)}",
            data=None
        )


# Test function
async def test_get_section_detail(db: AsyncSession):
    """Test section detail retrieval"""
    form = SectionDetailForm(
        section_id=1,
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
