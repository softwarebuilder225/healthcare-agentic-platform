import logging
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormSent


logger = logging.getLogger(__name__)


class DeleteFeasibilityFormSentForm(BaseModel):
	"""Request model for deleting a sent feasibility form record."""

	sent_id: int = Field(..., description="FeasibilityFormSent id")
	user_id: int = Field(..., description="User id deleting")
	org_id: int = Field(..., description="Active org id")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")


async def handler(form: DeleteFeasibilityFormSentForm, db: DBSession):
	"""Delete a feasibility form sent record (sender only)."""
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
			FeasibilityFormSent.sender_org_id == form.org_id,
		)
		res = await db.execute(stmt)
		row = res.scalar_one_or_none()

		if not row:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Sent form record not found or access denied",
				data=None,
			)

		await db.delete(row)
		await db.commit()

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Sent form record deleted successfully",
			data={"sent_id": form.sent_id},
		)

	except Exception as e:
		logger.error(f"Error deleting sent form record: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error deleting sent form record: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = DeleteFeasibilityFormSentForm(org_id=1, user_id=41, sent_id=1)
	print(test_handler(handler, request, stage="dev"))
