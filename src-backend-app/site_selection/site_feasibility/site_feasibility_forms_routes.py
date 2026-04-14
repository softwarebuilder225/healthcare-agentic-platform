from typing     import Optional, List
from fastapi    import APIRouter, Query

from common.db.multi_db_dependencies    import WebsiteDB, PortalDB
from common.auth.dependencies           import CurrentUserContext, KitsaAdminContext

from site_selection.site_feasibility.form.create_form.handler_feasibility_form_questions_add import handler as add_feasibility_form_question_handler, AddFeasibilityFormQuestionForm
from site_selection.site_feasibility.form.create_form.handler_feasibility_form_questions_get import handler as get_feasibility_form_questions_handler, GetFeasibilityFormQuestionsForm
from site_selection.site_feasibility.form.create_form.handler_feasibility_form_questions_update import handler as update_feasibility_form_question_handler, UpdateFeasibilityFormQuestionForm

from site_selection.site_feasibility.form.create_form.handler_feasibility_form_org_add import (
    handler as add_feasibility_form_org_handler,
    AddFeasibilityFormOrgForm,
    AddFeasibilityFormOrgRequest,
)
from site_selection.site_feasibility.form.create_form.handler_feasibility_form_org_update import (
    handler as update_feasibility_form_org_handler,
    UpdateFeasibilityFormOrgForm,
    UpdateFeasibilityFormOrgRequest,
)
from site_selection.site_feasibility.form.create_form.handler_feasibility_form_org_edit import (
    handler as edit_feasibility_form_org_handler,
    EditFeasibilityFormOrgForm,
    EditFeasibilityFormOrgRequest,
)
from site_selection.site_feasibility.form.create_form.handler_feasibility_form_org_delete import handler as delete_feasibility_form_org_handler, DeleteFeasibilityFormOrgForm
from site_selection.site_feasibility.form.create_form.handler_feasibility_form_org_list import handler as list_feasibility_form_org_handler, ListFeasibilityFormOrgForm
from site_selection.site_feasibility.form.create_form.handler_feasibility_form_org_get import (
    handler as get_feasibility_form_org_handler,
    GetFeasibilityFormOrgForm,
)
from site_selection.site_feasibility.form.create_form.handler_feasibility_form_org_publish import (
    handler as publish_feasibility_form_org_handler,
    PublishFeasibilityFormOrgForm,
)

from site_selection.site_feasibility.form.send_form.handler_feasibility_form_sent_list import (
    handler as list_feasibility_form_sent_handler,
    ListFeasibilityFormSentForm,
)
from site_selection.site_feasibility.form.send_form.handler_feasibility_form_sent_update import (
    handler as update_feasibility_form_sent_handler,
    UpdateFeasibilityFormSentForm,
    UpdateFeasibilityFormSentRequest,
)
from site_selection.site_feasibility.form.send_form.handler_feasibility_form_sent_edit import (
    handler as edit_feasibility_form_sent_handler,
    EditFeasibilityFormSentForm,
    EditFeasibilityFormSentRequest,
)
from site_selection.site_feasibility.form.send_form.handler_feasibility_form_sent_delete import (
    handler as delete_feasibility_form_sent_handler,
    DeleteFeasibilityFormSentForm,
)
from site_selection.site_feasibility.form.send_form.handler_feasibility_form_sent_add import (
    handler as add_feasibility_form_sent_handler,
    AddFeasibilityFormSentForm,
)

from site_selection.site_feasibility.form.response_form.handler_feasibility_form_response_add import (
    handler as add_feasibility_form_response_handler,
    AddFeasibilityFormResponseForm,
    AddFeasibilityFormResponseRequest,
)
from site_selection.site_feasibility.form.response_form.handler_feasibility_form_response_update import (
    handler as update_feasibility_form_response_handler,
    UpdateFeasibilityFormResponseForm,
    UpdateFeasibilityFormResponseRequest,
)
from site_selection.site_feasibility.form.response_form.handler_feasibility_form_response_edit import (
    handler as edit_feasibility_form_response_handler,
    EditFeasibilityFormResponseForm,
    EditFeasibilityFormResponseRequest,
)
from site_selection.site_feasibility.form.response_form.handler_feasibility_form_response_delete import (
    handler as delete_feasibility_form_response_handler,
    DeleteFeasibilityFormResponseForm,
)
from site_selection.site_feasibility.form.response_form.handler_feasibility_form_response_get import (
    handler as get_feasibility_form_response_handler,
    GetFeasibilityFormResponseForm,
)

site_feasibility_forms_router = APIRouter()


# ------------------------------------------------
# Feasibility Form Question Bank APIs
# ------------------------------------------------

@site_feasibility_forms_router.get("/feasibility/form/questions/list")
async def list_feasibility_form_questions(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    search: Optional[str] = Query(None, description="Search in id/question_text/helper_text"),
    category: Optional[str] = Query(None, description="Filter by category"),
    question_type: Optional[List[str]] = Query(None, description="Filter by question types"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    is_active: Optional[bool] = Query(True, description="Filter by active status"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(1000, description="Max number of results"),
    sort_by: Optional[str] = Query(None, description="Sort field"),
    sort_dir: str = Query("asc", description="Sort direction (asc/desc)"),
):
    """List questions from the global feasibility form question bank."""
    form = GetFeasibilityFormQuestionsForm(
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
        search=search,
        category=category,
        question_type=question_type,
        tags=tags,
        is_active=is_active,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
        },
    )
    return await get_feasibility_form_questions_handler(form, db_t)


@site_feasibility_forms_router.post("/feasibility/form/questions/add")
async def add_feasibility_form_question(
    question_data: AddFeasibilityFormQuestionForm,
    user_context: KitsaAdminContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Add a new question to the global feasibility form question bank."""
    question_data.user_id = user_context["user_id"]
    question_data.org_id = user_context.get("active_org_id")
    return await add_feasibility_form_question_handler(question_data, db_t)


@site_feasibility_forms_router.patch("/feasibility/form/questions/update/{question_id}")
async def update_feasibility_form_question(
    question_id: str,
    question_data: UpdateFeasibilityFormQuestionForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Partially update a question in the global feasibility form question bank."""
    question_data.question_id = question_id
    question_data.user_id = user_context["user_id"]
    question_data.org_id = user_context.get("active_org_id")
    return await update_feasibility_form_question_handler(question_data, db_t)


# ------------------------------------------------
# Feasibility Form (Org) APIs
# ------------------------------------------------

@site_feasibility_forms_router.get("/feasibility/form/org/{trial_id}/{module_id}/list")
async def list_feasibility_form_org(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int,
    module_id: int,
    status: Optional[List[str]] = Query(None, description="Filter by status", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    search: Optional[str] = Query(None, description="Search in title/description/notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)"),
):
    """List feasibility forms for the active organization."""
    form = ListFeasibilityFormOrgForm(
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
        trial_id=trial_id,
        module_id=module_id,
        status=status,
        tags=tags,
        search=search,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
        },
    )
    return await list_feasibility_form_org_handler(form, db_t)


@site_feasibility_forms_router.get("/feasibility/form/org/{trial_id}/{module_id}/{form_uq_id}/get")
async def get_feasibility_form_org(
    trial_id: int,
    module_id: int,
    form_uq_id: str,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Get a single feasibility form for the active organization."""
    form = GetFeasibilityFormOrgForm(
        trial_id=trial_id,
        module_id=module_id,
        form_uq_id=form_uq_id,
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"]
    )
    return await get_feasibility_form_org_handler(form, db_t)


@site_feasibility_forms_router.post("/feasibility/form/org/add")
async def add_feasibility_form_org(
    form_data: AddFeasibilityFormOrgRequest,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Create a feasibility form for the active organization."""
    validated_form = AddFeasibilityFormOrgForm(
        **form_data.model_dump(),
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await add_feasibility_form_org_handler(validated_form, db_t)


@site_feasibility_forms_router.patch("/feasibility/form/org/{trial_id}/{module_id}/{form_uq_id}/update")
async def update_feasibility_form_org(
    trial_id: int,
    module_id: int,
    form_uq_id: str,
    form_data: UpdateFeasibilityFormOrgRequest,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Partially update a feasibility form for the active organization."""
    validated_form = UpdateFeasibilityFormOrgForm(
        **form_data.model_dump(exclude_unset=True),
        trial_id=trial_id,
        module_id=module_id,
        form_uq_id=form_uq_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await update_feasibility_form_org_handler(validated_form, db_t)


@site_feasibility_forms_router.put("/feasibility/form/org/{trial_id}/{module_id}/{form_uq_id}/edit")
async def edit_feasibility_form_org(
    trial_id: int,
    module_id: int,
    form_uq_id: str,
    form_data: EditFeasibilityFormOrgRequest,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Edit a feasibility form for the active organization."""
    validated_form = EditFeasibilityFormOrgForm(
        **form_data.model_dump(exclude_unset=True),
        trial_id=trial_id,
        module_id=module_id,
        form_uq_id=form_uq_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await edit_feasibility_form_org_handler(validated_form, db_t)


@site_feasibility_forms_router.delete("/feasibility/form/org/{trial_id}/{module_id}/{form_uq_id}/delete")
async def delete_feasibility_form_org(
    trial_id: int,
    module_id: int,
    form_uq_id: str,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Delete a feasibility form for the active organization."""
    form = DeleteFeasibilityFormOrgForm(
        trial_id=trial_id,
        module_id=module_id,
        form_uq_id=form_uq_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await delete_feasibility_form_org_handler(form, db_t)


@site_feasibility_forms_router.post("/feasibility/form/org/{trial_id}/{module_id}/{form_uq_id}/publish")
async def publish_feasibility_form_org(
    trial_id: int,
    module_id: int,
    form_uq_id: str,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Publish a feasibility form for the active organization (sets status to active)."""
    form = PublishFeasibilityFormOrgForm(
        trial_id=trial_id,
        module_id=module_id,
        form_uq_id=form_uq_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await publish_feasibility_form_org_handler(form, db_t)


@site_feasibility_forms_router.post("/feasibility/form/org/{trial_id}/{module_id}/{form_uq_id}/send")
async def add_feasibility_form_sent(
    trial_id: int,
    module_id: int,
    form_uq_id: str,
    form_data: AddFeasibilityFormSentForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Send a feasibility form from the active org to another org."""
    form_data.trial_id = trial_id
    form_data.module_id = module_id
    form_data.form_uq_id = form_uq_id
    form_data.user_id = user_context["user_id"]
    form_data.org_id = user_context["active_org_id"]

    return await add_feasibility_form_sent_handler(form_data, db_t, db_m)


# ------------------------------------------------
# Feasibility Form (Sent) APIs
# ------------------------------------------------

@site_feasibility_forms_router.get("/feasibility/form/sent/list")
async def list_feasibility_form_sent(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    form_uq_id: Optional[str] = Query(None, description="Filter by form unique id"),
    site_selection_id: Optional[int] = Query(None, description="Filter by site selection id"),
    status: Optional[List[str]] = Query(None, description="Filter by response status", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    search: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)"),
):
    """List feasibility forms sent/received for the active organization."""
    form = ListFeasibilityFormSentForm(
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
        form_uq_id=form_uq_id,
        site_selection_id=site_selection_id,
        status=status,
        tags=tags,
        search=search,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
        },
    )
    return await list_feasibility_form_sent_handler(form, db_t)


@site_feasibility_forms_router.patch("/feasibility/form/sent/update/{sent_id}")
async def update_feasibility_form_sent(
    sent_id: int,
    form_data: UpdateFeasibilityFormSentRequest,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Partially update a feasibility sent record for the active organization."""
    validated_form = UpdateFeasibilityFormSentForm(
        **form_data.model_dump(exclude_unset=True),
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await update_feasibility_form_sent_handler(validated_form, db_t)


@site_feasibility_forms_router.put("/feasibility/form/sent/edit/{sent_id}")
async def edit_feasibility_form_sent(
    sent_id: int,
    form_data: EditFeasibilityFormSentRequest,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Edit a feasibility sent record for the active organization."""
    validated_form = EditFeasibilityFormSentForm(
        **form_data.model_dump(exclude_unset=True),
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await edit_feasibility_form_sent_handler(validated_form, db_t)


@site_feasibility_forms_router.delete("/feasibility/form/sent/delete/{sent_id}")
async def delete_feasibility_form_sent(
    sent_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Delete a feasibility sent record (sender org only)."""
    form = DeleteFeasibilityFormSentForm(
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await delete_feasibility_form_sent_handler(form, db_t, db_m)


# ------------------------------------------------
# Feasibility Form Responses APIs
# ------------------------------------------------

@site_feasibility_forms_router.get("/feasibility/form/response/{trial_id}/{module_id}/{sent_id}/get")
async def get_feasibility_form_response(
    sent_id: int,
    trial_id: int,
    module_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    include_questions: bool = Query(False, description="Include question metadata"),
):
    """Get all responses for a sent feasibility form."""
    form = GetFeasibilityFormResponseForm(
        sent_id=sent_id,
        trial_id=trial_id,
        module_id=module_id,
        include_questions=include_questions,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await get_feasibility_form_response_handler(form, db_t)


@site_feasibility_forms_router.post("/feasibility/form/response/{trial_id}/{module_id}/{sent_id}/add")
async def add_feasibility_form_response(
    trial_id: int,
    module_id: int,
    sent_id: int,
    payload: AddFeasibilityFormResponseRequest,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Bulk save (upsert) responses for a sent feasibility form (typically on Submit)."""
    validated_form = AddFeasibilityFormResponseForm(
        **payload.model_dump(),
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
        trial_id=trial_id,
        module_id=module_id,
        sent_id=sent_id,
    )
    return await add_feasibility_form_response_handler(validated_form, db_t, db_m)


@site_feasibility_forms_router.patch("/feasibility/form/response/{trial_id}/{module_id}/{sent_id}/update")
async def update_feasibility_form_response(
    trial_id: int,
    module_id: int,
    sent_id: int,
    payload: UpdateFeasibilityFormResponseRequest,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Bulk PATCH upsert for a subset of responses."""
    validated_form = UpdateFeasibilityFormResponseForm(
        **payload.model_dump(exclude_unset=True),
        trial_id=trial_id,
        module_id=module_id,
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await update_feasibility_form_response_handler(validated_form, db_t, db_m)


@site_feasibility_forms_router.put("/feasibility/form/response/{trial_id}/{module_id}/{sent_id}/edit")
async def edit_feasibility_form_response(
    trial_id: int,
    module_id: int,
    sent_id: int,
    payload: EditFeasibilityFormResponseRequest,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Replace all responses for a sent feasibility form."""
    validated_form = EditFeasibilityFormResponseForm(
        **payload.model_dump(exclude_unset=True),
        trial_id=trial_id,
        module_id=module_id,
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await edit_feasibility_form_response_handler(validated_form, db_t, db_m)


@site_feasibility_forms_router.delete("/feasibility/form/response/delete/{sent_id}")
async def delete_feasibility_form_response(
    sent_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """Delete all responses for a sent feasibility form (response org only)."""
    form = DeleteFeasibilityFormResponseForm(
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await delete_feasibility_form_response_handler(form, db_t, db_m)
