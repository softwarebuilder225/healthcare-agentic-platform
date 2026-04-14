import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import and_, delete, or_, select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.enum import FeasibilityFormResponseStatus, PriorityType
from common.sqlalchemy_models.my_trials.site_selection.feasibility import (
	FeasibilityFormQuestion,
	FeasibilityFormResponse,
	FeasibilityFormSent,
	FeasibilityFormTrial,
)
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import SiteSelectionActivity
from common.sqlalchemy_models.user.org import Organization
from common.sqlalchemy_models.user.user import User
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

	sent_id: 	Optional[int] = Field(None, description="FeasibilityFormSent id")
	responses: 	List[FeasibilityFormResponseInput] = Field(..., description="List of responses")

	# When called from a Submit button, we typically want to mark sent record as submitted.
	mark_submitted: bool = Field(True, description="If true, sets sent.status=submitted and sets responded_at")

	user_id: 	int = Field(..., description="User id submitting the responses")
	org_id: 	int = Field(..., description="Active org id (must be the response org)")
	trial_id: 	Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: 	Optional[int] = Field(None, description="Site Selection module ID (for permission check)")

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

	responses: List[FeasibilityFormResponseInput] = Field(..., description="List of responses")
	mark_submitted: bool = Field(True, description="If true, sets sent.status=submitted and sets responded_at")


async def handler(form: AddFeasibilityFormResponseForm, portal_session: DBSession, website_session: DBSession):
	"""Upsert feasibility form responses for a sent record (bulk)."""
	try:
		# ── Permission check ─────────────────────────────────────────────
		checker = PermissionChecker(portal_session)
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
			FeasibilityFormSent.response_org_id == form.org_id,
		)
		sent_res = await portal_session.execute(sent_stmt)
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
		q_res = await portal_session.execute(q_stmt)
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
			FeasibilityFormResponse.response_org_id == sent_row.response_org_id,
			FeasibilityFormResponse.question_id.in_(question_ids),
		)
		existing_stmt = select(FeasibilityFormResponse).where(filters)
		existing_res = await portal_session.execute(existing_stmt)
		existing_rows = existing_res.scalars().all()
		existing_by_qid: Dict[str, FeasibilityFormResponse] = {str(r.question_id): r for r in existing_rows}

		created_count = 0
		updated_count = 0

		for item in form.responses:
			qid = str(item.question_id)
			existing = existing_by_qid.get(qid)
			if existing is None:
				row = FeasibilityFormResponse(
					form_uq_id=sent_row.form_uq_id,
					question_id=item.question_id,
					module_id=sent_row.module_id,
					response_org_id=sent_row.response_org_id,
					response_data=item.response_data,
					responded_by=form.user_id,
					notes=item.notes,
					created_by=form.user_id,
					updated_by=form.user_id,
				)
				portal_session.add(row)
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

		# ── Create activity record ────────────────────────────────────────
		ss_id = sent_row.site_selection_site_id
		if ss_id:
			# Fetch form title from portal DB
			form_title_stmt = select(FeasibilityFormTrial.title).where(
				FeasibilityFormTrial.form_uq_id == sent_row.form_uq_id,
			)
			form_title_res = await portal_session.execute(form_title_stmt)
			form_title = form_title_res.scalar_one_or_none() or sent_row.form_uq_id

			# Fetch responding org name and user name from website DB
			org_name_stmt = select(Organization.name).where(Organization.id == form.org_id)
			org_name_res = await website_session.execute(org_name_stmt)
			org_name = org_name_res.scalar_one_or_none() or f"Org {form.org_id}"

			user_name_stmt = select(User.name).where(User.id == form.user_id)
			user_name_res = await website_session.execute(user_name_stmt)
			user_name = user_name_res.scalar_one_or_none() or f"User {form.user_id}"

			if form.mark_submitted:
				activity_type   = "submit_feasibility_form_response"
				activity_detail = f"Submitted feasibility form: {form_title} by {user_name} ({org_name})"
			elif updated_count > 0 and created_count == 0:
				activity_type   = "update_feasibility_form_response"
				activity_detail = f"Updated feasibility form responses: {form_title} by {user_name} ({org_name})"
			else:
				activity_type   = "save_feasibility_form_response"
				activity_detail = f"Saved feasibility form responses: {form_title} by {user_name} ({org_name})"

			activity = SiteSelectionActivity(
				site_selection_site_id=ss_id,
				activity_type=activity_type,
				activity_detail=activity_detail,
				activity_info={
					"feasibility_form_id": sent_row.form_uq_id,
					"feasibility_form_name": form_title,
					"site_selection_id": sent_row.module_id,
					"response_org_id": form.org_id,
					"response_org_name": org_name,
					"responded_by_user_id": form.user_id,
					"responded_by_user_name": user_name,
					"created_count": created_count,
					"updated_count": updated_count,
					"mark_submitted": form.mark_submitted,
				},
				priority=PriorityType.MEDIUM,
				tags=[],
				notes=None,
				created_by=form.user_id,
				updated_by=form.user_id,
			)
			portal_session.add(activity)

		await portal_session.commit()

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
		await portal_session.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error saving feasibility form responses: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = AddFeasibilityFormResponseForm(
		org_id=39,
		user_id=69,
		sent_id=1,
		mark_submitted=True,
		responses=[
			FeasibilityFormResponseInput(question_id="site_name", response_data="Example Site"),
			FeasibilityFormResponseInput(question_id="pi_experience", response_data="yes"),
		],
	)
	print(test_handler(handler, request, stage="dev", db="t"))
