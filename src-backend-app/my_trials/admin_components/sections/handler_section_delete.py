"""
Handler: Delete Section
Delete a section and explicitly clean up all related records across every table
that holds a section_id foreign key.
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import (
    MyTrialSection,
    MyTrialSectionContext,
    MyTrialStage,
)
from common.sqlalchemy_models.my_trials._main.workflow import (
    StageContent,
    StageContentAssociation,
    DirectContentBlock,
    DirectContentActivity,
)
from common.sqlalchemy_models.my_trials._main.my_trial_team_access import (
    MyTrialTeamSectionAccess,
)
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import (
    MyTrialUserSectionAccess,
    MyTrialUserStageAccess,
)
from common.sqlalchemy_models.my_trials._main.knowledge_base import (
    KnowledgeBaseAssociations,
)
from common.sqlalchemy_models.my_trials._agent.chat import Conversation


class DeleteSectionForm(BaseModel):
    """Form for deleting a section"""
    section_id: int = Field(..., description="Section ID to delete")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: DeleteSectionForm, db: AsyncSession) -> StandardResponse:
    """
    Delete a section and all related records.

    Explicitly deletes from every table that holds a section_id FK, in an order
    that respects FK constraints between those tables (e.g. stage-access before
    stages, activity before blocks).

    Args:
        form: Section deletion form data
        db: Database session

    Returns:
        StandardResponse confirming deletion
    """
    try:
        # Verify section exists
        result = await db.execute(
            select(MyTrialSection).where(MyTrialSection.id == form.section_id)
        )
        section = result.scalar_one_or_none()

        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Section not found",
                data=None
            )

        sid = form.section_id

        # 1. Stage-level access (references both section_id and stage_id — must go before stages)
        await db.execute(delete(MyTrialUserStageAccess).where(MyTrialUserStageAccess.section_id == sid))

        # 2. Section-level access
        await db.execute(delete(MyTrialUserSectionAccess).where(MyTrialUserSectionAccess.section_id == sid))
        await db.execute(delete(MyTrialTeamSectionAccess).where(MyTrialTeamSectionAccess.section_id == sid))

        # 3. Stages (after access rows that reference stage_id)
        await db.execute(delete(MyTrialStage).where(MyTrialStage.section_id == sid))

        # 4. Workflow content — associations before content (association.content_id → stage_content)
        await db.execute(delete(StageContentAssociation).where(StageContentAssociation.section_id == sid))
        await db.execute(delete(StageContent).where(StageContent.section_id == sid))

        # 5. Direct content — activity before blocks (activity.block_id → direct_content_blocks)
        await db.execute(delete(DirectContentActivity).where(DirectContentActivity.section_id == sid))
        await db.execute(delete(DirectContentBlock).where(DirectContentBlock.section_id == sid))

        # 6. Section context
        await db.execute(delete(MyTrialSectionContext).where(MyTrialSectionContext.section_id == sid))

        # 7. Conversations tied to this section
        await db.execute(delete(Conversation).where(Conversation.section_id == sid))

        # 8. Knowledge base associations
        await db.execute(delete(KnowledgeBaseAssociations).where(KnowledgeBaseAssociations.section_id == sid))

        # 9. Finally delete the section itself
        await db.delete(section)
        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Section deleted successfully",
            data={"deleted_section_id": sid}
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to delete section: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = DeleteSectionForm(
        section_id=2,
        user_id=33,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
