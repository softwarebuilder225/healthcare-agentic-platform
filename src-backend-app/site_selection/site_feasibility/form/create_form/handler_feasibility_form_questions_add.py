import logging
from typing import Any, Dict, List, Optional
import re

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.utils.util_user_permissions import check_kitsa_admin_status
from common.sqlalchemy_models.site_selection.feasibility import FeasibilityFormQuestion


logger = logging.getLogger(__name__)


class AddFeasibilityFormQuestionForm(BaseModel):
	"""Request model for adding a question to the global feasibility question bank."""
	question_id: str = Field(..., description="Unique identifier for the question", max_length=100)
	question_text: str = Field(..., description="Question prompt text")
	question_type: str = Field(..., description="Field type (text, textarea, dropdown, radio, checkbox, date, number, etc.)")
	helper_text: Optional[str] = Field(None, description="Optional helper text")

	options: Optional[Dict[str, Any]] = Field(None, description="Options for dropdown/radio/checkbox")
	validation_rules: Optional[Dict[str, Any]] = Field(None, description="Validation config (required, min/max, regex, etc.)")
	default_value: Optional[Any] = Field(None, description="Default value")

	category: Optional[str] = Field(None, description="Category grouping")
	tags: Optional[List[str]] = Field(None, description="Tags for filtering")
	is_active: Optional[bool] = Field(True, description="Whether question is active")

	user_id: Optional[int] = None
	org_id: Optional[int] = None


class FeasibilityFormQuestionResponse(BaseModel):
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



async def handler(form: AddFeasibilityFormQuestionForm, db: DBSession):
	"""Create a new feasibility form question in the global bank."""
	try:
		if not check_kitsa_admin_status(form.user_id, db):
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Permission denied: User is not a Kitsa admin",
				data=None
			)

		question_id = form.question_id
		tags = list({t.strip() for t in (form.tags or []) if t and t.strip()})

		# Prepare question data
		question_data = {
			"id": question_id,
			"question_text": form.question_text,
			"question_type": form.question_type,
			"helper_text": form.helper_text,
			"options": form.options or {},
			"validation_rules": form.validation_rules or {},
			"default_value": form.default_value if form.default_value is not None else {},
			"category": form.category,
			"tags": tags,
			"is_active": True if form.is_active is None else bool(form.is_active),
			"usage_count": 0,
		}

		# Use upsert to handle conflict in single query
		stmt = insert(FeasibilityFormQuestion).values(**question_data).on_conflict_do_nothing(index_elements=["id"]).returning(FeasibilityFormQuestion)
		result = await db.execute(stmt)
		await db.commit()

		# Check if row was inserted or conflicted
		new_question = result.scalar_one_or_none()
		if new_question is None:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message=f"Question with ID '{question_id}' already exists",
				data={"question_id": question_id},
			)
		response = FeasibilityFormQuestionResponse(
			id=new_question.id,
			question_text=new_question.question_text,
			question_type=new_question.question_type,
			helper_text=new_question.helper_text,
			options=new_question.options or {},
			validation_rules=new_question.validation_rules or {},
			default_value=new_question.default_value if new_question.default_value is not None else {},
			category=new_question.category,
			tags=new_question.tags or [],
			is_active=bool(new_question.is_active),
			usage_count=new_question.usage_count or 0,
			created_at=new_question.created_at.isoformat(),
			updated_at=new_question.updated_at.isoformat(),
		)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility form question created successfully",
			data={"question": response.model_dump()},
		)

	except Exception as e:
		logger.error(f"Error creating feasibility form question: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error creating feasibility form question: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler
	# Test the handler
	request = AddFeasibilityFormQuestionForm(
		org_id=1,
		user_id=41,
		question_id="funding_source2",
		question_text="Funding Source",
		question_type="dropdown",
		helper_text="Select the primary source of funding for the study at this site.",
		options={"items": ["Government", "Private", "University", "Non-Profit"]},
		validation_rules={"required": True},
		default_value="Government",
		category="Study",
		tags=["funding"],
		is_active=True,
	)

	print("Testing add feasibility form question (dropdown):")
	result = test_handler(handler, request, stage="dev")
	print(result)
 