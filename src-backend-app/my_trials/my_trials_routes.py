import os
import json
import asyncio
from typing import Annotated, Optional, List

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, Cookie
from fastapi import UploadFile, File, Form
from common.models.api_models import StandardResponse, ResponseStatus

# Set default TYPE for my_trials routes
# os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession
from common.auth.dependencies import CurrentUserContext, decode_token

# Import handlers
from my_trials._general.dashboard.handler_my_trials_list import handler as list_trials_handler, TrialListForm
from my_trials._general.dashboard.handler_my_trials_detail import handler as get_trial_detail_handler, MyTrialsDetailForm
from my_trials._general.dashboard.handler_my_trials_edit import handler as edit_trial_handler, EditMyTrialsForm
from my_trials._general.dashboard.handler_my_trials_update import handler as update_trial_handler, UpdateMyTrialsForm
from my_trials._general.dashboard.team_members.handler_my_trials_team_get import handler as get_team_members_handler, GetTeamMembersForm
from my_trials._general.dashboard.team_members.handler_my_trials_team_add import handler as add_team_members_handler, AddTeamMembersForm
from my_trials._general.dashboard.team_members.handler_my_trials_team_update import handler as update_team_members_handler, UpdateTeamMembersForm
from my_trials._general.dashboard.team_members.handler_my_trials_team_delete import handler as delete_team_members_handler, DeleteTeamMembersForm

# Import deliverables handlers
from my_trials._general.deliverables.handler_my_trials_deliverables_list import handler as get_deliverables_handler, MyTrialsDeliverablesListForm
from my_trials._general.deliverables.handler_my_trials_deliverables_add_remove import handler as add_remove_deliverables_handler, UpdateMyTrialsDeliverablesForm
from my_trials._general.deliverables.handler_my_trials_deliverables_available import handler as get_available_deliverables_handler, AvailableDeliverablesForm
from my_trials._general.deliverables.handler_my_trials_deliverables_update import handler as update_deliverable_handler, UpdateDeliverableForm
from my_trials._general.deliverables.handler_my_trials_deliverables_reorder import handler as reorder_deliverables_handler, ReorderDeliverablesForm
from my_trials._general.deliverables.handler_my_trials_deliverables_update_workflow import handler as update_deliverable_workflow_handler, UpdateDeliverableWorkflowForm
from my_trials._general.deliverables.context.handler_trial_context_list import handler as get_trial_contexts_handler, TrialContextListForm
from my_trials._general.deliverables.context.handler_trial_context_update import handler as update_trial_contexts_handler, UpdateTrialContextsForm

# Import section handlers
from my_trials.sections.initialize.handler_sections_initialiaze                  import handler as initialize_section_handler, InitializeSectionForm
from my_trials.sections.operations.handler_my_trials_section_get                  import handler as get_sections_handler, SectionListForm
from my_trials.sections.operations.handler_my_trials_section_delete               import handler as delete_section_handler, DeleteSectionForm
from my_trials.sections.operations.handler_my_trials_section_update               import handler as update_section_handler, UpdateSectionForm
from my_trials.sections.operations.handler_my_trials_section_detail               import handler as get_section_detail_handler, SectionDetailForm
from my_trials.sections.operations.handler_my_trials_section_edit                 import handler as edit_section_handler, EditSectionForm
from my_trials.sections.workflow_stage_members.handler_sections_members_update   import handler as update_section_members_handler, UpdateWorkflowStageMembersForm
from my_trials.sections.workflow_stage_instances.handler_workflow_stage_instance_update  import handler as update_workflow_stage_instance_handler, UpdateWorkflowStageInstanceForm

# Import chat handlers
from my_trials.chat.handler_chat import (
    handler_enter_chat, handler_get_conversations, handler_get_conversation_history,
    handler_send_message, handler_send_message_stream, handler_load_more_messages, 
    handler_send_message_websocket, handler_send_message_websocket_tool,
    handler_delete_conversation, handler_check_conversation_status
)

# Import approval handlers
from my_trials.approval.comments.handler_comment_add                             import handler as add_comment_handler, AddSectionCommentForm
from my_trials.approval.comments.handler_comment_reply_add                       import handler as add_reply_comment_handler, AddReplyCommentForm
from my_trials.approval.comments.handler_comment_delete                          import handler as delete_comment_handler, DeleteSectionCommentForm
from my_trials.approval.comments.handler_comment_details                         import handler as get_comment_detail_handler, GetContentCommentsForm
from my_trials.approval.comments.handler_comment_edit                            import handler as edit_comment_handler, EditSectionCommentForm

from my_trials.approval.comments.handler_feedback_details                        import handler as get_feedback_detail_handler, GetSectionFeedbacksForm
from my_trials.approval.comments.handler_feedback_update                         import handler as update_feedback_handler, UpdateSectionFeedbackForm
from my_trials.approval.comments.handler_feedback_delete                         import handler as delete_feedback_handler, DeleteSectionFeedbackForm

from my_trials.approval.contents.handler_content_details                         import handler as get_content_handler, GetContentForm
from my_trials.approval.contents.handler_content_update                          import handler as update_content_handler, UpdateSectionContentForm
from my_trials.approval.contents.handler_lock_status_update                      import handler as update_content_lock_status_handler, LockUnlockContentForm
from my_trials.approval.contents.handler_content_edit                            import handler as content_edit_handler, StartEditContentForm
from my_trials.approval.contents.handler_content_edit_finish                     import handler as content_finish_edit_handler, FinishEditContentForm

from my_trials.approval.workflow.handler_workflow_event_logs                     import handler as get_section_event_logs_handler, GetSectionEventLogs
from my_trials.approval.workflow.handler_workflow_status_updates                 import handler as update_workflow_status_handler, WorkflowStatusUpdateForm
from my_trials.approval.workflow.handler_workflow_details                        import handler as get_workflow_detail_handler, GetWorkflowDetailsForm

# Import utilities
from common.utils.utils_websocket                                               import websocket_manager, Message

# Import models
from common.models.protocol.chat_models import (
    EnterChatForm, GetConversationsForm, GetConversationHistoryForm,
    SendMessageForm, LoadMoreMessagesForm, DeleteConversationForm
)

# Import Data Hub handlers
from my_trials._general.data_hub.handler_my_trials_data_hub_add import handler as add_data_hub_handler, AddDataHubItemForm
from my_trials._general.data_hub.handler_my_trials_data_hub_list import handler as list_data_hub_handler, ListDataHubItemsForm
from my_trials._general.data_hub.handler_my_trials_data_hub_edit import handler as edit_data_hub_handler, EditDataHubItemForm
from my_trials._general.data_hub.handler_my_trials_data_hub_update import handler as update_data_hub_handler, UpdateDataHubItemForm
from my_trials._general.data_hub.handler_my_trials_data_hub_delete import handler as delete_data_hub_handler, DeleteDataHubItemForm


my_trials_router = APIRouter()

# ------------------------------------------------
# My Trials APIs
# ------------------------------------------------

@my_trials_router.get("/list")
async def get_trials(
    user_context: CurrentUserContext,
    db: DBSession,
    trial_id: Optional[str] = Query(None, description="Filter by trial ID"),
    status: Optional[List[str]] = Query(None, description="Filter by trial statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("updated_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)"),
):
    """Get trials for an organization with optional filtering"""
    form = TrialListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        status=status,
        tags=tags,
        notes=notes,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir
        }
    )
    return await list_trials_handler(form, db)


@my_trials_router.get("/detail/{my_trials_id}")
async def get_trial_detail(
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get detailed information for a specific trial
    
    - **my_trials_id**: Trial ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = MyTrialsDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        my_trials_id=my_trials_id
    )
    
    return await get_trial_detail_handler(form, db)


@my_trials_router.put("/edit/{my_trials_id}")
async def edit_trial(
    edit_data: EditMyTrialsForm,
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Edit comprehensive trial details
    
    - **my_trials_id**: Trial ID to edit
    - **edit_data**: Trial data to update (trial_id, my_trials_version_name, status, tags, notes, trial_title, conditions)
    """
    
    # Ensure the my_trials_id from the path is used
    edit_data.my_trials_id = my_trials_id
    edit_data.user_id = user_context['user_id']
    edit_data.org_id = user_context['active_org_id']
    
    return await edit_trial_handler(edit_data, db)


@my_trials_router.put("/update/{my_trials_id}")
async def update_trial(
    update_data: UpdateMyTrialsForm,
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update simple trial fields (tags, status, notes)
    
    - **my_trials_id**: Trial ID to update
    - **update_data**: Trial data to update (tags, status, notes only)
    """
    
    # Ensure the my_trials_id from the path is used
    update_data.my_trials_id = my_trials_id
    update_data.user_id = user_context['user_id']
    update_data.org_id = user_context['active_org_id']
    
    return await update_trial_handler(update_data, db)


# ------------------------------------------------
# Team Member APIs
# ------------------------------------------------

@my_trials_router.get("/team/{my_trials_id}")
async def get_team_members(
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Get team members for a trial"""
    form = GetTeamMembersForm(my_trials_id=my_trials_id)
    return await get_team_members_handler(form, db)


# ------------------------------------------------
# Data Hub APIs
# ------------------------------------------------

@my_trials_router.get("/data_hub/list")
async def list_data_hub_items(
    user_context: CurrentUserContext,
    db: DBSession,
    category: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    file_type: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    tags: Optional[List[str]] = Query(None, alias="tags[]"),
    associated_deliverable_id: Optional[int] = Query(None),
    page: int = Query(1),
    page_size: int = Query(25),
):
    form = ListDataHubItemsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        category=category,
        source=source,
        file_type=file_type,
        search=search,
        tags=tags,
        associated_deliverable_id=associated_deliverable_id,
        page=page,
        page_size=page_size,
    )
    return await list_data_hub_handler(form, db)


@my_trials_router.put("/data_hub/update/{id}")
async def update_data_hub_item(
    id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    # Basic metadata fields via Form
    content: Optional[str] = Form(None),
    summary: Optional[str] = Form(None),
    title: Optional[str] = Form(None),
    file_name: Optional[str] = Form(None),
    file_type: Optional[str] = Form(None),
    file_size_bytes: Optional[int] = Form(None),
    category: Optional[str] = Form(None),
    source: Optional[str] = Form(None),
    additional_metadata: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    associated_deliverable_ids: Optional[str] = Form(None),
    # Optional new file to replace existing
    upload_file: Optional[UploadFile] = File(None),
    mime_type: Optional[str] = Form(None),
):
    """Update a Data Hub item. Supports multipart form-data and optional file replacement.
    Arrays/objects are sent as JSON strings; parse them here.
    """
    import json

    additional_metadata_obj = None
    tags_list: Optional[List[str]] = None
    assoc_ids_list: Optional[List[int]] = None

    if additional_metadata:
        try:
            additional_metadata_obj = json.loads(additional_metadata)
        except Exception:
            additional_metadata_obj = None

    if tags:
        try:
            parsed_tags = json.loads(tags)
            if isinstance(parsed_tags, list):
                tags_list = [str(t) for t in parsed_tags]
        except Exception:
            if "," in tags:
                tags_list = [t.strip() for t in tags.split(",") if t.strip()]

    if associated_deliverable_ids:
        try:
            parsed_ids = json.loads(associated_deliverable_ids)
            if isinstance(parsed_ids, list):
                assoc_ids_list = [int(i) for i in parsed_ids]
        except Exception:
            assoc_ids_list = None

    # Prepare optional file content
    file_bytes = None
    derived_mime = mime_type
    if upload_file is not None:
        # Read bytes; handler will validate and upload
        file_bytes = await upload_file.read()
        try:
            await upload_file.seek(0)
        except Exception:
            try:
                upload_file.file.seek(0)
            except Exception:
                pass
        if derived_mime is None:
            derived_mime = getattr(upload_file, "content_type", None)
        # Default file_name if not provided
        if not file_name:
            file_name = upload_file.filename
        # Default file_size_bytes if not provided
        if file_size_bytes is None and file_bytes is not None:
            file_size_bytes = len(file_bytes)

    form = UpdateDataHubItemForm(
        id=id,
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        content=content,
        summary=summary,
        title=title,
        file_name=file_name,
        file_type=file_type,
        file_size_bytes=file_size_bytes,
        category=category,
        source=source,
        additional_metadata=additional_metadata_obj,
        notes=notes,
        tags=tags_list,
        associated_deliverable_ids=assoc_ids_list,
        file_bytes=file_bytes,
        mime_type=derived_mime,
    )
    return await update_data_hub_handler(form, db)


@my_trials_router.post("/data_hub/add")
async def add_data_hub_item(
    user_context: CurrentUserContext,
    db: DBSession,
    my_trials_id: str = Form(...),
    source_id_hash: str = Form(...),
    source_content_hash: str = Form(...),
    upload_file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    file_name: Optional[str] = Form(None),
    file_type: Optional[str] = Form(None),
    file_size_bytes: Optional[int] = Form(None),
    mime_type: Optional[str] = Form(None),
    category: Optional[str] = Form(None),
    source: Optional[str] = Form(None),
    content: Optional[str] = Form(None),
    summary: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    additional_metadata: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    associated_deliverable_ids: Optional[str] = Form(None),
):
    """Add a Data Hub item with multipart form-data and file upload.
    Frontend sends arrays/objects as JSON-encoded strings; parse them here.
    """
    import json
    additional_metadata_obj = None
    tags_list: Optional[List[str]] = None
    assoc_ids_list: Optional[List[int]] = None

    if additional_metadata:
        try:
            additional_metadata_obj = json.loads(additional_metadata)
        except Exception:
            additional_metadata_obj = None

    if tags:
        try:
            parsed_tags = json.loads(tags)
            if isinstance(parsed_tags, list):
                tags_list = [str(t) for t in parsed_tags]
        except Exception:
            if "," in tags:
                tags_list = [t.strip() for t in tags.split(",") if t.strip()]

    if associated_deliverable_ids:
        try:
            parsed_ids = json.loads(associated_deliverable_ids)
            if isinstance(parsed_ids, list):
                assoc_ids_list = [int(i) for i in parsed_ids]
        except Exception:
            assoc_ids_list = None

    form = AddDataHubItemForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        my_trials_id=my_trials_id,
        source_id_hash=source_id_hash,
        source_content_hash=source_content_hash,
        upload_file=upload_file,
        title=title,
        file_name=file_name,
        file_type=file_type,
        file_size_bytes=file_size_bytes,
        mime_type=mime_type,
        category=category,
        source=source,
        content=content,
        summary=summary,
        notes=notes,
        additional_metadata=additional_metadata_obj,
        tags=tags_list,
        associated_deliverable_ids=assoc_ids_list,
    )
    return await add_data_hub_handler(form, db)

@my_trials_router.patch("/data_hub/edit/{id}")
async def edit_data_hub_item(
    id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    update_data: dict = {},
):
    # PATCH should only allow tags, notes, and associated_deliverables
    form = EditDataHubItemForm(
        id=id,
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        notes=update_data.get('notes'),
        tags=update_data.get('tags'),
        associated_deliverable_ids=update_data.get('associated_deliverable_ids'),
    )
    return await edit_data_hub_handler(form, db)


@my_trials_router.delete("/data_hub/delete/{id}")
async def delete_data_hub_item(
    id: int,
    user_context: CurrentUserContext,
    db: DBSession,
):
    form = DeleteDataHubItemForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        id=id,
    )
    return await delete_data_hub_handler(form, db)


@my_trials_router.post("/team/{my_trials_id}/add")
async def add_team_members(
    my_trials_id: int,
    team_data: AddTeamMembersForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Add team members to a trial"""
    # Override the my_trials_id from the URL path
    team_data.my_trials_id = my_trials_id
    team_data.user_id = user_context['user_id']
    team_data.org_id = user_context['active_org_id']

    return await add_team_members_handler(team_data, db)


@my_trials_router.put("/team/{my_trials_id}")
async def update_team_members(
    update_data: UpdateTeamMembersForm,
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Sync team members for a trial - adds new members, updates existing ones, and removes those not in the list
    
    - **my_trials_id**: Trial ID to update team members for
    - **update_data**: Complete list of team members (will add new, update existing, remove others)
    """
    
    # Ensure the my_trials_id from the path is used
    update_data.my_trials_id = my_trials_id
    update_data.user_id = user_context['user_id']
    update_data.org_id = user_context['active_org_id']
    
    return await update_team_members_handler(update_data, db)


@my_trials_router.put("/team/{my_trials_id}/delete")
async def delete_team_members(
    my_trials_id: int,
    team_data: DeleteTeamMembersForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Remove team members from a trial"""
    # Override the my_trials_id from the URL path
    team_data.my_trials_id = my_trials_id
    team_data.user_id = user_context['user_id']

    return await delete_team_members_handler(team_data, db)


@my_trials_router.delete("/team/{my_trials_id}/members/{user_id_to_delete}")
async def delete_single_team_member(
    my_trials_id: int,
    user_id_to_delete: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Remove a single team member from a trial"""
    form = DeleteTeamMembersForm(
        my_trials_id=my_trials_id,
        user_ids=[user_id_to_delete],
        user_id=user_context['user_id']
    )
    
    return await delete_team_members_handler(form, db)


# ------------------------------------------------
# Deliverables APIs
# ------------------------------------------------

@my_trials_router.get("/deliverables/{my_trials_id}")
async def get_deliverables(
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get all deliverables for a trial
    
    - **my_trials_id**: Trial ID to get deliverables for
    """
    
    form = MyTrialsDeliverablesListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        my_trials_id=my_trials_id
    )
    
    return await get_deliverables_handler(form, db)


@my_trials_router.get("/deliverables/{my_trials_id}/available")
async def get_available_deliverables(
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get all available deliverables with is_added flag for a trial
    
    - **my_trials_id**: Trial ID to get available deliverables for
    """
    
    form = AvailableDeliverablesForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        my_trials_id=my_trials_id
    )
    
    return await get_available_deliverables_handler(form, db)


@my_trials_router.put("/deliverables/{my_trials_id}")
async def add_remove_deliverables(
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    update_data: dict,
):
    """
    Add/Remove deliverables for a trial (Kitsa Admin only)

    - **my_trials_id**: Trial ID to update deliverables for
    - **update_data**: List of deliverable unique IDs to keep (others will be removed)
    """

    form = UpdateMyTrialsDeliverablesForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        my_trials_id=my_trials_id,
        **update_data,
    )

    return await add_remove_deliverables_handler(form, db)


@my_trials_router.put("/deliverable/{deliverable_id}")
async def update_deliverable(
    deliverable_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    update_data: dict,
):
    """
    Update a deliverable's description, stage, category, status, notes, and tags
    
    - **deliverable_id**: Deliverable ID to update
    - **update_data**: Fields to update
    """
    
    form = UpdateDeliverableForm(
        deliverable_id=deliverable_id,
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        **update_data,
    )
    
    return await update_deliverable_handler(form, db)


@my_trials_router.put("/deliverables/{my_trials_id}/reorder")
async def reorder_deliverables(
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    reorder_data: dict,
):
    """
    Reorder deliverables for a trial by providing ordered list of deliverable IDs
    
    - **my_trials_id**: Trial ID to reorder deliverables for
    - **reorder_data**: List of deliverable IDs in desired order (must include all deliverables)
    """
    
    form = ReorderDeliverablesForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        my_trials_id=my_trials_id,
        **reorder_data,
    )
    
    return await reorder_deliverables_handler(form, db)


@my_trials_router.put("/deliverable/{deliverable_id}/workflow")
async def update_deliverable_workflow(
    deliverable_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    workflow_data: dict,
):
    """
    Update workflow definition for a deliverable and reinitialize workflow stage instances (Kitsa Admin only)
    
    - **deliverable_id**: Deliverable ID to update workflow for
    - **workflow_data**: New workflow_definition_id to assign
    """
    
    form = UpdateDeliverableWorkflowForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        **workflow_data,
    )
    
    return await update_deliverable_workflow_handler(form, db)


@my_trials_router.get("/deliverable/{deliverable_id}/trial-contexts")
async def get_trial_contexts(
    deliverable_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get all trial context records for a deliverable
    
    - **deliverable_id**: Deliverable ID to get trial contexts for
    """
    
    form = TrialContextListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id
    )
    
    return await get_trial_contexts_handler(form, db)


@my_trials_router.put("/deliverable/{deliverable_id}/trial-contexts")
async def update_trial_contexts(
    deliverable_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    context_data: dict,
):
    """
    Update trial context records for a deliverable (delete all and insert new)
    
    - **deliverable_id**: Deliverable ID to update trial contexts for
    - **context_data**: List of trial context items to set (replaces all existing)
    """
    
    form = UpdateTrialContextsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        **context_data,
    )
    
    return await update_trial_contexts_handler(form, db)


# ------------------------------------------------
# Section APIs (General - works for all deliverables)
# ------------------------------------------------

@my_trials_router.post("/section/add")
async def add_section(
    section_data: InitializeSectionForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Create a new section"""
    section_data.org_id = user_context['active_org_id']
    section_data.user_id = user_context['user_id']
    return await initialize_section_handler(section_data, db)


@my_trials_router.get("/section/list/{deliverable_id}")
async def get_section_list(
    user_context: CurrentUserContext,
    deliverable_id: int,
    db: DBSession
):
    """Get all sections for a deliverable separated into content and virtual sections"""
    form = SectionListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id
    )
    return await get_sections_handler(form, db)


@my_trials_router.get("/section/detail/{deliverable_id}/{section_id}")
async def get_section_detail(
    deliverable_id: int,
    section_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get detailed information for a specific section
    
    - **org_id**: Organization ID
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = SectionDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id
    )
    
    return await get_section_detail_handler(form, db)


@my_trials_router.put("/section/update/{deliverable_id}/{section_id}")
async def update_section(
    update_data: UpdateSectionForm,
    deliverable_id: int,
    section_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update a section's tags, status, and/or notes
    
    - **org_id**: Organization ID
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """
    update_data.deliverable_id = deliverable_id
    update_data.section_id = section_id
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    
    return await update_section_handler(update_data, db)


@my_trials_router.put("/section/edit/{deliverable_id}/{section_id}")
async def edit_section(
    edit_data: EditSectionForm,
    deliverable_id: int,
    section_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Edit a section with comprehensive updates
    
    - **org_id**: Organization ID  
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID to edit
    """
    edit_data.deliverable_id = deliverable_id
    edit_data.section_id = section_id
    edit_data.org_id = user_context['active_org_id']
    edit_data.user_id = user_context['user_id']
    
    return await edit_section_handler(edit_data, db)


@my_trials_router.delete("/section/delete/{deliverable_id}/{section_id}")
async def delete_section(
    deliverable_id: int,
    section_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Delete a section
    
    - **org_id**: Organization ID
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID to delete
    """
    form = DeleteSectionForm(
        deliverable_id=deliverable_id,
        section_id=section_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id']
    )
    
    return await delete_section_handler(form, db)


@my_trials_router.put("/section/update-members/{deliverable_id}/{section_id}")
async def update_section_members(
    update_data: UpdateWorkflowStageMembersForm,
    deliverable_id: int,
    section_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update section members
    
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID
    """
    update_data.deliverable_id = deliverable_id
    update_data.section_id = section_id
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    
    return await update_section_members_handler(update_data, db)


@my_trials_router.put("/section/update-workflow-stage-instance/{deliverable_id}/{section_id}/{workflow_stage_id}")
async def update_workflow_stage_instance(
    update_data: UpdateWorkflowStageInstanceForm,
    deliverable_id: int,
    section_id: int,
    workflow_stage_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update workflow stage instance properties such as editability
    
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID
    - **workflow_stage_id**: Workflow Stage ID
    - **is_editable**: Boolean to set if the stage is editable
    """
    update_data.deliverable_id = deliverable_id
    update_data.section_id = section_id
    update_data.workflow_stage_id = workflow_stage_id
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    
    return await update_workflow_stage_instance_handler(update_data, db)


# ------------------------------------------------
# Agent Chat APIs (General - works for all deliverables)
# ------------------------------------------------

@my_trials_router.get("/chat/enter/{deliverable_id}/{section_id}")
async def enter_section_chat(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db: DBSession
):
    """Enter section chat (content section or virtual section)"""
    form = EnterChatForm(
        user_id=user_context['user_id'],
        active_org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id
    )
    
    return await handler_enter_chat(form, db)


@my_trials_router.get("/chat/history/{deliverable_id}/{section_id}")
async def get_conversations(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db: DBSession
):
    """Get conversations for section"""
    form = GetConversationsForm(
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        section_id=section_id
    )
    
    return await handler_get_conversations(form, db)


@my_trials_router.post("/chat/start/{deliverable_id}/{section_id}")
async def start_conversation(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db: DBSession,
    force_new: bool = True,
    title: Optional[str] = None,
    message_limit: Optional[int] = 50
):
    """Start a new conversation"""
    form = EnterChatForm(
        user_id=user_context['user_id'],
        active_org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        message_limit=message_limit,
        force_new=force_new,
        title=title
    )
    
    return await handler_enter_chat(form, db)


@my_trials_router.websocket("/{deliverable_id}/ws")
async def send_message(
    deliverable_id: int,
    websocket: WebSocket,
    db: DBSession,
    kitsa_access_token: Optional[str] = Cookie(None),
):
    """Send a message (simple status updates) over WebSocket.

    Connection ID is derived deterministically from the access token: ws-{org_id}-{user_id}.
    This yields a single persistent channel per (org,user); refreshing the page replaces
    the previous socket automatically.
    """
    
    try:
        # Connect the WebSocket and get connection_id
        connection_id = await websocket_manager.connect(websocket, kitsa_access_token)

        if not kitsa_access_token:
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='expired')
            )
            websocket_manager.disconnect(connection_id)
            return

        current_user = decode_token(kitsa_access_token)

        if not current_user or not current_user.get('sub'):
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='expired')
            )
            websocket_manager.disconnect(connection_id)
            return

        # Listen for messages
        while True:
            # Receive message from client
            client_message = json.loads(await websocket.receive_text())

            if not isinstance(client_message.get('conversation_id'), int):
                await websocket_manager.send_message(
                    connection_id,
                    Message(
                        type='error',
                        message=f"Invalid conversation_id: {client_message.get('conversation_id')}"
                    )
                )
                continue

            form_data = SendMessageForm(
                deliverable_id=deliverable_id,
                conversation_id=client_message['conversation_id'],
                message=client_message.get('message'),
                user_id = current_user['sub']
            )

            # Process the message (this creates a background task)
            asyncio.create_task(handler_send_message_websocket(
                form_data, db,
                connection_id
            ))

    except WebSocketDisconnect:
        websocket_manager.disconnect(connection_id)
        print(f"Client {connection_id} disconnected")
        
    except Exception as e:
        print(f"Unexpected error in WebSocket connection {connection_id}: {e}")
        websocket_manager.disconnect(connection_id)
        await websocket.close()


@my_trials_router.websocket("/{deliverable_id}/ws/tool")
async def send_message_tool(
    deliverable_id: int,
    websocket: WebSocket,
    db: DBSession,
    kitsa_access_token: Optional[str] = Cookie(None),
):
    """Send a message (tool streaming) over WebSocket.

    Deterministic connection_id: ws-{org_id}-{user_id}. Refresh replaces existing socket.
    """
    
    try:
        # Connect the WebSocket and get connection_id
        connection_id = await websocket_manager.connect(websocket, kitsa_access_token)

        if not kitsa_access_token:
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='expired')
            )
            websocket_manager.disconnect(connection_id)
            return

        current_user = decode_token(kitsa_access_token)

        if not current_user or not current_user.get('sub'):
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='expired')
            )
            websocket_manager.disconnect(connection_id)
            return

        # Listen for messages
        while True:
            # Receive message from client
            client_message = json.loads(await websocket.receive_text())

            if not isinstance(client_message.get('conversation_id'), int):
                await websocket_manager.send_message(
                    connection_id,
                    Message(
                        type='error',
                        message=f"Invalid conversation_id: {client_message.get('conversation_id')}"
                    )
                )
                continue

            form_data = SendMessageForm(
                deliverable_id=deliverable_id,
                conversation_id=client_message['conversation_id'],
                message=client_message.get('message'),
                user_id = current_user['sub']
            )

            # Process the message (this creates a background task)
            # NOTE: We don't pass 'db' because the handler creates its own session
            # to avoid SQLAlchemy state errors when the parent session closes
            asyncio.create_task(handler_send_message_websocket_tool(
                form_data,
                connection_id
            ))

    except WebSocketDisconnect:
        websocket_manager.disconnect(connection_id)
        print(f"Client {connection_id} disconnected")
        
    except Exception as e:
        print(f"Unexpected error in WebSocket connection {connection_id}: {e}")
        websocket_manager.disconnect(connection_id)
        await websocket.close()


@my_trials_router.post("/chat/send/{conversation_id}")
async def send_message_post(
    user_context: CurrentUserContext,
    conversation_id: int,
    request_data: SendMessageForm,
    db: DBSession
):
    """Send a message - MODERNIZED with simplified parameters"""
    request_data.user_id = user_context['user_id']
    request_data.conversation_id = conversation_id
    
    return await handler_send_message(request_data, db)


@my_trials_router.post("/chat/stream/{conversation_id}")
async def send_message_stream(
    user_context: CurrentUserContext,
    conversation_id: int,
    request_data: SendMessageForm,
    db: DBSession
):
    """Send a message with streaming response - MODERNIZED"""
    request_data.user_id = user_context['user_id']
    request_data.conversation_id = conversation_id
    
    return await handler_send_message_stream(request_data, db)


@my_trials_router.post("/chat/messages/load-more")
async def load_more_messages(
    user_context: CurrentUserContext,
    request_data: LoadMoreMessagesForm,
    db: DBSession
):
    """Load more messages for a conversation (timestamp-based pagination)"""
    request_data.user_id = user_context['user_id']
    
    return await handler_load_more_messages(request_data, db)


@my_trials_router.get("/chat/detail/{deliverable_id}/{conversation_id}")
async def get_conversation_history(
    deliverable_id: int,
    conversation_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    limit: Optional[int] = 50,
    before_timestamp: Optional[str] = None,
    include_metadata: Optional[bool] = True
):
    """Get conversation history with timestamp-based pagination support"""
    form = GetConversationHistoryForm(
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        conversation_id=conversation_id,
        limit=limit,
        before_timestamp=before_timestamp,
        include_metadata=include_metadata
    )
    
    return await handler_get_conversation_history(form, db)


@my_trials_router.delete("/chat/delete/{deliverable_id}/{conversation_id}")
async def delete_conversation(
    deliverable_id: int,
    conversation_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Delete a conversation and all associated data"""
    form = DeleteConversationForm(
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        conversation_id=conversation_id
    )
    
    return await handler_delete_conversation(form, db)


@my_trials_router.get("/chat/status/{deliverable_id}/{conversation_id}")
async def check_conversation_status(
    deliverable_id: int,
    conversation_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Check conversation status (heartbeat API for frontend polling)
    
    Returns:
        - status: "initializing", "in_progress", or "active"
        - can_send_message: bool indicating if ready for new messages
        - time_in_current_status_seconds: elapsed time
        - is_stuck: True if stuck for > 10 minutes (auto-resets)
    """
    return await handler_check_conversation_status(
        conversation_id=conversation_id,
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        db=db
    )


# ------------------------------------------------
# Section Content Management APIs (General - works for all deliverables)
# ------------------------------------------------

@my_trials_router.get("/content/detail/{deliverable_id}/{section_id}")
async def get_section_content(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db: DBSession,
    content_version_id: Optional[int] = None,
):
    """
    Get current content details for a specific section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Optional content version ID to retrieve specific version, if not provided will return latest version
    """
    request_data = GetContentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id= content_version_id
    )

    return await get_content_handler(request_data, db)


@my_trials_router.get("/content/edit/{deliverable_id}/{section_id}/{content_version_id}")
async def edit_check_content(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    db: DBSession
):
    """
    Check if content is editable for a specific section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID within the section
    """
    request_data = StartEditContentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await content_edit_handler(request_data, db)


@my_trials_router.put("/content/update/{deliverable_id}/{section_id}/{content_version_id}")
async def update_section_content(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    request_data: UpdateSectionContentForm,
    db: DBSession
):
    """
    Update content for a section
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to update
    """
    
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_content_handler(request_data, db)


@my_trials_router.put("/content/finish-edit/{deliverable_id}/{section_id}/{content_version_id}")
async def finish_edit_content(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    db: DBSession
):
    """
    Finish editing content for a specific section (unlock content)

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID within the section
    """
    request_data = FinishEditContentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await content_finish_edit_handler(request_data, db)


@my_trials_router.put("/content/lock-status/{deliverable_id}/{section_id}/{content_version_id}")
async def update_content_lock_status(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    request_data: LockUnlockContentForm,
    db: DBSession
):
    """
    Update lock status for a section content
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to update lock status for
    """
    
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_content_lock_status_handler(request_data, db)


# ------------------------------------------------
# Section Comment APIs (General - works for all deliverables)
# ------------------------------------------------

@my_trials_router.post("/comments/add/{deliverable_id}/{section_id}/{content_version_id}")
async def add_section_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    request_data: AddSectionCommentForm,
    db: DBSession
):
    """
    Add a comment to a section
    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to add the comment to
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await add_comment_handler(request_data, db)


@my_trials_router.post("/comments/reply/{deliverable_id}/{section_id}/{parent_comment_id}")
async def add_reply_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    parent_comment_id: int,
    request_data: AddReplyCommentForm,
    db: DBSession
):
    """
    Add a reply to an existing comment in a section

    - **parent_comment_id**: Parent comment ID to reply to
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.parent_comment_id = parent_comment_id

    return await add_reply_comment_handler(request_data, db)


@my_trials_router.delete("/comments/delete/{deliverable_id}/{section_id}/{content_version_id}/{comment_id}")
async def delete_section_comment(
    user_context: CurrentUserContext,
    deliverable_id: str,
    section_id: int,
    content_version_id: int,
    comment_id: int,
    db: DBSession
):
    """
    Delete a comment from a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to delete the comment from
    - **comment_id**: Comment ID to delete
    """

    request_data = DeleteSectionCommentForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id,
        comment_id=comment_id
    )

    return await delete_comment_handler(request_data, db)


@my_trials_router.get("/comments/detail/{deliverable_id}/{section_id}/{content_version_id}")
async def get_content_comments(
    user_context: CurrentUserContext,
    deliverable_id: str,
    section_id: int,
    content_version_id: int,
    db: DBSession
):
    """
    Get comments for a specific content version

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to retrieve comments for
    """
    request_data = GetContentCommentsForm(
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await get_comment_detail_handler(request_data, db)


@my_trials_router.put("/comments/edit/{deliverable_id}/{section_id}/{content_version_id}/{comment_id}")
async def edit_section_comment(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    comment_id: int,
    request_data: EditSectionCommentForm,
    db: DBSession
):
    """
    Edit a comment in a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to edit the comment in
    - **comment_id**: Comment ID to edit
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id
    request_data.comment_id = comment_id

    return await edit_comment_handler(request_data, db)


@my_trials_router.get("/feedback/detail/{deliverable_id}/{section_id}")
async def get_section_feedbacks(
    user_context: CurrentUserContext,
    deliverable_id: str,
    section_id: int,
    db: DBSession
):
    """
    Get feedbacks for a specific section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    """
    request_data = GetSectionFeedbacksForm(
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        deliverable_id=deliverable_id,
        section_id=section_id
    )

    return await get_feedback_detail_handler(request_data, db)


@my_trials_router.patch("/feedback/update/{deliverable_id}/{section_id}/{feedback_id}")
async def updated_section_feedback(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    feedback_id: int,
    request_data: UpdateSectionFeedbackForm,
    db: DBSession
):
    """
    Edit a comment in a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to edit the comment in
    - **feedback_id**: Comment ID to edit
    """
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.feedback_id = feedback_id

    return await update_feedback_handler(request_data, db)


@my_trials_router.delete("/feedback/delete/{deliverable_id}/{section_id}/{feedback_id}")
async def delete_section_feedback(
    user_context: CurrentUserContext,
    deliverable_id: str,
    section_id: int,
    feedback_id: int,
    db: DBSession
):
    """
    Delete a feedback from a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **feedback_id**: Comment ID to delete
    """

    request_data = DeleteSectionFeedbackForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        feedback_id=feedback_id
    )

    return await delete_feedback_handler(request_data, db)


# ------------------------------------------------
# Approval Workflow Management APIs (General - works for all deliverables)
# ------------------------------------------------

@my_trials_router.get("/workflow/detail/{deliverable_id}/{section_id}")
async def get_workflow_details(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db: DBSession
):
    """
    Get workflow details for a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    """
    request_data = GetWorkflowDetailsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id
    )

    return await get_workflow_detail_handler(request_data, db)


@my_trials_router.get("/workflow/event-logs/{deliverable_id}/{section_id}")
async def get_section_event_logs(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    db: DBSession,
    content_version_id: Optional[int] = Query(None, description="Search by content_version_id"),
):
    """
    Get workflow event logs for a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID within the section
    """
    
    request_data = GetSectionEventLogs(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        deliverable_id=deliverable_id,
        section_id=section_id,
        content_version_id=content_version_id
    )

    return await get_section_event_logs_handler(request_data, db)


@my_trials_router.put("/workflow/status-update/{deliverable_id}/{section_id}/{content_version_id}")
async def update_workflow_status(
    user_context: CurrentUserContext,
    deliverable_id: int,
    section_id: int,
    content_version_id: int,
    request_data: WorkflowStatusUpdateForm,
    db: DBSession
):
    """
    Update workflow status for a section

    - **deliverable_id**: Deliverable ID
    - **section_id**: Section ID within the deliverable
    - **content_version_id**: Content version ID to update status for
    """
    
    request_data.user_id = user_context['user_id']
    request_data.org_id = user_context['active_org_id']
    request_data.deliverable_id = deliverable_id
    request_data.section_id = section_id
    request_data.content_version_id = content_version_id

    return await update_workflow_status_handler(request_data, db)
