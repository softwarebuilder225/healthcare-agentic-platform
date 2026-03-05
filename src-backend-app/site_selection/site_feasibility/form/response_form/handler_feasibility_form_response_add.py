import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import and_, delete, or_, select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.enum import FeasibilityFormResponseStatus
from common.sqlalchemy_models.my_trials.site_selection.feasibility import (
	FeasibilityFormQuestion,
	FeasibilityFormResponse,
	FeasibilityFormSent,
)
from common.utils.pydantic_validators import strip_required_string, strip_optional_string


logger = logging.getLogger(__name__)


class FeasibilityFormResponseInput(BaseModel):
	question_id: str = Field(..., description="Question id (from feasibility_form_question_bank)")
	response_data: Any = Field(..., description="Response payload for the question")
	notes: Optional[str] = Field(None, description="Optional notes")

	_normalize_question_id = field_validator("question_id")(strip_required_string)
	_normalize_notes = field_validator("notes")(strip_optional_string)


class AddFeasibilityFormResponseForm(BaseModel):
	"""Request model for bulk-saving responses for a feasibility form submission."""

	sent_id: int = Field(..., description="FeasibilityFormSent id")
	responses: List[FeasibilityFormResponseInput] = Field(..., description="List of responses")

	# When called from a Submit button, we typically want to mark sent record as submitted.
	mark_submitted: bool = Field(True, description="If true, sets sent.status=submitted and sets responded_at")

	user_id: int = Field(..., description="User id submitting the responses")
	org_id: int = Field(..., description="Active org id (must be the response org)")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

	@model_validator(mode="after")
	def _validate_unique_question_ids(self):
		question_ids = [r.question_id for r in (self.responses or [])]
		if not question_ids:
			raise ValueError("responses must contain at least one item")
		seen: Set[str] = set()
		dups: Set[str] = set()
		for qid in question_ids:
			key = str(qid)
			if key in seen:
				dups.add(key)
			seen.add(key)
		if dups:
			raise ValueError(f"Duplicate question_id values in payload: {', '.join(sorted(dups))}")
		return self


class AddFeasibilityFormResponseRequest(BaseModel):
	"""API request model (frontend payload). user_id/org_id are set from user_context."""

	sent_id: int = Field(..., description="FeasibilityFormSent id")
	responses: List[FeasibilityFormResponseInput] = Field(..., description="List of responses")
	mark_submitted: bool = Field(True, description="If true, sets sent.status=submitted and sets responded_at")


async def handler(form: AddFeasibilityFormResponseForm, db: DBSession):
	"""Upsert feasibility form responses for a sent record (bulk)."""
	try:
		# ── Permission check ─────────────────────────────────────────────
		if not form.is_kitsa_admin and form.trial_id and form.module_id:
			checker = PermissionChecker(db)
			has_access, _ = await checker.check_module_access(
				user_id=form.user_id,
				org_id=form.org_id,
				trial_id=form.trial_id,
				module_id=form.module_id,
				required_level=AccessLevel.MEMBER,
			)
			if not has_access:
				return StandardResponse(
					status=ResponseStatus.ERROR,
					message="Access denied: insufficient permissions to perform this action",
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

		# Only the response org can submit/save responses
		if int(sent_row.response_org_id) != int(form.org_id):
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Only the response organization can submit form responses",
				data=None,
			)

		question_ids = [r.question_id for r in form.responses]

		# Validate questions exist
		q_stmt = select(FeasibilityFormQuestion.id).where(FeasibilityFormQuestion.id.in_(question_ids))
		q_res = await db.execute(q_stmt)
		found = {str(r[0]) for r in q_res.all()}
		missing = sorted([qid for qid in question_ids if str(qid) not in found])
		if missing:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message=f"Invalid question_id(s): {', '.join(missing)}",
				data=None,
			)

		# Fetch existing responses for this sent record and these questions
		filters = and_(
			FeasibilityFormResponse.form_uq_id == sent_row.form_uq_id,
			FeasibilityFormResponse.sender_org_id == sent_row.sender_org_id,
			FeasibilityFormResponse.response_org_id == sent_row.response_org_id,
			FeasibilityFormResponse.question_id.in_(question_ids),
		)
		existing_stmt = select(FeasibilityFormResponse).where(filters)
		existing_res = await db.execute(existing_stmt)
		existing_rows = existing_res.scalars().all()
		existing_by_qid: Dict[str, FeasibilityFormResponse] = {str(r.question_id): r for r in existing_rows}

		created_count = 0
		updated_count = 0

		site_selection_id_value = sent_row.site_selection_id

		for item in form.responses:
			qid = str(item.question_id)
			existing = existing_by_qid.get(qid)
			if existing is None:
				row = FeasibilityFormResponse(
					form_uq_id=sent_row.form_uq_id,
					question_id=item.question_id,
					site_selection_id=site_selection_id_value,
					sender_org_id=sent_row.sender_org_id,
					response_org_id=sent_row.response_org_id,
					response_data=item.response_data,
					responded_by=form.user_id,
					notes=item.notes,
					created_by=form.user_id,
					updated_by=form.user_id,
				)
				db.add(row)
				created_count += 1
			else:
				existing.response_data = item.response_data
				existing.notes = item.notes
				existing.responded_by = form.user_id
				if hasattr(existing, "updated_by"):
					existing.updated_by = form.user_id
				updated_count += 1

		# Mark submission status on FeasibilityFormSent (if requested)
		updated_sent_fields: List[str] = []
		if form.mark_submitted:
			sent_row.status = FeasibilityFormResponseStatus.SUBMITTED.value
			sent_row.responded_at = datetime.now(timezone.utc)
			if hasattr(sent_row, "updated_by"):
				sent_row.updated_by = form.user_id
			updated_sent_fields = ["status", "responded_at"]

		await db.commit()

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility form responses saved successfully",
			data={
				"sent_id": sent_row.id,
				"created_count": created_count,
				"updated_count": updated_count,
				"updated_sent_fields": updated_sent_fields,
			},
		)

	except Exception as e:
		logger.error(f"Error saving feasibility form responses: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error saving feasibility form responses: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = AddFeasibilityFormResponseForm(
		org_id=2,
		user_id=41,
		sent_id=1,
		mark_submitted=True,
		responses=[
			FeasibilityFormResponseInput(question_id="site_name", response_data="Example Site"),
			FeasibilityFormResponseInput(question_id="pi_experience", response_data="yes"),
		],
	)
	print(test_handler(handler, request, stage="dev"))
