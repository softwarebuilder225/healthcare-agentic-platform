import logging
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.enum import PriorityType
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormSent, FeasibilityFormTrial
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import SiteSelectionActivity
from common.sqlalchemy_models.user.org import Organization
from common.sqlalchemy_models.user.user import User


logger = logging.getLogger(__name__)


class DeleteFeasibilityFormSentForm(BaseModel):
	"""Request model for deleting a sent feasibility form record."""

	sent_id: int = Field(..., description="FeasibilityFormSent id")
	user_id: int = Field(..., description="User id deleting")
	org_id: int = Field(..., description="Active org id")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")


async def handler(form: DeleteFeasibilityFormSentForm, portal_session: DBSession, website_session: DBSession):
	"""Delete a feasibility form sent record (sender only)."""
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
		stmt = select(FeasibilityFormSent).where(
			FeasibilityFormSent.id == form.sent_id
		)
		res = await portal_session.execute(stmt)
		row = res.scalar_one_or_none()

		if not row:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Sent form record not found or access denied",
				data=None,
			)

		# Snapshot fields before deletion for activity creation
		form_uq_id          = row.form_uq_id
		response_org_id     = row.response_org_id
		ss_id               = row.site_selection_site_id
		trial_id            = row.trial_id or form.trial_id
		module_id           = row.module_id or form.module_id

		await portal_session.delete(row)
		await portal_session.flush()

		# ── Create activity records for the deletion ──────────────────────
		if trial_id and module_id:
			# Fetch the form title from the portal DB
			form_title_stmt = select(FeasibilityFormTrial.title).where(
				FeasibilityFormTrial.form_uq_id == form_uq_id,
			)
			form_title_res = await portal_session.execute(form_title_stmt)
			form_title = form_title_res.scalar_one_or_none() or form_uq_id

			# Fetch org name and deleting user's name from the website DB
			org_name_stmt = select(Organization.name).where(Organization.id == response_org_id)
			org_name_res = await website_session.execute(org_name_stmt)
			org_name = org_name_res.scalar_one_or_none() or f"Org {response_org_id}"

			user_name_stmt = select(User.name).where(User.id == form.user_id)
			user_name_res = await website_session.execute(user_name_stmt)
			deleted_by_name = user_name_res.scalar_one_or_none() or f"User {form.user_id}"

			activity = SiteSelectionActivity(
				site_selection_site_id=ss_id,
				activity_type="delete_feasibility_form_sent",
				activity_detail=f"Recalled feasibility form: {form_title} from {org_name} by {deleted_by_name}",
				activity_info={
					"feasibility_form_id": form_uq_id,
					"feasibility_form_name": form_title,
					"site_selection_id": module_id,
					"response_org_id": response_org_id,
					"response_org_name": org_name,
					"deleted_by_user_id": form.user_id,
					"deleted_by_user_name": deleted_by_name,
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
			message="Sent form record deleted successfully",
			data={"sent_id": form.sent_id},
		)

	except Exception as e:
		logger.error(f"Error deleting sent form record: {str(e)}", exc_info=True)
		await portal_session.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error deleting sent form record: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = DeleteFeasibilityFormSentForm(
		org_id=1,
		user_id=69,
		trial_id=1,
		module_id=6,
		sent_id=2
	)
	print(test_handler(handler, request, stage="dev", db="mt"))
