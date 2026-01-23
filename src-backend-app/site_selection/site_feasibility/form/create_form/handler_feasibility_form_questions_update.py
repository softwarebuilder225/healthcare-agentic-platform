import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.utils.util_user_permissions import check_kitsa_admin_status
from common.sqlalchemy_models.site_selection.feasibility import FeasibilityFormQuestion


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


def _unique_tags(tags: Optional[List[str]]) -> Optional[List[str]]:
	if tags is None:
		return None
	# Preserve user intent to clear by allowing []
	clean = [t.strip() for t in tags if t and t.strip()]
	return list({t for t in clean})


async def handler(form: UpdateFeasibilityFormQuestionForm, db: DBSession):
	"""Partially update a feasibility form question in the global question bank."""
	try:
		if not check_kitsa_admin_status(form.user_id, db):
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
		fields_set = form.model_fields_set

		# Map of field names to their update logic
		field_updates = {
			"question_text": lambda: (form.question_text or "").strip(),
			"question_type": lambda: (form.question_type or "").strip(),
			"helper_text": lambda: form.helper_text,
			"options": lambda: form.options or {},
			"validation_rules": lambda: form.validation_rules or {},
			"default_value": lambda: {} if form.default_value is None else form.default_value,
			"category": lambda: (form.category.strip() if form.category and form.category.strip() else None),
			"tags": lambda: list(set([t.strip() for t in form.tags if t and t.strip()])) if form.tags else [],
			"is_active": lambda: bool(form.is_active)
		}

		# Apply updates for fields that were explicitly set
		for field_name, update_fn in field_updates.items():
			if field_name in fields_set:
				setattr(question, field_name, update_fn())
				updated_fields.append(field_name)

		# Check if any updates were provided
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
		helper_text="Updated helper text (partial update)",
		tags=["funding", "updated"],
	)

	result = test_handler(handler, request, stage="dev")
	print(result)
