import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormTrial
from common.utils.pydantic_validators import strip_optional_string


logger = logging.getLogger(__name__)


class GetFeasibilityFormOrgForm(BaseModel):
	"""Request model for fetching a single organization feasibility form."""

	form_uq_id: str = Field(..., description="Form unique id")
	user_id: int = Field(..., description="User id performing the action")
	org_id: Optional[int] = Field(None, description="Organization id (for permission check)")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

	_normalize_strings = field_validator("form_uq_id")(strip_optional_string)


class FeasibilityFormOrgGetResponse(BaseModel):
	form_uq_id: str
	site_selection_id: int
	title: str
	description: Optional[str] = None
	status: str
	form_structure: Dict[str, Any] = {}
	tags: List[str] = []
	notes: Optional[str] = None
	additional_info: Dict[str, Any] = {}
	created_at: str
	updated_at: str


async def handler(form: GetFeasibilityFormOrgForm, db: DBSession):
	"""Get a feasibility form definition for an organization by id."""
	try:
		# ── Permission check ─────────────────────────────────────────────
		if not form.is_kitsa_admin and form.trial_id and form.module_id and form.org_id:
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

		query = select(FeasibilityFormTrial).where(
			FeasibilityFormTrial.form_uq_id == form.form_uq_id,
		)
		result = await db.execute(query)
		row = result.scalar_one_or_none()

		if not row:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Feasibility form not found",
				data=None,
			)

		data = FeasibilityFormOrgGetResponse(
			form_uq_id=row.form_uq_id,
			site_selection_id=row.site_selection_id,
			title=row.title,
			description=row.description,
			status=row.status.value if hasattr(row.status, "value") else str(row.status),
			form_structure=row.form_structure or {},
			tags=row.tags or [],
			notes=row.notes,
			additional_info=row.additional_info or {},
			created_at=row.created_at.isoformat(),
			updated_at=row.updated_at.isoformat(),
		)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility form retrieved successfully",
			data={"form": data.model_dump()},
		)

	except Exception as e:
		logger.error(f"Error retrieving feasibility form: {str(e)}", exc_info=True)
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error retrieving feasibility form: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	print("Testing get feasibility form org:")

	request = GetFeasibilityFormOrgForm(
		org_id=1,
		user_id=41,
		form_uq_id="ff-bd608331",
	)

	result = test_handler(handler, request, stage="dev")
	print(result)
