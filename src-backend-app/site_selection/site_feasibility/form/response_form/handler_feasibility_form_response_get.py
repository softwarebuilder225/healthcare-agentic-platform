import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.feasibility import (
	FeasibilityFormQuestion,
	FeasibilityFormResponse,
	FeasibilityFormSent,
)


logger = logging.getLogger(__name__)


class GetFeasibilityFormResponseForm(BaseModel):
	"""Request model for fetching all responses for a sent feasibility form."""

	sent_id: int = Field(..., description="FeasibilityFormSent id")
	include_questions: bool = Field(False, description="Include question_text/helper_text metadata")

	user_id: int = Field(..., description="User id performing the action")
	org_id: int = Field(..., description="Active org id")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")


class FeasibilityFormResponseItem(BaseModel):
	question_id: str
	response_data: Any
	notes: Optional[str] = None
	responded_by: Optional[int] = None
	created_at: str
	updated_at: str

	question_text: Optional[str] = None
	helper_text: Optional[str] = None
	question_type: Optional[str] = None
	category: Optional[str] = None
	tags: Optional[List[str]] = None


class FeasibilityFormResponseGetResponse(BaseModel):
	sent_id: int
	form_uq_id: str
	site_selection_id: Optional[int] = None
	sender_org_id: int
	response_org_id: int
	responses: List[FeasibilityFormResponseItem] = []


async def handler(form: GetFeasibilityFormResponseForm, db: DBSession):
	"""Get all feasibility form responses for the given sent record."""
	try:
		# ── Permission check ─────────────────────────────────────────────
		if not form.is_kitsa_admin and form.trial_id and form.module_id:
			checker = PermissionChecker(db)
			has_access, _ = await checker.check_module_access(
				user_id=form.user_id,
				org_id=form.org_id,
				trial_id=form.trial_id,
				module_id=form.module_id,
				required_level=AccessLevel.VIEW,
			)
			if not has_access:
				return StandardResponse(
					status=ResponseStatus.ERROR,
					message="Access denied: insufficient permissions to view this resource",
					data=None,
				)

		sent_stmt = select(FeasibilityFormSent).where(
			FeasibilityFormSent.id == form.sent_id,
			or_(
				FeasibilityFormSent.sender_org_id == form.org_id,
				FeasibilityFormSent.response_org_id == form.org_id,
			),
		)
		sent_res = await db.execute(sent_stmt)
		sent_row = sent_res.scalar_one_or_none()
		if not sent_row:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Sent form record not found or access denied",
				data=None,
			)

		filters = and_(
			FeasibilityFormResponse.form_uq_id == sent_row.form_uq_id,
			FeasibilityFormResponse.sender_org_id == sent_row.sender_org_id,
			FeasibilityFormResponse.response_org_id == sent_row.response_org_id,
		)

		if form.include_questions:
			stmt = (
				select(FeasibilityFormResponse, FeasibilityFormQuestion)
				.outerjoin(FeasibilityFormQuestion, FeasibilityFormResponse.question_id == FeasibilityFormQuestion.id)
				.where(filters)
				.order_by(FeasibilityFormResponse.question_id.asc())
			)
			res = await db.execute(stmt)
			rows = res.all()
			items: List[Dict[str, Any]] = []
			for response_row, question_row in rows:
				items.append(
					FeasibilityFormResponseItem(
						question_id=response_row.question_id,
						response_data=response_row.response_data,
						notes=response_row.notes,
						responded_by=response_row.responded_by,
						created_at=response_row.created_at.isoformat(),
						updated_at=response_row.updated_at.isoformat(),
						question_text=getattr(question_row, "question_text", None) if question_row else None,
						helper_text=getattr(question_row, "helper_text", None) if question_row else None,
						question_type=getattr(question_row, "question_type", None) if question_row else None,
						category=getattr(question_row, "category", None) if question_row else None,
						tags=getattr(question_row, "tags", None) if question_row else None,
					).model_dump()
				)
		else:
			stmt = (
				select(FeasibilityFormResponse)
				.where(filters)
				.order_by(FeasibilityFormResponse.question_id.asc())
			)
			res = await db.execute(stmt)
			rows = res.scalars().all()
			items = [
				FeasibilityFormResponseItem(
					question_id=row.question_id,
					response_data=row.response_data,
					notes=row.notes,
					responded_by=row.responded_by,
					created_at=row.created_at.isoformat(),
					updated_at=row.updated_at.isoformat(),
				).model_dump()
				for row in rows
			]

		payload = FeasibilityFormResponseGetResponse(
			sent_id=sent_row.id,
			form_uq_id=sent_row.form_uq_id,
			site_selection_id=sent_row.site_selection_id,
			sender_org_id=sent_row.sender_org_id,
			response_org_id=sent_row.response_org_id,
			responses=items,
		)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility form responses fetched successfully",
			data={"responses": payload.model_dump()},
		)

	except Exception as e:
		logger.error(f"Error fetching feasibility form responses: {str(e)}", exc_info=True)
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error fetching feasibility form responses: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = GetFeasibilityFormResponseForm(
		org_id=1,
		user_id=41,
		sent_id=1,
		include_questions=True,
	)
	print(test_handler(handler, request, stage="dev"))
