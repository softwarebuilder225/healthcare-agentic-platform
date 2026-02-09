import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.utils.util_user_permissions import check_kitsa_admin_status
from common.utils.pydantic_validators import strip_required_string, normalize_string_lower, clean_string_list, deduplicate_string_list
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormQuestion


logger = logging.getLogger(__name__)


class AddFeasibilityFormQuestionForm(BaseModel):
	"""Request model for adding a question to the global feasibility question bank."""
	question_id: str = Field(
		...,
		description="Question id (primary key). Must be stable and unique.",
		min_length=1,
		max_length=100,
		pattern=r"^[a-z0-9_]+$",
	)
	question_text: str = Field(..., description="Question prompt text", min_length=1)
	question_type: str = Field(
		...,
		description="Field type (text, textarea, dropdown, radio, checkbox, date, number, etc.)",
		min_length=1,
		max_length=50,
	)
	helper_text: Optional[str] = Field(None, description="Optional helper text")

	options: Optional[Dict[str, Any]] = Field(None, description="Options for dropdown/radio/checkbox")
	validation_rules: Optional[Dict[str, Any]] = Field(None, description="Validation config (required, min/max, regex, etc.)")
	default_value: Optional[Any] = Field(None, description="Default value")

	category: Optional[str] = Field(None, description="Category grouping")
	tags: Optional[List[str]] = Field(None, description="Tags for filtering")
	is_active: Optional[bool] = Field(True, description="Whether question is active")

	user_id: Optional[int] = None
	org_id: Optional[int] = None

	# Reusable validators - apply same validator to multiple fields
	_normalize_question_id = field_validator("question_id")(normalize_string_lower)
	_normalize_required_strings = field_validator("question_text", "question_type")(strip_required_string)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)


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


async def handler(
	form: AddFeasibilityFormQuestionForm,
	db: DBSession,
):
	"""Create a new feasibility form question in the global bank."""
	try:
		if not await check_kitsa_admin_status(form.user_id, db):
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Permission denied: User is not a Kitsa admin",
				data=None
			)

		question_id = form.question_id

		new_question = FeasibilityFormQuestion(
			id=question_id,
			question_text=form.question_text,
			question_type=form.question_type,
			helper_text=form.helper_text,
			options=form.options or {},
			validation_rules=form.validation_rules or {},
			default_value=form.default_value if form.default_value is not None else {},
			category=form.category,
			tags=form.tags or [],  # Already cleaned and deduplicated by validator
			is_active=True if form.is_active is None else bool(form.is_active),
			usage_count=0,
			created_by=form.user_id,
			updated_by=form.user_id,
		)

		db.add(new_question)
		await db.flush()
		await db.commit()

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
		question_id="pi_experience2",
		question_text="Has the PI conducted clinical trials before?",
		question_type="radio",
		helper_text="Select the option that best describes the PI's prior trial experience.",
		options={"items": ["Yes", "No", "Not sure"]},
		validation_rules={"required": True},
		default_value="Not sure",
		category="Experience",
		tags=["pi", "experience"],
		is_active=True,
	)

	print("Testing add feasibility form question (dropdown):")
	result = test_handler(handler, request, stage="dev")
	print(result)
 