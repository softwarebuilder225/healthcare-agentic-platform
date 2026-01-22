import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, desc, func, or_, select

from common.db.dependencies import DBSession
from common.models.api_models import PaginationRequest, ResponseStatus, StandardResponse
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.site_selection.feasibility import FeasibilityFormQuestion


logger = logging.getLogger(__name__)


class GetFeasibilityFormQuestionsForm(BaseModel):
	"""Request model for listing feasibility form questions from the global question bank."""

	# Optional filters
	search: Optional[str] = Field(None, description="Search in id/question_text/helper_text")
	category: Optional[str] = Field(None, description="Filter by category")
	question_type: Optional[List[str]] = Field(None, description="Filter by question types")
	tags: Optional[List[str]] = Field(None, description="Filter by tags (any match)")
	is_active: Optional[bool] = Field(True, description="Filter by active status (default: true)")

	pagination: PaginationRequest = Field(default_factory=PaginationRequest, description="Pagination parameters")

	user_id: Optional[int] = None
	org_id: Optional[int] = None

	@field_validator("search", "category")
	@classmethod
	def _strip_optional_strings(cls, v: Optional[str]) -> Optional[str]:
		if v is None:
			return None
		v = v.strip()
		return v or None

	@field_validator("tags")
	@classmethod
	def _clean_tags(cls, v: Optional[List[str]]) -> Optional[List[str]]:
		if v is None:
			return None
		clean = [t.strip() for t in v if t and t.strip()]
		return clean or None

	@field_validator("question_type")
	@classmethod
	def _clean_question_types(cls, v: Optional[List[str]]) -> Optional[List[str]]:
		if v is None:
			return None
		clean = [t.strip() for t in v if t and t.strip()]
		return clean or None


class FeasibilityFormQuestionListItem(BaseModel):
	id: str
	question_text: str
	question_type: str
	helper_text: Optional[str] = None
	options: Dict[str, Any] = {}
	validation_rules: Dict[str, Any] = {}
	default_value: Any = {}
	category: Optional[str] = None
	tags: List[str] = []
	is_active: bool
	usage_count: int
	created_at: str
	updated_at: str


async def handler(form: GetFeasibilityFormQuestionsForm, db: DBSession):
	"""List feasibility form questions from the global question bank."""
	try:
		filters = []

		if form.is_active is not None:
			filters.append(FeasibilityFormQuestion.is_active == bool(form.is_active))

		if form.category is not None:
			filters.append(FeasibilityFormQuestion.category.ilike(f"%{form.category}%"))

		if form.question_type:
			filters.append(FeasibilityFormQuestion.question_type.in_(form.question_type))

		if form.tags is not None:
			filters.append(
				or_(
					*(
						func.array_to_string(FeasibilityFormQuestion.tags, ",").ilike(f"%{tag}%")
						for tag in form.tags
					)
				)
			)

		if form.search is not None:
			filters.append(
				or_(
					FeasibilityFormQuestion.id.ilike(f"%{form.search}%"),
					FeasibilityFormQuestion.question_text.ilike(f"%{form.search}%"),
					FeasibilityFormQuestion.helper_text.ilike(f"%{form.search}%"),
				)
			)

		base_query = select(FeasibilityFormQuestion)
		if filters:
			base_query = base_query.where(and_(*filters))

		# Total count
		count_query = select(func.count(FeasibilityFormQuestion.id))
		if filters:
			count_query = count_query.where(and_(*filters))

		total_result = await db.execute(count_query)
		total_count = total_result.scalar() or 0

		# Sorting
		sort_by = form.pagination.sort_by
		sort_dir = (form.pagination.sort_dir or "asc").lower()

		sort_map = {
			"id": FeasibilityFormQuestion.id,
			"question_type": FeasibilityFormQuestion.question_type,
			"category": FeasibilityFormQuestion.category,
			"usage_count": FeasibilityFormQuestion.usage_count,
			"created_at": FeasibilityFormQuestion.created_at,
			"updated_at": FeasibilityFormQuestion.updated_at,
		}
		sort_column = sort_map.get(sort_by, FeasibilityFormQuestion.created_at)

		if sort_dir == "desc":
			sort_column = desc(sort_column)

		query = base_query.order_by(sort_column)

		# Pagination
		page = form.pagination.page
		limit = form.pagination.limit
		query = query.offset(page * limit).limit(limit)

		result = await db.execute(query)
		questions = result.scalars().all()

		def _to_item(q: FeasibilityFormQuestion) -> Dict[str, Any]:
			return FeasibilityFormQuestionListItem(
				id=q.id,
				question_text=q.question_text,
				question_type=q.question_type,
				helper_text=q.helper_text,
				options=q.options or {},
				validation_rules=q.validation_rules or {},
				default_value=q.default_value if q.default_value is not None else {},
				category=q.category,
				tags=q.tags or [],
				is_active=bool(q.is_active),
				usage_count=q.usage_count or 0,
				created_at=q.created_at.isoformat(),
				updated_at=q.updated_at.isoformat(),
			).model_dump()

		items = [_to_item(q) for q in questions]

		pagination = get_pagination_dict(total_count=total_count, page=page, limit=limit)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility form questions retrieved successfully",
			data={
				"questions": items,
				"pagination": pagination,
			},
		)

	except Exception as e:
		logger.error(f"Error retrieving feasibility form questions: {str(e)}", exc_info=True)
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error retrieving feasibility form questions: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	request = GetFeasibilityFormQuestionsForm(
		org_id=1,
		user_id=41,
		search=None,
		category=None,
		question_type=None,
		tags=None,
		is_active=True,
		pagination={
			"page": 0,
			"limit": 10,
			"sort_by": "created_at",
			"sort_dir": "desc",
		},
	)

	print("Testing list feasibility form questions:")
	result = test_handler(handler, request, stage="dev")
	print(result)

