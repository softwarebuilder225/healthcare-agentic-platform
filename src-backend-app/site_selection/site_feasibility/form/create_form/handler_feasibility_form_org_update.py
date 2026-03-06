import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.enum import FeasibilityFormStatus
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormTrial
from common.utils.pydantic_validators import strip_required_string, strip_optional_string, clean_string_list, deduplicate_string_list


logger = logging.getLogger(__name__)


class UpdateFeasibilityFormOrgForm(BaseModel):
	"""Request model for partially updating an organization feasibility form (PATCH semantics)."""

	form_uq_id: str = Field(..., description="Form unique id")
	title: Optional[str] = Field(None, description="Form title")
	description: Optional[str] = Field(None, description="Form description")
	status: Optional[str] = Field(None, description="Form status (draft, active, completed, archived)")
	form_structure: Optional[Dict[str, Any]] = Field(None, description="Form structure JSON")
	tags: Optional[List[str]] = Field(None, description="Tags")
	notes: Optional[str] = Field(None, description="Notes")
	additional_info: Optional[Dict[str, Any]] = Field(None, description="Additional info JSON")

	user_id: int = Field(..., description="User id updating the form")
	org_id: int = Field(..., description="Organization id owning the form")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

	_normalize_required_if_present = field_validator("title")(lambda v: strip_required_string(v) if v is not None else None)
	_normalize_optional_strings = field_validator("form_uq_id", "description", "notes")(strip_optional_string)
	_normalize_status = field_validator("status")(lambda v: strip_optional_string(v).lower() if v is not None else None)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)

	@model_validator(mode="after")
	def _validate_has_updates(self):
		fields_set = getattr(self, "model_fields_set", set())
		updatable = {"title", "description", "status", "form_structure", "tags", "notes", "additional_info"}
		if not (fields_set & updatable):
			raise ValueError("No updates provided")
		return self


class UpdateFeasibilityFormOrgRequest(BaseModel):
	"""API request model (frontend payload). org_id/user_id/form_uq_id are set from route/user_context."""

	title: Optional[str] = Field(None, description="Form title")
	description: Optional[str] = Field(None, description="Form description")
	status: Optional[str] = Field(None, description="Form status (draft, active, completed, archived)")
	form_structure: Optional[Dict[str, Any]] = Field(None, description="Form structure JSON")
	tags: Optional[List[str]] = Field(None, description="Tags")
	notes: Optional[str] = Field(None, description="Notes")
	additional_info: Optional[Dict[str, Any]] = Field(None, description="Additional info JSON")

	_normalize_required_if_present = field_validator("title")(lambda v: strip_required_string(v) if v is not None else None)
	_normalize_optional_strings = field_validator("description", "notes")(strip_optional_string)
	_normalize_status = field_validator("status")(lambda v: strip_optional_string(v).lower() if v is not None else None)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)


async def handler(form: UpdateFeasibilityFormOrgForm, db: DBSession):
	"""Partially update a feasibility form definition for an organization."""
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

		query = select(FeasibilityFormTrial).where(
			FeasibilityFormTrial.form_uq_id == form.form_uq_id,
			FeasibilityFormTrial.org_id == form.org_id,
		)
		result = await db.execute(query)
		row = result.scalar_one_or_none()

		if not row:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Feasibility form not found or access denied",
				data=None,
			)

		fields_set = getattr(form, "model_fields_set", set())
		updated_fields: List[str] = []

		if "title" in fields_set:
			row.title = form.title
			updated_fields.append("title")

		if "description" in fields_set:
			row.description = form.description
			updated_fields.append("description")

		if "status" in fields_set:
			if form.status is None:
				return StandardResponse(
					status=ResponseStatus.ERROR,
					message="status cannot be null",
					data=None,
				)
			if form.status not in {e.value for e in FeasibilityFormStatus}:
				return StandardResponse(
					status=ResponseStatus.ERROR,
					message=f"Invalid status '{form.status}'",
					data=None,
				)
			row.status = form.status
			updated_fields.append("status")

		if "form_structure" in fields_set:
			row.form_structure = form.form_structure or {}
			updated_fields.append("form_structure")

		if "tags" in fields_set:
			row.tags = form.tags or []
			updated_fields.append("tags")

		if "notes" in fields_set:
			row.notes = form.notes
			updated_fields.append("notes")

		if "additional_info" in fields_set:
			row.additional_info = form.additional_info or {}
			updated_fields.append("additional_info")

		if hasattr(row, "updated_by"):
			row.updated_by = form.user_id

		await db.commit()

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message=f"Feasibility form updated successfully. Updated fields: {', '.join(updated_fields)}",
			data={"updated_fields": updated_fields, "form_uq_id": row.form_uq_id},
		)

	except Exception as e:
		logger.error(f"Error updating feasibility form: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error updating feasibility form: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	print("Testing update feasibility form org:")

	request = UpdateFeasibilityFormOrgForm(
		org_id=1,
		user_id=41,
		form_uq_id="ff-bd608331",
		title="Updated Site Feasibility Form",
		status="active",
		tags=["feasibility", "updated"],
	)

	result = test_handler(handler, request, stage="dev")
	print(result)
