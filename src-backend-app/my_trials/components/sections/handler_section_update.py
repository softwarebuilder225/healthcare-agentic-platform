"""
Handler: Update Section
Update an existing section
"""

from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage


class UpdateSectionForm(BaseModel):
    """Form for updating a section"""
    section_id: int = Field(..., description="Section ID to update")
    section_name: Optional[str] = Field(None, min_length=1, max_length=255, description="Section name")
    section_description: Optional[str] = Field(None, description="Section description")
    status: Optional[str] = Field(None, description="Section status")
    notes: Optional[str] = Field(None, description="Section notes")
    tags: Optional[List[str]] = Field(None, description="Section tags")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: UpdateSectionForm, db: AsyncSession) -> StandardResponse:
    """
    Update an existing section - only updates fields that were explicitly provided
    
    Args:
        form: Section update form data
        db: Database session
        
    Returns:
        StandardResponse with updated section data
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
        
        # Get only fields that were explicitly set (allows null values)
        update_data = form.model_dump(exclude_unset=True, exclude={'section_id', 'user_id', 'org_id'})
        
        # Update fields dynamically
        for field, value in update_data.items():
            if hasattr(section, field):
                setattr(section, field, value)
        
        # Special handling for tags - remove duplicates if provided
        if 'tags' in update_data and update_data['tags'] is not None:
            section.tags = list(set(update_data['tags']))
        
        section.updated_by = form.user_id
        
        await db.commit()
        await db.refresh(section)
        
        # Count workflow stages
        stage_result = await db.execute(
            select(func.count(MyTrialStage.id)).where(
                MyTrialStage.section_id == form.section_id
            )
        )
        stage_count = stage_result.scalar() or 0
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Section updated successfully",
            data={
                "id": section.id,
                "trial_id": section.trial_id,
                "module_id": section.module_id,
                "deliverable_id": section.deliverable_id,
                "section_type": section.section_type.value if section.section_type else None,
                "section_name": section.section_name,
                "section_description": section.section_description,
                "status": section.status.value if section.status else None,
                "notes": section.notes,
                "tags": section.tags or [],
                "stage_count": stage_count,
                "created_at": section.created_at.isoformat() if section.created_at else None,
                "updated_at": section.updated_at.isoformat() if section.updated_at else None
            }
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update section: {str(e)}",
            data=None
        )
        
    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update section: {str(e)}",
            data=None
        )


# Test function
async def test_update_section(db: AsyncSession):
    """Test section update"""
    form = UpdateSectionForm(
        section_id=1,
        section_name="Updated Section Name",
        section_description="Updated description",
        status="in_progress",
        user_id=1,
        org_id=1
    )
    
    result = await handler(form, db)
    print(f"Test Result: {result}")
    return result
