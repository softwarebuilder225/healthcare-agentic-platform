import logging
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.enum import PriorityType
from common.sqlalchemy_models.my_trials.site_selection.feasibility import (
	FeasibilityFormResponse,
	FeasibilityFormSent,
	FeasibilityFormTrial,
)
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import SiteSelectionActivity
from common.sqlalchemy_models.user.org import Organization
from common.sqlalchemy_models.user.user import User


logger = logging.getLogger(__name__)


class DeleteFeasibilityFormResponseForm(BaseModel):
	"""Request model for deleting all responses for a sent feasibility form."""

	sent_id: int = Field(..., description="FeasibilityFormSent id")
	user_id: int = Field(..., description="User id")
	org_id: int = Field(..., description="Active org id")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")


async def handler(form: DeleteFeasibilityFormResponseForm, portal_session: DBSession, website_session: DBSession):
	"""Delete all feasibility form responses for the sent record (response org only)."""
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
		sent_stmt = select(FeasibilityFormSent).where(
			FeasibilityFormSent.id == form.sent_id,
			FeasibilityFormSent.response_org_id == form.org_id,
		)
		sent_res = await portal_session.execute(sent_stmt)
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
			FeasibilityFormResponse.response_org_id == sent_row.response_org_id,
		)
		del_stmt = delete(FeasibilityFormResponse).where(filters)
		res = await portal_session.execute(del_stmt)
		deleted_count = int(getattr(res, "rowcount", 0) or 0)

		# ── Create activity record ────────────────────────────────────────
		ss_id = sent_row.site_selection_site_id
		if ss_id:
			form_title_stmt = select(FeasibilityFormTrial.title).where(
				FeasibilityFormTrial.form_uq_id == sent_row.form_uq_id,
			)
			form_title_res = await portal_session.execute(form_title_stmt)
			form_title = form_title_res.scalar_one_or_none() or sent_row.form_uq_id

			org_name_stmt = select(Organization.name).where(Organization.id == form.org_id)
			org_name_res = await website_session.execute(org_name_stmt)
			org_name = org_name_res.scalar_one_or_none() or f"Org {form.org_id}"

			user_name_stmt = select(User.name).where(User.id == form.user_id)
			user_name_res = await website_session.execute(user_name_stmt)
			user_name = user_name_res.scalar_one_or_none() or f"User {form.user_id}"

			activity = SiteSelectionActivity(
				site_selection_site_id=ss_id,
				activity_type="delete_feasibility_form_response",
				activity_detail=f"Deleted feasibility form responses: {form_title} by {user_name} ({org_name})",
				activity_info={
					"feasibility_form_id": sent_row.form_uq_id,
					"feasibility_form_name": form_title,
					"site_selection_id": sent_row.module_id,
					"response_org_id": form.org_id,
					"response_org_name": org_name,
					"deleted_by_user_id": form.user_id,
					"deleted_by_user_name": user_name,
					"deleted_count": deleted_count,
				},
				priority=PriorityType.MEDIUM,
				tags=[],
				notes=None,
				created_by=form.user_id,
				updated_by=form.user_id,
			)
			portal_session.add(activity)

		await portal_session.commit()

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility form responses deleted successfully",
			data={"sent_id": sent_row.id, "deleted_count": deleted_count},
		)

	except Exception as e:
		logger.error(f"Error deleting feasibility form responses: {str(e)}", exc_info=True)
		await portal_session.rollback()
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
