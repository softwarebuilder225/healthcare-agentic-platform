import logging
from typing import Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormTrial
from common.utils.pydantic_validators import strip_required_string


logger = logging.getLogger(__name__)


class DeleteFeasibilityFormOrgForm(BaseModel):
	"""Request model for deleting an organization feasibility form."""

	form_uq_id: str = Field(..., description="Form unique id")
	user_id: int = Field(..., description="User id deleting the form")
	org_id: int = Field(..., description="Organization id owning the form")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

	_normalize_form_uq_id = field_validator("form_uq_id")(strip_required_string)


async def handler(form: DeleteFeasibilityFormOrgForm, db: DBSession):
	"""Delete a feasibility form definition for an organization."""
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

		await db.delete(row)
		await db.commit()

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility form deleted successfully",
			data={"form_uq_id": form.form_uq_id},
		)

	except Exception as e:
		logger.error(f"Error deleting feasibility form: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error deleting feasibility form: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	print("Testing delete feasibility form org:")

	request = DeleteFeasibilityFormOrgForm(
		org_id=1,
		user_id=41,
		form_uq_id="ff-29e7f54c",
	)

	result = test_handler(handler, request, stage="dev")
	print(result)
