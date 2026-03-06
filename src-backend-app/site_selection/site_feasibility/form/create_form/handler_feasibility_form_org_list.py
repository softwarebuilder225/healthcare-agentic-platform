import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, desc, func, or_, select

from common.db.dependencies import DBSession
from common.models.api_models import PaginationRequest, ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormTrial
from common.utils.pagination import get_pagination_dict
from common.utils.pydantic_validators import strip_optional_string, clean_string_list


logger = logging.getLogger(__name__)


class ListFeasibilityFormOrgForm(BaseModel):
	"""Request model for listing feasibility forms for an organization."""

	# Filters
	site_selection_id: Optional[int] = Field(None, description="Filter by site selection id")
	status: Optional[List[str]] = Field(None, description="Filter by status")
	tags: Optional[List[str]] = Field(None, description="Filter by tags (any match)")
	search: Optional[str] = Field(None, description="Search in title/description/notes")

	pagination: PaginationRequest = Field(default_factory=PaginationRequest, description="Pagination parameters")

	user_id: int = Field(..., description="User id performing the action")
	org_id: int = Field(..., description="Organization id owning the forms")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

	_normalize_search = field_validator("search")(strip_optional_string)
	_normalize_lists = field_validator("tags", "status")(clean_string_list)


class FeasibilityFormOrgListItem(BaseModel):
	form_uq_id: str
	site_selection_id: int
	title: str
	description: Optional[str] = None
	status: str
	tags: List[str] = []
	created_at: str
	updated_at: str


async def handler(form: ListFeasibilityFormOrgForm, db: DBSession):
	"""List feasibility form definitions for an organization."""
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

		filters = [FeasibilityFormTrial.org_id == form.org_id]

		if form.site_selection_id is not None:
			filters.append(FeasibilityFormTrial.site_selection_id == form.site_selection_id)

		if form.status:
			filters.append(FeasibilityFormTrial.status.in_(form.status))

		if form.tags is not None:
			filters.append(
				or_(
					*(
						func.array_to_string(FeasibilityFormTrial.tags, ",").ilike(f"%{tag}%")
						for tag in form.tags
					)
				)
			)

		if form.search is not None:
			filters.append(
				or_(
					FeasibilityFormTrial.title.ilike(f"%{form.search}%"),
					FeasibilityFormTrial.description.ilike(f"%{form.search}%"),
					FeasibilityFormTrial.notes.ilike(f"%{form.search}%"),
				)
			)

		base_query = select(FeasibilityFormTrial).where(and_(*filters))

		# Total count
		count_query = select(func.count(FeasibilityFormTrial.id)).where(and_(*filters))
		total_result = await db.execute(count_query)
		total_count = total_result.scalar() or 0

		# Sorting
		sort_by = (form.pagination.sort_by or "created_at")
		sort_dir = (form.pagination.sort_dir or "desc").lower()

		sort_map = {
			"created_at": FeasibilityFormTrial.created_at,
			"updated_at": FeasibilityFormTrial.updated_at,
			"title": FeasibilityFormTrial.title,
			"status": FeasibilityFormTrial.status,
		}
		sort_column = sort_map.get(sort_by, FeasibilityFormTrial.created_at)
		if sort_dir == "desc":
			sort_column = desc(sort_column)

		query = base_query.order_by(sort_column)

		# Pagination
		page = form.pagination.page
		limit = form.pagination.limit
		query = query.offset(page * limit).limit(limit)

		result = await db.execute(query)
		rows = result.scalars().all()

		items: List[Dict[str, Any]] = [
			FeasibilityFormOrgListItem(
				form_uq_id=r.form_uq_id,
				site_selection_id=r.site_selection_id,
				title=r.title,
				description=r.description,
				status=r.status.value if hasattr(r.status, "value") else str(r.status),
				tags=r.tags or [],
				created_at=r.created_at.isoformat(),
				updated_at=r.updated_at.isoformat(),
			).model_dump()
			for r in rows
		]

		pagination = get_pagination_dict(total_count=total_count, page=page, limit=limit)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility forms retrieved successfully",
			data={"forms": items, "pagination": pagination},
		)

	except Exception as e:
		logger.error(f"Error retrieving feasibility forms: {str(e)}", exc_info=True)
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error retrieving feasibility forms: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = ListFeasibilityFormOrgForm(
		org_id=1,
		user_id=41,
		site_selection_id=4,
		status=None,
		tags=None,
		search=None,
		pagination={"page": 0, "limit": 20, "sort_by": "created_at", "sort_dir": "desc"},
	)

	print("Testing list feasibility form org:")
	result = test_handler(handler, request, stage="dev")
	print(result)
