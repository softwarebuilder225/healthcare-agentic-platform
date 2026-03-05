import logging
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, or_, select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormResponse, FeasibilityFormSent


logger = logging.getLogger(__name__)


class DeleteFeasibilityFormResponseForm(BaseModel):
	"""Request model for deleting all responses for a sent feasibility form."""

	sent_id: int = Field(..., description="FeasibilityFormSent id")
	user_id: int = Field(..., description="User id")
	org_id: int = Field(..., description="Active org id")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")


async def handler(form: DeleteFeasibilityFormResponseForm, db: DBSession):
	"""Delete all feasibility form responses for the sent record (response org only)."""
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
				message="Only the response organization can delete form responses",
				data=None,
			)

		filters = and_(
			FeasibilityFormResponse.form_uq_id == sent_row.form_uq_id,
			FeasibilityFormResponse.sender_org_id == sent_row.sender_org_id,
			FeasibilityFormResponse.response_org_id == sent_row.response_org_id,
		)
		del_stmt = delete(FeasibilityFormResponse).where(filters)
		res = await db.execute(del_stmt)
		deleted_count = int(getattr(res, "rowcount", 0) or 0)

		await db.commit()

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility form responses deleted successfully",
			data={"sent_id": sent_row.id, "deleted_count": deleted_count},
		)

	except Exception as e:
		logger.error(f"Error deleting feasibility form responses: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error deleting feasibility form responses: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = DeleteFeasibilityFormResponseForm(
		org_id=2,
		user_id=41,
		sent_id=1,
	)
	print(test_handler(handler, request, stage="dev"))
