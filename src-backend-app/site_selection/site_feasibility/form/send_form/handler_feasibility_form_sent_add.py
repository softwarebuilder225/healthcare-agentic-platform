import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.enum import FeasibilityFormResponseStatus, PriorityType
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormTrial, FeasibilityFormSent
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import SiteSelectionActivity
from common.sqlalchemy_models.user.org import Organization
from common.utils.pydantic_validators import (
	clean_string_list,
	deduplicate_string_list,
	strip_optional_string,
	strip_required_string,
)


logger = logging.getLogger(__name__)


class AddFeasibilityFormSentForm(BaseModel):
	"""Request model for sending a feasibility form to another organization."""

	response_org_ids: List[int] = Field(..., description="Organizations receiving/responding to the form")
	site_selection_site_ids: List[int] = Field(..., description="Site selection site IDs to send the form to (one FeasibilityFormSent row per org × site pair)")
	status: Optional[str] = Field(None, description="Response status (default: sent)")
	sent_at: Optional[datetime] = Field(None, description="Sent timestamp (default: now)")
	tags: Optional[List[str]] = Field(None, description="Tags")
	notes: Optional[str] = Field(None, description="Notes")

	user_id: Optional[int] = Field(None, description="User id performing the action")	
	org_id: Optional[int] = Field(None, description="Sender organization id (active org)")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	form_uq_id: Optional[str] = Field(None, description="Form unique id")

	_normalize_required = field_validator("form_uq_id")(strip_required_string)
	_normalize_optional = field_validator("status", "notes")(strip_optional_string)
	_normalize_status = field_validator("status")(lambda v: strip_optional_string(v).lower() if v is not None else None)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)


class FeasibilityFormSentResponse(BaseModel):
	id: int
	form_uq_id: str
	module_id: Optional[int] = None
	site_selection_site_id: int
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


async def handler(form: AddFeasibilityFormSentForm, portal_session: DBSession, website_session: DBSession):
	"""Create a FeasibilityFormSent record (send a form)."""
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
		# Normalize recipients (bulk only)
		recipient_ids: Set[int] = set()
		recipient_ids.update(int(x) for x in (form.response_org_ids or []) if x is not None)
		if not recipient_ids:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="response_org_ids must contain at least one organization id",
				data=None,
			)

		site_ids: List[int] = list(set(form.site_selection_site_ids))
		if not site_ids:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="site_selection_site_ids must contain at least one site id",
				data=None,
			)

		# Ensure form exists
		form_stmt = select(FeasibilityFormTrial).where(
			FeasibilityFormTrial.form_uq_id == form.form_uq_id,
		)
		form_res = await portal_session.execute(form_stmt)
		form_row = form_res.scalar_one_or_none()
		if not form_row:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Feasibility form not found or access denied",
				data=None,
			)

		# Prevent duplicates — unique key is (form_uq_id, response_org_id, site_selection_site_id)
		dup_stmt = select(
			FeasibilityFormSent.response_org_id,
			FeasibilityFormSent.site_selection_site_id,
		).where(
			FeasibilityFormSent.form_uq_id == form.form_uq_id,
			FeasibilityFormSent.response_org_id.in_(list(recipient_ids)),
			FeasibilityFormSent.site_selection_site_id.in_(site_ids),
		)
		dup_res = await portal_session.execute(dup_stmt)
		dup_pairs: Set[tuple] = {(int(r[0]), int(r[1])) for r in dup_res.all()}

		# Pairs to create: all (org, site) combinations minus already-existing ones
		all_pairs = [(org_id, ss_id) for org_id in sorted(recipient_ids) for ss_id in site_ids]
		pairs_to_create = [(org_id, ss_id) for org_id, ss_id in all_pairs if (org_id, ss_id) not in dup_pairs]
		skipped_org_ids = sorted({org_id for org_id, ss_id in dup_pairs})

		if not pairs_to_create:
			return StandardResponse(
				status=ResponseStatus.SUCCESS,
				message="Form already sent to all provided organizations for all provided sites",
				data={"skipped_response_org_ids": skipped_org_ids},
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

		# Fetch org names once for activity details
		org_stmt = select(Organization.id, Organization.name).where(
			Organization.id.in_(list(recipient_ids))
		)
		org_res = await website_session.execute(org_stmt)
		org_name_by_id: Dict[int, str] = {row.id: row.name for row in org_res.all()}

		created_rows: List[FeasibilityFormSent] = []
		for response_org_id, ss_id in pairs_to_create:
			row = FeasibilityFormSent(
				form_uq_id=form.form_uq_id,
				trial_id=form.trial_id,
				module_id=form.module_id,
				site_selection_site_id=ss_id,
				response_org_id=response_org_id,
				status=status_value,
				sent_at=sent_at_value,
				tags=form.tags or [],
				notes=form.notes,
				created_by=form.user_id,
				updated_by=form.user_id,
			)
			portal_session.add(row)
			created_rows.append(row)

			# Create one activity per (org, site) pair inline
			org_name = org_name_by_id.get(response_org_id, f"Org {response_org_id}")
			activity = SiteSelectionActivity(
				site_selection_site_id=ss_id,
				activity_type="send_feasibility_form",
				activity_detail=f"Send feasibility form: {form_row.title} to {org_name}",
				activity_info={
					"feasibility_form_id": form.form_uq_id,
					"feasibility_form_name": form_row.title,
					"site_selection_id": form.module_id,
					"response_org_id": response_org_id,
					"response_org_name": org_name,
				},
				priority=PriorityType.MEDIUM,
				tags=[],
				notes=form.notes,
				created_by=form.user_id,
				updated_by=form.user_id,
			)
			portal_session.add(activity)

		await portal_session.commit()
		for row in created_rows:
			await portal_session.refresh(row)

		created_payload = [
			FeasibilityFormSentResponse(
				id=row.id,
				form_uq_id=row.form_uq_id,
				module_id=row.module_id,
				site_selection_site_id=row.site_selection_site_id,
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

		message = "Feasibility form sent successfully" if not skipped_org_ids else "Feasibility form sent successfully (some recipients already had the form)"
		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message=message,
			data={"created": created_payload, "skipped_response_org_ids": skipped_org_ids},
		)

	except Exception as e:
		logger.error(f"Error sending feasibility form: {str(e)}", exc_info=True)
		await portal_session.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error sending feasibility form: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = AddFeasibilityFormSentForm(
		org_id=1,
		user_id=69,
		trial_id=1,
		module_id=6,
		form_uq_id="ff-79485a9f",
		site_selection_site_ids=[25],
		response_org_ids=[1],
		notes="Please fill out",
	)
	result = test_handler(handler, request, stage="dev", db="mt")
	print(result)
