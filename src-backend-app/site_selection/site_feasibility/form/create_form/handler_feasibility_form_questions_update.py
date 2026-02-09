import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.utils.util_user_permissions import check_kitsa_admin_status
from common.utils.pydantic_validators import strip_required_string, strip_optional_string, clean_string_list, deduplicate_string_list
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormQuestion


logger = logging.getLogger(__name__)


class UpdateFeasibilityFormQuestionForm(BaseModel):
	"""Request model for partially updating a question in the global feasibility question bank."""
	question_id: str = Field(..., description="Question ID to update")
	question_text: Optional[str] = Field(None, description="Question prompt text")
	question_type: Optional[str] = Field(None, description="Field type (text, textarea, dropdown, radio, checkbox, date, number, etc.)")
	helper_text: Optional[str] = Field(None, description="Optional helper text")

	options: Optional[Dict[str, Any]] = Field(None, description="Options for dropdown/radio/checkbox")
	validation_rules: Optional[Dict[str, Any]] = Field(None, description="Validation config (required, min/max, regex, etc.)")
	default_value: Optional[Any] = Field(None, description="Default value")

	category: Optional[str] = Field(None, description="Category grouping")
	tags: Optional[List[str]] = Field(None, description="Tags for filtering")
	is_active: Optional[bool] = Field(None, description="Whether question is active")

	user_id: Optional[int] = None
	org_id: Optional[int] = None

	# Reusable validators - apply same validator to multiple fields
	_normalize_optional_strings = field_validator("question_id", "category")(strip_optional_string)
	_normalize_required_if_present = field_validator("question_text", "question_type")(lambda v: strip_required_string(v) if v is not None else None)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)

	@model_validator(mode="after")
	def _validate_is_active_not_null_if_present(self):
		fields_set = getattr(self, "model_fields_set", set())
		if "is_active" in fields_set and self.is_active is None:
			raise ValueError("is_active cannot be null")
		return self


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


async def handler(form: UpdateFeasibilityFormQuestionForm, db: DBSession):
	"""Partially update a feasibility form question in the global question bank."""
	try:
		if not await check_kitsa_admin_status(form.user_id, db):
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Permission denied: User is not a Kitsa admin",
				data=None
			)

		question_id = form.question_id.strip()
		query = select(FeasibilityFormQuestion).where(FeasibilityFormQuestion.id == question_id)
		result = await db.execute(query)
		question = result.scalar_one_or_none()
		
		if not question:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message=f"Question with id '{question_id}' not found",
				data=None,
			)
		
		# Track what fields are being updated
		updated_fields: List[str] = []
		fields_set = getattr(form, "model_fields_set", set())

		# Strings
		if "question_text" in fields_set:
			question.question_text = form.question_text
			updated_fields.append("question_text")

		if "question_type" in fields_set:
			question.question_type = form.question_type
			updated_fields.append("question_type")

		if "helper_text" in fields_set:
			question.helper_text = form.helper_text
			updated_fields.append("helper_text")

		# JSON-ish fields
		if "options" in fields_set:
			question.options = form.options or {}
			updated_fields.append("options")

		if "validation_rules" in fields_set:
			question.validation_rules = form.validation_rules or {}
			updated_fields.append("validation_rules")

		if "default_value" in fields_set:
			question.default_value = {} if form.default_value is None else form.default_value
			updated_fields.append("default_value")

		# Categorization
		if "category" in fields_set:
			question.category = form.category
			updated_fields.append("category")

		if "tags" in fields_set:
			question.tags = form.tags or []
			updated_fields.append("tags")

		if "is_active" in fields_set:
			question.is_active = bool(form.is_active)
			updated_fields.append("is_active")

		# Metadata
		if hasattr(question, "updated_by"):
			question.updated_by = form.user_id
			# Don't include in updated_fields to keep payload stable

		if not updated_fields:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="No updates provided. Please specify at least one field to update.",
				data=None,
			)

		# Commit changes
		await db.commit()
		
		# Refresh to get updated_at timestamp
		try:
			await db.refresh(question)
		except Exception:
			pass

		response = FeasibilityFormQuestionResponse(
			id=question.id,
			question_text=question.question_text,
			question_type=question.question_type,
			helper_text=question.helper_text,
			options=question.options or {},
			validation_rules=question.validation_rules or {},
			default_value=question.default_value if question.default_value is not None else {},
			category=question.category,
			tags=question.tags or [],
			is_active=bool(question.is_active),
			usage_count=question.usage_count or 0,
			created_at=question.created_at.isoformat(),
			updated_at=question.updated_at.isoformat(),
		)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message=f"Feasibility form question updated successfully. Updated fields: {', '.join(updated_fields)}",
			data={"question": response.model_dump(), "updated_fields": updated_fields},
		)

	except Exception as e:
		logger.error(f"Error updating feasibility form question: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error updating feasibility form question: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	print("Testing update feasibility form question:")
	request = UpdateFeasibilityFormQuestionForm(
		question_id="funding_source2",
		org_id=1,
		user_id=41,
		helper_text="Please enter the funcding source for the study at this site.",
		tags=["funding", "updated"],
	)

	result = test_handler(handler, request, stage="dev")
	print(result)
