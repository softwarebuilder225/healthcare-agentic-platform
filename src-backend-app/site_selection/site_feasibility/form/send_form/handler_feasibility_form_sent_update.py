import logging
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import or_, select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.enum import FeasibilityFormResponseStatus
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormSent
from common.utils.pydantic_validators import clean_string_list, deduplicate_string_list, strip_optional_string


logger = logging.getLogger(__name__)


class UpdateFeasibilityFormSentForm(BaseModel):	
	"""Request model for partially updating a sent feasibility form record (PATCH semantics)."""

	sent_id: int = Field(..., description="FeasibilityFormSent id")
	status: Optional[str] = Field(None, description="Response status")
	sent_at: Optional[datetime] = Field(None, description="Sent timestamp")
	responded_at: Optional[datetime] = Field(None, description="Responded timestamp")
	score: Optional[float] = Field(None, description="Score")
	tags: Optional[List[str]] = Field(None, description="Tags")
	notes: Optional[str] = Field(None, description="Notes")

	user_id: int = Field(..., description="User id updating the record")
	org_id: int = Field(..., description="Active org id")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

	_normalize_optional_strings = field_validator("status", "notes")(strip_optional_string)
	_normalize_status = field_validator("status")(lambda v: strip_optional_string(v).lower() if v is not None else None)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)

	@model_validator(mode="after")
	def _validate_has_updates(self):
		fields_set = getattr(self, "model_fields_set", set())
		updatable = {"status", "sent_at", "responded_at", "score", "tags", "notes"}
		if not (fields_set & updatable):
			raise ValueError("No updates provided")
		return self


class UpdateFeasibilityFormSentRequest(BaseModel):	
	"""API request model (frontend payload). user_id/org_id/sent_id set from route/user_context."""

	status: Optional[str] = Field(None, description="Response status")
	sent_at: Optional[datetime] = Field(None, description="Sent timestamp")
	responded_at: Optional[datetime] = Field(None, description="Responded timestamp")
	score: Optional[float] = Field(None, description="Score")
	tags: Optional[List[str]] = Field(None, description="Tags")
	notes: Optional[str] = Field(None, description="Notes")

	_normalize_optional_strings = field_validator("status", "notes")(strip_optional_string)
	_normalize_status = field_validator("status")(lambda v: strip_optional_string(v).lower() if v is not None else None)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)


async def handler(form: UpdateFeasibilityFormSentForm, db: DBSession):
	"""Partially update a feasibility form sent record."""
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

		stmt = select(FeasibilityFormSent).where(
			FeasibilityFormSent.id == form.sent_id,
			or_(FeasibilityFormSent.sender_org_id == form.org_id, FeasibilityFormSent.response_org_id == form.org_id),
		)
		res = await db.execute(stmt)
		row = res.scalar_one_or_none()

		if not row:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Sent form record not found or access denied",
				data=None,
			)

		fields_set = getattr(form, "model_fields_set", set())
		updated_fields: List[str] = []

		if "status" in fields_set:
			if form.status is None:
				return StandardResponse(status=ResponseStatus.ERROR, message="status cannot be null", data=None)
			valid = {e.value for e in FeasibilityFormResponseStatus}
			if form.status not in valid:
				return StandardResponse(status=ResponseStatus.ERROR, message=f"Invalid status '{form.status}'", data=None)
			row.status = form.status
			updated_fields.append("status")

		if "sent_at" in fields_set:
			row.sent_at = form.sent_at
			updated_fields.append("sent_at")

		if "responded_at" in fields_set:
			row.responded_at = form.responded_at
			updated_fields.append("responded_at")

		if "score" in fields_set:
			row.score = form.score
			updated_fields.append("score")

		if "tags" in fields_set:
			row.tags = form.tags or []
			updated_fields.append("tags")

		if "notes" in fields_set:
			row.notes = form.notes
			updated_fields.append("notes")

		if hasattr(row, "updated_by"):
			row.updated_by = form.user_id

		await db.commit()

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message=f"Sent form record updated successfully. Updated fields: {', '.join(updated_fields)}",
			data={"sent_id": row.id, "updated_fields": updated_fields},
		)

	except Exception as e:
		logger.error(f"Error updating sent form record: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error updating sent form record: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = UpdateFeasibilityFormSentForm(
		org_id=1,
		user_id=41,
		sent_id=1,
		status="viewed",
	)
	print(test_handler(handler, request, stage="dev"))
