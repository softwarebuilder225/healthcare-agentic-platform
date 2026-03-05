import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.orm import aliased

from common.db.dependencies import DBSession
from common.models.api_models import PaginationRequest, ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormSent
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionTrialInfo
from common.sqlalchemy_models.user.org import Organization
from common.utils.pagination import get_pagination_dict
from common.utils.pydantic_validators import clean_string_list, strip_optional_string


logger = logging.getLogger(__name__)


class ListFeasibilityFormSentForm(BaseModel):
	"""Request model for listing sent/received feasibility forms for an organization."""

	# Filters
	form_uq_id: Optional[str] = Field(None, description="Filter by form unique id")
	site_selection_id: Optional[int] = Field(None, description="Filter by site selection id")
	status: Optional[List[str]] = Field(None, description="Filter by response status")
	tags: Optional[List[str]] = Field(None, description="Filter by tags (any match)")
	search: Optional[str] = Field(None, description="Search in notes")

	pagination: PaginationRequest = Field(default_factory=PaginationRequest, description="Pagination parameters")

	user_id: int = Field(..., description="User id performing the action")
	org_id: int = Field(..., description="Active organization id")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

	_normalize_strings = field_validator("form_uq_id", "search")(strip_optional_string)
	_normalize_lists = field_validator("tags", "status")(clean_string_list)


class SenderOrgInfo(BaseModel):
	org_id: int
	org_uq_id: str
	org_name: str
	org_type: Optional[str] = None
	profile_id: Optional[str] = None
	profile_photo_original_url: Optional[str] = None
	profile_photo_thumbnail_url: Optional[str] = None
	profile_photo_medium_url: Optional[str] = None


class FeasibilityFormSentListItem(BaseModel):
	id: int
	form_uq_id: str
	site_selection_id: Optional[int] = None
	sender_org_info: Optional[SenderOrgInfo] = None
	response_org_id: int
	status: str
	sent_at: Optional[str] = None
	responded_at: Optional[str] = None
	score: Optional[float] = None
	tags: List[str] = []
	notes: Optional[str] = None

	# Trial / site selection context (optional; present when site_selection_id is set)
	trial_id: Optional[str] = None
	version_name: Optional[str] = None
	trial_title: Optional[str] = None
	conditions: Optional[List[str]] = None
	trial_info: Optional[str] = None

	created_at: str
	updated_at: str


async def handler(form: ListFeasibilityFormSentForm, db: DBSession):
	"""List sent/received feasibility forms for an organization."""
	try:
		# ── Permission check ─────────────────────────────────────────────
		if not form.is_kitsa_admin and form.trial_id and form.module_id:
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

		filters = [FeasibilityFormSent.response_org_id == form.org_id]

		if form.form_uq_id is not None:
			filters.append(FeasibilityFormSent.form_uq_id == form.form_uq_id)

		if form.status:
			filters.append(FeasibilityFormSent.status.in_(form.status))

		if form.tags is not None:
			filters.append(
				or_(*(
					func.array_to_string(FeasibilityFormSent.tags, ",").ilike(f"%{tag}%")
					for tag in form.tags
				))
			)

		if form.search is not None:
			filters.append(FeasibilityFormSent.notes.ilike(f"%{form.search}%"))

		if form.site_selection_id is not None:
			filters.append(FeasibilityFormSent.site_selection_id == form.site_selection_id)

		sender_org = aliased(Organization)
		base_stmt = (
			select(FeasibilityFormSent, MySiteSelection, SiteSelectionTrialInfo, sender_org)
			.outerjoin(MySiteSelection, FeasibilityFormSent.site_selection_id == MySiteSelection.id)
			.outerjoin(SiteSelectionTrialInfo, MySiteSelection.id == SiteSelectionTrialInfo.site_selection_id)
			.outerjoin(sender_org, FeasibilityFormSent.sender_org_id == sender_org.id)
			.where(and_(*filters))
		)

		# Total count
		count_stmt = select(func.count(FeasibilityFormSent.id)).select_from(FeasibilityFormSent).where(and_(*filters))
		count_res = await db.execute(count_stmt)
		total_count = count_res.scalar() or 0

		# Sorting
		sort_by = (form.pagination.sort_by or "created_at")
		sort_dir = (form.pagination.sort_dir or "desc").lower()

		sort_map = {
			"created_at": FeasibilityFormSent.created_at,
			"updated_at": FeasibilityFormSent.updated_at,
			"sent_at": FeasibilityFormSent.sent_at,
			"responded_at": FeasibilityFormSent.responded_at,
			"status": FeasibilityFormSent.status,
			"score": FeasibilityFormSent.score,
		}
		sort_col = sort_map.get(sort_by, FeasibilityFormSent.created_at)
		if sort_dir == "desc":
			sort_col = desc(sort_col)

		stmt = base_stmt.order_by(sort_col)

		# Pagination
		page = form.pagination.page
		limit = form.pagination.limit
		stmt = stmt.offset(page * limit).limit(limit)

		res = await db.execute(stmt)
		rows = res.all()

		items: List[Dict[str, Any]] = []
		for sent_row, site_selection_row, trial_info_row, sender_org_row in rows:
			sender_org_info = None
			if sender_org_row is not None:
				org_type_value = None
				if getattr(sender_org_row, "org_type", None) is not None:
					org_type_value = getattr(sender_org_row.org_type, "value", None) or str(sender_org_row.org_type)
				sender_org_info = SenderOrgInfo(
					org_id=sender_org_row.id,
					org_uq_id=sender_org_row.org_uq_id,
					org_name=sender_org_row.name,
					org_type=org_type_value,
					profile_id=sender_org_row.profile_id,
					profile_photo_original_url=sender_org_row.profile_photo_original_url,
					profile_photo_thumbnail_url=sender_org_row.profile_photo_thumbnail_url,
					profile_photo_medium_url=sender_org_row.profile_photo_medium_url,
				)

			items.append(
				FeasibilityFormSentListItem(
					id=sent_row.id,
					form_uq_id=sent_row.form_uq_id,
					site_selection_id=sent_row.site_selection_id,
					sender_org_info=sender_org_info,
					response_org_id=sent_row.response_org_id,
					status=sent_row.status.value if hasattr(sent_row.status, "value") else str(sent_row.status),
					sent_at=sent_row.sent_at.isoformat() if sent_row.sent_at else None,
					responded_at=sent_row.responded_at.isoformat() if sent_row.responded_at else None,
					score=float(sent_row.score) if sent_row.score is not None else None,
					tags=sent_row.tags or [],
					notes=sent_row.notes,
					trial_id=getattr(site_selection_row, "trial_id", None) if site_selection_row is not None else None,
					version_name=getattr(site_selection_row, "version_name", None) if site_selection_row is not None else None,
					trial_title=getattr(trial_info_row, "trial_title", None) if trial_info_row is not None else None,
					conditions=list(getattr(trial_info_row, "conditions", None) or []) if trial_info_row is not None else None,
					trial_info=getattr(trial_info_row, "trial_info", None) if trial_info_row is not None else None,
					created_at=sent_row.created_at.isoformat(),
					updated_at=sent_row.updated_at.isoformat(),
				).model_dump()
			)

		pagination = get_pagination_dict(total_count=total_count, page=page, limit=limit)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility forms sent retrieved successfully",
			data={"items": items, "pagination": pagination},
		)

	except Exception as e:
		logger.error(f"Error retrieving feasibility forms sent: {str(e)}", exc_info=True)
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error retrieving feasibility forms sent: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = ListFeasibilityFormSentForm(
		org_id=1,
		user_id=41,
		pagination={"page": 0, "limit": 20, "sort_by": "created_at", "sort_dir": "desc"},
	)
	print(test_handler(handler, request, stage="dev"))
