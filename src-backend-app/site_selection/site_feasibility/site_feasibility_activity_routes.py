from typing     import Optional, List
import json
from fastapi    import APIRouter, Query, File, Form, UploadFile

from common.db.multi_db_dependencies    import WebsiteDB, PortalDB
from common.auth.dependencies           import CurrentUserContext
from common.models.api_models           import PaginationRequest

from site_selection.site_feasibility.activity.operations.handler_site_activity_add    import handler as add_site_selection_activity_handler, AddSiteSelectionActivityForm, DocumentUploadInfo as ActivityDocumentUploadInfo
from site_selection.site_feasibility.activity.operations.handler_site_activity_delete import handler as delete_site_selection_activity_handler, DeleteSiteSelectionActivityForm
from site_selection.site_feasibility.activity.operations.handler_site_activity_get    import handler as list_site_selection_activities_handler, GetSiteSelectionActivitiesForm
from site_selection.site_feasibility.activity.operations.handler_site_activity_update import handler as update_site_selection_activity_handler, UpdateSiteSelectionActivityForm
from site_selection.site_feasibility.activity.operations.handler_site_activity_edit   import handler as edit_site_selection_activity_handler, EditSiteSelectionActivityForm, DocumentUploadInfo as EditActivityDocumentUploadInfo

from site_selection.site_feasibility.activity.team_members.handler_site_team_member_add    import handler as add_team_member_handler,    AddSiteTeamMemberForm
from site_selection.site_feasibility.activity.team_members.handler_site_team_member_list   import handler as list_team_members_handler,   ListSiteTeamMembersForm
from site_selection.site_feasibility.activity.team_members.handler_site_team_member_get    import handler as get_team_member_handler,     GetSiteTeamMemberForm
from site_selection.site_feasibility.activity.team_members.handler_site_team_member_edit   import handler as edit_team_member_handler,    EditSiteTeamMemberForm
from site_selection.site_feasibility.activity.team_members.handler_site_team_member_delete import handler as delete_team_member_handler,  DeleteSiteTeamMemberForm

site_feasibility_activity_router = APIRouter()


# ------------------------------------------------
# Site Feasibility Activity APIs
# ------------------------------------------------

@site_feasibility_activity_router.post("/activity/add")
async def add_site_selection_activity(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    site_selection_site_id: int = Form(...),
    trial_id: int = Form(...),
    module_id: int = Form(...),
    activity_type: str = Form(...),
    activity_detail: Optional[str] = Form(None),
    activity_info: Optional[str] = Form(None),
    priority: Optional[str] = Form("medium"),
    tags: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    file_descriptions: Optional[str] = Form(None)
):
    """
    Add an activity to a site within a site selection.
    
    - **site_selection_site_id**: Site Selection Site ID
    - **activity_type**: Type of activity
    - **activity_detail**: Brief description
    - **activity_info**: JSON string with structured data
    - **priority**: Priority level (low, medium, high, urgent)
    - **tags**: Tags as JSON array string or comma-separated
    - **notes**: Additional notes
    - **files**: Multiple files to upload
    - **file_descriptions**: JSON array of file descriptions
    """
    parsed_activity_info = None
    parsed_tags = None
    parsed_file_descriptions = None
    parse_error = None
    
    try:
        if activity_info:
            try:
                parsed_activity_info = json.loads(activity_info)
            except json.JSONDecodeError as e:
                parse_error = f"Invalid JSON format for activity_info: {str(e)}"
        
        if not parse_error and tags:
            try:
                parsed_tags = json.loads(tags)
                if not isinstance(parsed_tags, list):
                    parsed_tags = [str(parsed_tags)]
            except json.JSONDecodeError:
                parsed_tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
        
        if not parse_error and file_descriptions:
            try:
                parsed_file_descriptions = json.loads(file_descriptions)
                if not isinstance(parsed_file_descriptions, list):
                    parsed_file_descriptions = [str(parsed_file_descriptions)]
            except json.JSONDecodeError as e:
                parse_error = f"Invalid JSON format for file_descriptions: {str(e)}"
        
        documents = None
        if not parse_error and files:
            if len(files) > 10:
                parse_error = "Maximum of 10 files allowed per activity"
            else:
                documents = []
                for idx, file in enumerate(files):
                    if not file.filename:
                        parse_error = f"File at index {idx} has no filename"
                        break
                    
                    description = None
                    if parsed_file_descriptions and idx < len(parsed_file_descriptions):
                        description = parsed_file_descriptions[idx]
                    
                    documents.append(ActivityDocumentUploadInfo(
                        file=file,
                        description=description
                    ))
        
        if parse_error:
            return await add_site_selection_activity_handler(
                form=None,
                db=db_t,
                error=parse_error
            )
        
        activity_data = AddSiteSelectionActivityForm(
            site_selection_site_id=site_selection_site_id,
            trial_id=trial_id,
            module_id=module_id,
            user_id=user_context['user_id'],
            org_id=user_context['active_org_id'],
            activity_type=activity_type,
            activity_detail=activity_detail,
            activity_info=parsed_activity_info,
            priority=priority,
            tags=parsed_tags,
            notes=notes,
            documents=documents
        )
        
        return await add_site_selection_activity_handler(activity_data, db_t)
        
    except Exception as e:
        return await add_site_selection_activity_handler(
            form=None,
            db=db_t,
            error=f"Error processing request: {str(e)}"
        )


@site_feasibility_activity_router.delete("/activity/delete/{site_selection_site_id}/{activity_id}")
async def delete_site_selection_activity(
    site_selection_site_id: int,
    activity_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
    module_id: int = Query(..., description="Site Selection module ID"),
):
    """
    Delete an activity from a site within a site selection

    - **site_selection_site_id**: Site Selection Site ID
    - **activity_id**: Activity ID to delete
    - **trial_id**: Trial ID (query param)
    - **module_id**: Site Selection module ID (query param)
    """
    delete_data = DeleteSiteSelectionActivityForm(
        site_selection_site_id=site_selection_site_id,
        activity_id=activity_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        trial_id=trial_id,
        module_id=module_id,
    )

    return await delete_site_selection_activity_handler(delete_data, db_t)


@site_feasibility_activity_router.get("/activity/list/{site_selection_site_id}")
async def list_site_selection_activities(
    site_selection_site_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
    module_id: int = Query(..., description="Site Selection module ID"),
    page: int = 0,
    page_size: int = 25,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    activity_type: Optional[List[str]] = Query(None, alias="activity_type[]"),
    priority: Optional[List[str]] = Query(None, alias="priority[]"),
    tags: Optional[List[str]] = Query(None, alias="tags[]"),
    activity_detail: Optional[str] = Query(None, description="Search in activity detail (partial match)"),
    notes: Optional[str] = None
):
    """
    List all activities for a site within a site selection

    - **site_selection_site_id**: Site Selection Site ID
    - **trial_id**: Trial ID
    - **module_id**: Site Selection module ID
    - **page**: Page number (0-indexed)
    - **page_size**: Number of items per page
    - **sort_by**: Sort field (created_at, updated_at, priority)
    - **sort_dir**: Sort direction (asc, desc)
    - **activity_type**: Filter by activity types
    - **priority**: Filter by priorities
    - **tags[]**: Filter by tags
    - **notes**: Search in notes field
    """
    form = GetSiteSelectionActivitiesForm(
        site_selection_site_id=site_selection_site_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        trial_id=trial_id,
        module_id=module_id,
        activity_type=activity_type,
        priority=priority,
        tags=tags,
        activity_detail=activity_detail,
        notes=notes,
        pagination=PaginationRequest(
            page=page,
            limit=page_size,
            sort_by=sort_by,
            sort_dir=sort_dir
        )
    )

    return await list_site_selection_activities_handler(form, db_t)


@site_feasibility_activity_router.patch("/activity/update/{site_selection_site_id}/{activity_id}")
async def update_site_selection_activity(
    site_selection_site_id: int,
    activity_id: int,
    update_data: UpdateSiteSelectionActivityForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
    module_id: int = Query(..., description="Site Selection module ID"),
):
    """
    Update an activity for a site within a site selection

    - **site_selection_site_id**: Site Selection Site ID
    - **activity_id**: Activity ID to update
    - **trial_id**: Trial ID (query param)
    - **module_id**: Site Selection module ID (query param)
    """
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    update_data.site_selection_site_id = site_selection_site_id
    update_data.activity_id = activity_id
    update_data.trial_id = trial_id
    update_data.module_id = module_id

    return await update_site_selection_activity_handler(update_data, db_t)


@site_feasibility_activity_router.put("/activity/edit/{site_selection_site_id}/{activity_id}")
async def edit_site_selection_activity(
    site_selection_site_id: int,
    activity_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Form(...),
    module_id: int = Form(...),
    activity_detail: Optional[str] = Form(None),
    activity_info: Optional[str] = Form(None),
    priority: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    file_descriptions: Optional[str] = Form(None),
    delete_document_ids: Optional[str] = Form(None)
):
    """
    Edit an activity for a site within a site selection.
    
    - **site_selection_site_id**: Site Selection Site ID
    - **activity_id**: Activity ID to edit
    - **activity_detail**: Brief description
    - **activity_info**: JSON string with structured data
    - **priority**: Priority level (low, medium, high, urgent)
    - **tags**: Tags as JSON array string or comma-separated
    - **notes**: Additional notes
    - **files**: Multiple files to upload (ADDS to existing files if provided)
    - **file_descriptions**: JSON array of file descriptions
    - **delete_document_ids**: JSON array of document IDs to delete
    """
    parsed_activity_info = None
    parsed_tags = None
    parsed_file_descriptions = None
    parsed_delete_document_ids = None
    parse_error = None
    
    try:
        if activity_info:
            try:
                parsed_activity_info = json.loads(activity_info)
            except json.JSONDecodeError as e:
                parse_error = f"Invalid JSON format for activity_info: {str(e)}"
        
        if not parse_error and tags:
            try:
                parsed_tags = json.loads(tags)
                if not isinstance(parsed_tags, list):
                    parsed_tags = [str(parsed_tags)]
            except json.JSONDecodeError:
                parsed_tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
        
        if not parse_error and file_descriptions:
            try:
                parsed_file_descriptions = json.loads(file_descriptions)
                if not isinstance(parsed_file_descriptions, list):
                    parsed_file_descriptions = [str(parsed_file_descriptions)]
            except json.JSONDecodeError as e:
                parse_error = f"Invalid JSON format for file_descriptions: {str(e)}"
        
        if not parse_error and delete_document_ids:
            try:
                parsed_delete_document_ids = json.loads(delete_document_ids)
                if not isinstance(parsed_delete_document_ids, list):
                    parsed_delete_document_ids = [int(parsed_delete_document_ids)]
                else:
                    parsed_delete_document_ids = [int(doc_id) for doc_id in parsed_delete_document_ids]
            except (json.JSONDecodeError, ValueError) as e:
                parse_error = f"Invalid JSON format for delete_document_ids: {str(e)}"
        
        documents = None
        if not parse_error and files:
            if len(files) > 10:
                parse_error = "Maximum of 10 files allowed per activity"
            else:
                documents = []
                for idx, file in enumerate(files):
                    if not file.filename:
                        parse_error = f"File at index {idx} has no filename"
                        break
                    
                    description = None
                    if parsed_file_descriptions and idx < len(parsed_file_descriptions):
                        description = parsed_file_descriptions[idx]
                    
                    documents.append(EditActivityDocumentUploadInfo(
                        file=file,
                        description=description
                    ))
        
        if parse_error:
            return await edit_site_selection_activity_handler(
                form=None,
                db=db_t,
                error=parse_error
            )
        
        activity_data = EditSiteSelectionActivityForm(
            site_selection_site_id=site_selection_site_id,
            activity_id=activity_id,
            trial_id=trial_id,
            module_id=module_id,
            user_id=user_context['user_id'],
            org_id=user_context['active_org_id'],
            activity_detail=activity_detail,
            activity_info=parsed_activity_info,
            priority=priority,
            tags=parsed_tags,
            notes=notes,
            documents=documents,
            delete_document_ids=parsed_delete_document_ids
        )
        
        return await edit_site_selection_activity_handler(activity_data, db_t)
        
    except Exception as e:
        return await edit_site_selection_activity_handler(
            form=None,
            db=db_t,
            error=f"Error processing request: {str(e)}"
        )


# ------------------------------------------------
# Site Team Member APIs
# ------------------------------------------------

@site_feasibility_activity_router.post("/team-member/add")
async def add_site_team_member(
    add_data: AddSiteTeamMemberForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Add a team member to a site within a site selection.

    Creates a `MySiteTeamMember` scoped to the physical site and a
    `MySiteTeamMemberAssociation` that grants visibility to users of this
    trial/module.

    - **site_selection_site_id**: Site Selection Site ID
    - **trial_id**: Trial ID
    - **module_id**: Site Selection module ID
    - **first_name** / **last_name** / **role**: Required member fields
    """
    add_data.user_id        = user_context['user_id']
    add_data.org_id         = user_context['active_org_id']

    return await add_team_member_handler(add_data, db_t)


@site_feasibility_activity_router.get("/team-member/list/{site_selection_site_id}")
async def list_site_team_members(
    site_selection_site_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
    module_id: int = Query(..., description="Site Selection module ID"),
    search: Optional[str] = Query(None, description="Search across name and email"),
    role: Optional[str] = Query(None, description="Filter by role (partial match)"),
    department: Optional[str] = Query(None, description="Filter by department (partial match)"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    tags: Optional[List[str]] = Query(None, alias="tags[]", description="Filter by tags"),
    page: int = Query(0, ge=0, description="Page number (0-based)"),
    page_size: int = Query(25, gt=0, le=100, description="Results per page"),
    sort_by: str = Query("last_name", description="Sort field"),
    sort_dir: str = Query("asc", description="Sort direction: asc | desc"),
):
    """
    List team members for a site within a site selection.

    Only returns members that have an association with the given trial/module.

    - **site_selection_site_id**: Site Selection Site ID (path)
    - **trial_id** / **module_id**: Required query params
    """
    form = ListSiteTeamMembersForm(
        site_selection_site_id=site_selection_site_id,
        trial_id=trial_id,
        module_id=module_id,
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        search=search,
        role=role,
        department=department,
        is_active=is_active,
        tags=tags,
        pagination=PaginationRequest(
            page=page,
            limit=page_size,
            sort_by=sort_by,
            sort_dir=sort_dir,
        ),
    )

    return await list_team_members_handler(form, db_t)


@site_feasibility_activity_router.get("/team-member/{team_member_id}")
async def get_site_team_member(
    team_member_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
    module_id: int = Query(..., description="Site Selection module ID"),
):
    """
    Get a single team member by ID.

    The member is only returned if it has an association with the given trial/module.

    - **team_member_id**: Team member ID (path)
    - **trial_id** / **module_id**: Required query params
    """
    form = GetSiteTeamMemberForm(
        team_member_id=team_member_id,
        trial_id=trial_id,
        module_id=module_id,
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
    )

    return await get_team_member_handler(form, db_t)


@site_feasibility_activity_router.put("/team-member/edit/{team_member_id}")
async def edit_site_team_member(
    team_member_id: int,
    edit_data: EditSiteTeamMemberForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
    module_id: int = Query(..., description="Site Selection module ID"),
):
    """
    Fully edit a team member (PUT).

    All provided fields are written; non-provided fields are left unchanged.

    - **team_member_id**: Team member ID (path)
    - **trial_id** / **module_id**: Required query params
    """
    edit_data.team_member_id    = team_member_id
    edit_data.trial_id          = trial_id
    edit_data.module_id         = module_id
    edit_data.user_id           = user_context['user_id']
    edit_data.org_id            = user_context['active_org_id']

    return await edit_team_member_handler(edit_data, db_t)


@site_feasibility_activity_router.delete("/team-member/delete/{team_member_id}")
async def delete_site_team_member(
    team_member_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
    module_id: int = Query(..., description="Site Selection module ID"),
):
    """
    Delete a team member.

    Removes the trial/module association. If the member has no remaining
    associations they are fully deleted.

    - **team_member_id**: Team member ID (path)
    - **trial_id** / **module_id**: Required query params
    """
    form = DeleteSiteTeamMemberForm(
        team_member_id=team_member_id,
        trial_id=trial_id,
        module_id=module_id,
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
    )

    return await delete_team_member_handler(form, db_t)
