import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, desc, func, or_, select

from common.db.dependencies import DBSession
from common.models.api_models import PaginationRequest, ResponseStatus, StandardResponse
from common.sqlalchemy_models.site_selection.feasibility import FeasibilityFormOrg, FeasibilityFormSent
from common.utils.pagination import get_pagination_dict
from common.utils.pydantic_validators import clean_string_list, strip_optional_string


logger = logging.getLogger(__name__)


class ListFeasibilityFormSentForm(BaseModel):
	"""Request model for listing sent/received feasibility forms for an organization."""

	# Filters
	form_uq_id: Optional[str] = Field(None, description="Filter by form unique id")
	site_selection_id: Optional[int] = Field(None, description="Filter by site selection id (via form definition)")
	status: Optional[List[str]] = Field(None, description="Filter by response status")
	tags: Optional[List[str]] = Field(None, description="Filter by tags (any match)")
	search: Optional[str] = Field(None, description="Search in notes")

	pagination: PaginationRequest = Field(default_factory=PaginationRequest, description="Pagination parameters")

	user_id: int = Field(..., description="User id performing the action")
	org_id: int = Field(..., description="Active organization id")

	_normalize_strings = field_validator("form_uq_id", "search")(strip_optional_string)
	_normalize_lists = field_validator("tags", "status")(clean_string_list)


class FeasibilityFormSentListItem(BaseModel):
	id: int
	form_uq_id: str
	sender_org_id: int
	response_org_id: int
	status: str
	sent_at: Optional[str] = None
	responded_at: Optional[str] = None
	score: Optional[float] = None
	tags: List[str] = []
	notes: Optional[str] = None
	created_at: str
	updated_at: str


async def handler(form: ListFeasibilityFormSentForm, db: DBSession):
	"""List sent/received feasibility forms for an organization."""
	try:
		filters = [or_(FeasibilityFormSent.sender_org_id == form.org_id, FeasibilityFormSent.response_org_id == form.org_id)]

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

		# Optional filter via form definition
		base_stmt = select(FeasibilityFormSent)
		if form.site_selection_id is not None:
			base_stmt = base_stmt.join(FeasibilityFormOrg, FeasibilityFormOrg.form_uq_id == FeasibilityFormSent.form_uq_id)
			filters.append(FeasibilityFormOrg.site_selection_id == form.site_selection_id)

		base_stmt = base_stmt.where(and_(*filters))

		# Total count
		count_stmt = select(func.count(FeasibilityFormSent.id))
		if form.site_selection_id is not None:
			count_stmt = count_stmt.select_from(FeasibilityFormSent).join(
				FeasibilityFormOrg, FeasibilityFormOrg.form_uq_id == FeasibilityFormSent.form_uq_id
			)
		else:
			count_stmt = count_stmt.select_from(FeasibilityFormSent)
		count_stmt = count_stmt.where(and_(*filters))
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
		rows = res.scalars().all()

		items: List[Dict[str, Any]] = [
			FeasibilityFormSentListItem(
				id=r.id,
				form_uq_id=r.form_uq_id,
				sender_org_id=r.sender_org_id,
				response_org_id=r.response_org_id,
				status=r.status.value if hasattr(r.status, "value") else str(r.status),
				sent_at=r.sent_at.isoformat() if r.sent_at else None,
				responded_at=r.responded_at.isoformat() if r.responded_at else None,
				score=float(r.score) if r.score is not None else None,
				tags=r.tags or [],
				notes=r.notes,
				created_at=r.created_at.isoformat(),
				updated_at=r.updated_at.isoformat(),
			).model_dump()
			for r in rows
		]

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
