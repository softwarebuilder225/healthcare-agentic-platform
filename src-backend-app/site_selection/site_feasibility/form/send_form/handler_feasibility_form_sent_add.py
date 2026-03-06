import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.enum import FeasibilityFormResponseStatus
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormTrial, FeasibilityFormSent
from common.utils.pydantic_validators import (
	clean_string_list,
	deduplicate_string_list,
	strip_optional_string,
	strip_required_string,
)


logger = logging.getLogger(__name__)


class AddFeasibilityFormSentForm(BaseModel):
	"""Request model for sending a feasibility form to another organization."""

	form_uq_id: str = Field(..., description="Form unique id")
	site_selection_id: Optional[int] = Field(
		None,
		description="Site selection id (optional; defaults to the form's site_selection_id)",
	)
	response_org_ids: List[int] = Field(..., description="Organizations receiving/responding to the form")
	status: Optional[str] = Field(None, description="Response status (default: sent)")
	sent_at: Optional[datetime] = Field(None, description="Sent timestamp (default: now)")
	tags: Optional[List[str]] = Field(None, description="Tags")
	notes: Optional[str] = Field(None, description="Notes")

	user_id: int = Field(..., description="User id performing the action")	
	org_id: int = Field(..., description="Sender organization id (active org)")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

	_normalize_required = field_validator("form_uq_id")(strip_required_string)
	_normalize_optional = field_validator("status", "notes")(strip_optional_string)
	_normalize_status = field_validator("status")(lambda v: strip_optional_string(v).lower() if v is not None else None)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)


class AddFeasibilityFormSentRequest(BaseModel):
	"""API request model (frontend payload). user_id/org_id are set from user_context."""

	form_uq_id: str = Field(..., description="Form unique id")
	site_selection_id: Optional[int] = Field(
		None,
		description="Site selection id (optional; defaults to the form's site_selection_id)",
	)
	response_org_ids: List[int] = Field(..., description="Organizations receiving/responding to the form")
	status: Optional[str] = Field(None, description="Response status (default: sent)")
	sent_at: Optional[datetime] = Field(None, description="Sent timestamp (default: now)")
	tags: Optional[List[str]] = Field(None, description="Tags")
	notes: Optional[str] = Field(None, description="Notes")

	_normalize_required = field_validator("form_uq_id")(strip_required_string)
	_normalize_optional = field_validator("status", "notes")(strip_optional_string)
	_normalize_status = field_validator("status")(lambda v: strip_optional_string(v).lower() if v is not None else None)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)


class FeasibilityFormSentResponse(BaseModel):
	id: int
	form_uq_id: str
	site_selection_id: Optional[int] = None
	sender_org_id: int
	response_org_id: int
	status: str
	sent_at: Optional[str] = None
	tags: List[str] = []
	notes: Optional[str] = None
	created_at: str
	updated_at: str


class FeasibilityFormSentBulkResponse(BaseModel):
	created: List[FeasibilityFormSentResponse] = []
	skipped_response_org_ids: List[int] = []


async def handler(form: AddFeasibilityFormSentForm, db: DBSession):
	"""Create a FeasibilityFormSent record (send a form)."""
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

		# Normalize recipients (bulk only)
		recipient_ids: Set[int] = set()
		recipient_ids.update(int(x) for x in (form.response_org_ids or []) if x is not None)
		if not recipient_ids:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="response_org_ids must contain at least one organization id",
				data=None,
			)

		# Ensure form exists and is owned by sender org
		form_stmt = select(FeasibilityFormTrial).where(
			FeasibilityFormTrial.form_uq_id == form.form_uq_id,
			FeasibilityFormTrial.org_id == form.org_id,
		)
		form_res = await db.execute(form_stmt)
		form_row = form_res.scalar_one_or_none()
		if not form_row:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Feasibility form not found or access denied",
				data=None,
			)

		# Set/validate site_selection_id
		inferred_site_selection_id = getattr(form_row, "site_selection_id", None)
		if form.site_selection_id is not None and inferred_site_selection_id is not None:
			if int(form.site_selection_id) != int(inferred_site_selection_id):
				return StandardResponse(
					status=ResponseStatus.ERROR,
					message="site_selection_id does not match the form's site_selection_id",
					data=None,
				)
		site_selection_id_value = form.site_selection_id if form.site_selection_id is not None else inferred_site_selection_id

		# Prevent duplicates
		dup_stmt = select(FeasibilityFormSent.response_org_id).where(
			FeasibilityFormSent.form_uq_id == form.form_uq_id,
			FeasibilityFormSent.sender_org_id == form.org_id,
			FeasibilityFormSent.response_org_id.in_(list(recipient_ids)),
		)
		dup_res = await db.execute(dup_stmt)
		dup_ids = {int(r[0]) for r in dup_res.all()}  # rows are tuples

		to_create = sorted(list(recipient_ids - dup_ids))
		skipped = sorted(list(dup_ids))

		if not to_create:
			return StandardResponse(
				status=ResponseStatus.SUCCESS,
				message="Form already sent to all provided organizations",
				data={"skipped_response_org_ids": skipped},
			)

		status_value = (form.status or FeasibilityFormResponseStatus.SENT.value)
		valid = {e.value for e in FeasibilityFormResponseStatus}
		if status_value not in valid:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message=f"Invalid status '{status_value}'",
				data=None,
			)

		sent_at_value = form.sent_at or datetime.now(timezone.utc)

		created_rows: List[FeasibilityFormSent] = []
		for response_org_id in to_create:
			row = FeasibilityFormSent(
				form_uq_id=form.form_uq_id,
				site_selection_id=site_selection_id_value,
				sender_org_id=form.org_id,
				response_org_id=response_org_id,
				status=status_value,
				sent_at=sent_at_value,
				tags=form.tags or [],
				notes=form.notes,
				created_by=form.user_id,
				updated_by=form.user_id,
			)
			db.add(row)
			created_rows.append(row)

		await db.commit()
		for row in created_rows:
			await db.refresh(row)

		created_payload = [
			FeasibilityFormSentResponse(
				id=row.id,
				form_uq_id=row.form_uq_id,
				site_selection_id=row.site_selection_id,
				sender_org_id=row.sender_org_id,
				response_org_id=row.response_org_id,
				status=row.status.value if hasattr(row.status, "value") else str(row.status),
				sent_at=row.sent_at.isoformat() if row.sent_at else None,
				tags=row.tags or [],
				notes=row.notes,
				created_at=row.created_at.isoformat(),
				updated_at=row.updated_at.isoformat(),
			).model_dump()
			for row in created_rows
		]

		message = "Feasibility form sent successfully" if not skipped else "Feasibility form sent successfully (some recipients already had the form)"
		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message=message,
			data={"created": created_payload, "skipped_response_org_ids": skipped},
		)

	except Exception as e:
		logger.error(f"Error sending feasibility form: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error sending feasibility form: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = AddFeasibilityFormSentForm(
		org_id=1,
		user_id=41,
		form_uq_id="ff-bd608331",
		response_org_ids=[2],
		notes="Please fill out",
	)
	print(test_handler(handler, request, stage="dev"))
