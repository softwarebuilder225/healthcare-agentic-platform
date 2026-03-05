import logging
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel, Field, field_validator, model_validator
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
from common.utils.pydantic_validators import strip_required_string, strip_optional_string


logger = logging.getLogger(__name__)


class FeasibilityFormResponsePatchInput(BaseModel):
	question_id: str = Field(..., description="Question id")
	response_data: Optional[Any] = Field(None, description="Response payload")
	notes: Optional[str] = Field(None, description="Optional notes")

	_normalize_question_id = field_validator("question_id")(strip_required_string)
	_normalize_notes = field_validator("notes")(strip_optional_string)


class UpdateFeasibilityFormResponseForm(BaseModel):
	"""PATCH-style bulk upsert of a subset of responses."""

	sent_id: int = Field(..., description="FeasibilityFormSent id")
	responses: List[FeasibilityFormResponsePatchInput] = Field(..., description="Responses to upsert")

	user_id: int = Field(..., description="User id")
	org_id: int = Field(..., description="Active org id")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

	@model_validator(mode="after")
	def _validate_payload(self):
		if not self.responses:
			raise ValueError("responses must contain at least one item")
		seen: Set[str] = set()
		dups: Set[str] = set()
		for r in self.responses:
			qid = str(r.question_id)
			if qid in seen:
				dups.add(qid)
			seen.add(qid)
		if dups:
			raise ValueError(f"Duplicate question_id values in payload: {', '.join(sorted(dups))}")
		return self


class UpdateFeasibilityFormResponseRequest(BaseModel):
	"""API request model (frontend payload)."""

	responses: List[FeasibilityFormResponsePatchInput] = Field(..., description="Responses to upsert")


async def handler(form: UpdateFeasibilityFormResponseForm, db: DBSession):
	"""Upsert a subset of feasibility form responses for a sent record."""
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

		if int(sent_row.response_org_id) != int(form.org_id):
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Only the response organization can update form responses",
				data=None,
			)

		question_ids = [r.question_id for r in form.responses]

		# Validate question ids exist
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

		for item in form.responses:
			qid = str(item.question_id)
			existing = existing_by_qid.get(qid)
			if existing is None:
				row = FeasibilityFormResponse(
					form_uq_id=sent_row.form_uq_id,
					question_id=item.question_id,
					site_selection_id=sent_row.site_selection_id,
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
				# PATCH semantics: only overwrite provided fields
				fields_set = getattr(item, "model_fields_set", set())
				if "response_data" in fields_set:
					existing.response_data = item.response_data
				if "notes" in fields_set:
					existing.notes = item.notes
				existing.responded_by = form.user_id
				if hasattr(existing, "updated_by"):
					existing.updated_by = form.user_id
				updated_count += 1

		await db.commit()

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility form responses updated successfully",
			data={"sent_id": sent_row.id, "created_count": created_count, "updated_count": updated_count},
		)

	except Exception as e:
		logger.error(f"Error updating feasibility form responses: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error updating feasibility form responses: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = UpdateFeasibilityFormResponseForm(
		org_id=2,
		user_id=41,
		sent_id=1,
		responses=[
			FeasibilityFormResponsePatchInput(question_id="site_name", response_data="Updated Site"),
			FeasibilityFormResponsePatchInput(question_id="agree", notes="toggled"),
		],
	)
	print(test_handler(handler, request, stage="dev"))
