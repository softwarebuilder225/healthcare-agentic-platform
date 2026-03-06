import logging
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.enum import FeasibilityFormStatus
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormTrial


logger = logging.getLogger(__name__)


class PublishFeasibilityFormOrgForm(BaseModel):
	user_id: int = Field(..., description="User id updating the form")
	org_id: int = Field(..., description="Organization id owning the form")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")
	form_uq_id: str = Field(..., min_length=1)

	publish_note: Optional[str] = None


async def handler(form: PublishFeasibilityFormOrgForm, db: DBSession):
	"""Publish a feasibility form definition for an organization (sets status to active)."""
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

		stmt = select(FeasibilityFormTrial).where(
			FeasibilityFormTrial.form_uq_id == form.form_uq_id,
			FeasibilityFormTrial.org_id == form.org_id,
		)
		res = await db.execute(stmt)
		row: Optional[FeasibilityFormTrial] = res.scalar_one_or_none()
		if row is None:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Form not found",
				data=None,
			)

		row.status = FeasibilityFormStatus.ACTIVE.value
		if hasattr(row, "updated_by"):
			row.updated_by = form.user_id

		await db.commit()
		await db.refresh(row)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Published",
			data={
				"form_uq_id": row.form_uq_id,
				"status": row.status.value if hasattr(row.status, "value") else str(row.status),
			},
		)
	except Exception as e:
		await db.rollback()
		logger.error(f"Error publishing feasibility form: {str(e)}", exc_info=True)
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=str(e),
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	print("Testing publish feasibility form org:")

	request = PublishFeasibilityFormOrgForm(
		org_id=1,
		user_id=41,
		form_uq_id="ff-cd66a7bd",
	)

	result = test_handler(handler, request, stage="dev")
	print(result)
