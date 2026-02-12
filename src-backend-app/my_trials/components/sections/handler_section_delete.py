"""
Handler: Delete Section
Delete a section and its associated workflow stages
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection


class DeleteSectionForm(BaseModel):
    """Form for deleting a section"""
    section_id: int = Field(..., description="Section ID to delete")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: DeleteSectionForm, db: AsyncSession) -> StandardResponse:
    """
    Delete a section (will cascade to workflow stages)
    
    Args:
        form: Section deletion form data
        db: Database session
        
    Returns:
        StandardResponse confirming deletion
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
        
        # Delete section (cascade will handle related records)
        await db.delete(section)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Section deleted successfully",
            data={
                "deleted_section_id": form.section_id
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to delete section: {str(e)}",
            data=None
        )


# Test function
async def test_delete_section(db: AsyncSession):
    """Test section deletion"""
    form = DeleteSectionForm(
        section_id=1,
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
