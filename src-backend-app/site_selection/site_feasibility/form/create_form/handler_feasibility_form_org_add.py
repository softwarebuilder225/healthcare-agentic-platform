import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from common.db.dependencies import DBSession
from common.models.api_models import ResponseStatus, StandardResponse
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.enum import FeasibilityFormStatus
from common.sqlalchemy_models.my_trials.site_selection.feasibility import FeasibilityFormTrial
from common.utils.pydantic_validators import strip_required_string, strip_optional_string, clean_string_list, deduplicate_string_list


logger = logging.getLogger(__name__)


class AddFeasibilityFormOrgForm(BaseModel):
	"""Request model for creating an organization feasibility form."""

	site_selection_id: int = Field(..., description="Site selection id this form belongs to")
	title: str = Field(..., description="Form title", min_length=1, max_length=255)
	description: Optional[str] = Field(None, description="Form description")
	status: Optional[str] = Field(None, description="Form status (draft, active, completed, archived)")
	form_structure: Optional[Dict[str, Any]] = Field(None, description="Form structure JSON")
	tags: Optional[List[str]] = Field(None, description="Tags")
	notes: Optional[str] = Field(None, description="Notes")
	additional_info: Optional[Dict[str, Any]] = Field(None, description="Additional info JSON")

	user_id: int = Field(..., description="User id creating the form")
	org_id: int = Field(..., description="Organization id owning the form")
	trial_id: Optional[int] = Field(None, description="Trial ID (for permission check)")
	module_id: Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
	is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

	_normalize_strings = field_validator("title")(strip_required_string)
	_normalize_optional_strings = field_validator("description", "notes")(strip_optional_string)
	_normalize_status = field_validator("status")(lambda v: strip_optional_string(v).lower() if v is not None else None)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)


class AddFeasibilityFormOrgRequest(BaseModel):
	"""API request model (frontend payload). org_id/user_id are set from user_context."""

	site_selection_id: int = Field(..., description="Site selection id this form belongs to")
	title: str = Field(..., description="Form title", min_length=1, max_length=255)
	description: Optional[str] = Field(None, description="Form description")
	status: Optional[str] = Field(None, description="Form status (draft, active, completed, archived)")
	form_structure: Optional[Dict[str, Any]] = Field(None, description="Form structure JSON")
	tags: Optional[List[str]] = Field(None, description="Tags")
	notes: Optional[str] = Field(None, description="Notes")
	additional_info: Optional[Dict[str, Any]] = Field(None, description="Additional info JSON")

	_normalize_strings = field_validator("title")(strip_required_string)
	_normalize_optional_strings = field_validator("description", "notes")(strip_optional_string)
	_normalize_status = field_validator("status")(lambda v: strip_optional_string(v).lower() if v is not None else None)
	_normalize_tags = field_validator("tags")(lambda v: deduplicate_string_list(clean_string_list(v), case_insensitive=True) if v else None)


class FeasibilityFormOrgResponse(BaseModel):
	form_uq_id: str
	org_id: int
	site_selection_id: int
	title: str
	description: Optional[str] = None
	status: str
	form_structure: Dict[str, Any] = {}
	tags: List[str] = []
	notes: Optional[str] = None
	additional_info: Dict[str, Any] = {}
	created_at: str
	updated_at: str


async def handler(form: AddFeasibilityFormOrgForm, db: DBSession):
	"""Create a feasibility form definition for an organization."""
	try:
		# ── Permission check ─────────────────────────────────────────────
		if not form.is_kitsa_admin and form.trial_id and form.module_id:
			checker = PermissionChecker(db)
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

		# Always create in draft. Publishing is handled via a separate API.
		new_form = FeasibilityFormTrial(
			form_uq_id=FeasibilityFormTrial.generate_form_id(),
			org_id=form.org_id,
			site_selection_id=form.site_selection_id,
			title=form.title,
			description=form.description,
			status=FeasibilityFormStatus.DRAFT.value,
			form_structure=form.form_structure or {},
			tags=form.tags or [],
			notes=form.notes,
			additional_info=form.additional_info or {},
			created_by=form.user_id,
			updated_by=form.user_id,
		)

		db.add(new_form)
		await db.commit()
		await db.refresh(new_form)

		response = FeasibilityFormOrgResponse(
			form_uq_id=new_form.form_uq_id,
			org_id=new_form.org_id,
			site_selection_id=new_form.site_selection_id,
			title=new_form.title,
			description=new_form.description,
			status=new_form.status.value if hasattr(new_form.status, "value") else str(new_form.status),
			form_structure=new_form.form_structure,
			tags=new_form.tags,
			notes=new_form.notes,
			additional_info=new_form.additional_info,
			created_at=new_form.created_at.isoformat(),
			updated_at=new_form.updated_at.isoformat(),
		)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Feasibility form created successfully",
			data={"form": response.model_dump()},
		)

	except Exception as e:
		logger.error(f"Error creating feasibility form: {str(e)}", exc_info=True)
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error creating feasibility form: {str(e)}",
			data=None,
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	# request = AddFeasibilityFormOrgForm(
	# 	org_id=1,
	# 	user_id=41,
	# 	site_selection_id=4,
	# 	title="Site Feasibility Form",
	# 	description="Feasibility form for site selection",
	# 	status="draft",
	# 	form_structure={
    #         "workflow": [
    #             {
    #                 "step_id": "step_1",
    #                 "title": "Basic Information",
    #                 "questions": [
    #                     {"id": "pi_experience", "title": "PI Experience", "type": "radio", "required": True, "col_span": 6},
    #                     {"id": "patient_population", "title": "Patient population", "type": "textarea", "col_span": 12},
    #                 ]
    #             },
    #         ]
	# 	},
	# 	tags=["feasibility", "site-selection"],
	# 	notes="Initial draft",
	# 	additional_info={"source": "manual"},
	# )

	# print("Testing add feasibility form org:")
	# result = test_handler(handler, request, stage="dev")
	# print(result)

	request_multi_step = AddFeasibilityFormOrgForm(
		org_id=1,
		user_id=41,
		site_selection_id=4,
		title="Site Feasibility Form (Multi-Step)",
		description="Feasibility form with multiple workflow steps",
		status="draft",
		form_structure={
			"workflow": [
                {
                    "step_id": "step_1",
                    "title": "Study Overview",
                    "questions": [
						{"id": "study_title", "title": "Study title", "type": "text", "required": True, "col_span": 12},
						{"id": "therapeutic_area", "title": "Therapeutic area", "type": "dropdown", "options": ["Oncology", "Cardiology", "Neurology"], "col_span": 6},
                    ],
                },
                {
                    "step_id": "step_2",
                    "title": "Site Capabilities",
                    "questions": [
						{"id": "has_clinical_research_unit", "title": "Has a clinical research unit?", "type": "radio", "options": ["Yes", "No"], "required": True, "col_span": 6},
						{"id": "ehr_system", "title": "EHR system", "type": "text", "col_span": 6},
                    ],
                },
                {
                    "step_id": "step_3",
                    "title": "Recruitment",
                    "questions": [
						{"id": "estimated_patients_per_month", "title": "Estimated patients per month", "type": "number", "col_span": 4},
						{"id": "recruitment_channels", "title": "Recruitment channels", "type": "checkbox", "options": ["Referrals", "EHR queries", "Ads", "Community outreach"], "col_span": 8},
                    ],
                },
            ],
		},
		tags=["feasibility", "workflow", "multi-step"],
		notes="Multi-step workflow draft",
		additional_info={"source": "manual", "template": "workflow_v1"},
	)

	print("Testing add feasibility form org (multi-step workflow):")
	result_multi_step = test_handler(handler, request_multi_step, stage="dev")
	print(result_multi_step)
