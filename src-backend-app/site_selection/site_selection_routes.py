from typing import Optional, List
import json
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, Cookie, File, Form, UploadFile

from common.db.dependencies import DBSession
from common.auth.dependencies import CurrentUserContext


# Import handlers
from site_selection.my_site_selection.handler_my_site_selection_get                     import handler as get_site_selection_handler, SiteSelectionListForm
from site_selection.my_site_selection.handler_my_site_selection_edit                    import handler as edit_site_selection_handler, EditSiteSelectionForm
from site_selection.my_site_selection.handler_my_site_selection_update                  import handler as update_site_selection_handler, UpdateSiteSelectionForm
from site_selection.my_site_selection.handler_my_site_selection_detail                  import handler as detail_site_selection_handler, SiteSelectionDetailForm

from site_selection.my_site_selection.handler_my_site_selection_team_get                import handler as get_team_members_handler, GetTeamMembersForm
from site_selection.my_site_selection.handler_my_site_selection_team_add                import handler as add_team_members_handler, AddTeamMembersForm
from site_selection.my_site_selection.handler_my_site_selection_team_update             import handler as update_team_members_handler, UpdateTeamMembersForm
from site_selection.my_site_selection.handler_my_site_selection_team_delete             import handler as delete_team_members_handler, DeleteTeamMembersForm

from site_selection.my_site_selection_sites.handler_sites_get                           import handler as get_site_selection_sites_handler, SiteSelectionSitesListForm
from site_selection.my_site_selection_sites.handler_sites_update                        import handler as update_site_selection_sites_handler, UpdateSiteSelectionSiteForm
from site_selection.my_site_selection_sites.handler_sites_delete                        import handler as delete_site_selection_sites_handler, DeleteSiteSelectionSitesForm
from site_selection.my_site_selection_sites.handler_sites_add                           import handler as add_site_selection_sites_handler, AddSiteToSiteSelectionForm
from site_selection.my_site_selection_sites.handler_sites_statistics                    import handler as site_selection_statistics_handler, SiteSelectionStatisticsForm

from site_selection.site_feasibility.activity.handler_site_activity_add                 import handler as add_site_selection_activity_handler, AddSiteSelectionActivityForm, DocumentUploadInfo
from site_selection.site_feasibility.activity.handler_site_activity_delete              import handler as delete_site_selection_activity_handler, DeleteSiteSelectionActivityForm
from site_selection.site_feasibility.activity.handler_site_activity_get                 import handler as list_site_selection_activities_handler, GetSiteSelectionActivitiesForm
from site_selection.site_feasibility.activity.handler_site_activity_update              import handler as update_site_selection_activity_handler, UpdateSiteSelectionActivityForm
from site_selection.site_feasibility.activity.handler_site_activity_edit                import handler as edit_site_selection_activity_handler, EditSiteSelectionActivityForm

from site_selection.site_feasibility.documents.handler_site_document_add                import handler as add_site_selection_document_handler, AddSiteSelectionDocumentsForm, DocumentUploadInfo
from site_selection.site_feasibility.documents.handler_site_document_delete             import handler as delete_site_selection_document_handler, DeleteSiteSelectionDocumentForm
from site_selection.site_feasibility.documents.handler_site_document_edit               import handler as edit_site_selection_document_handler, EditSiteSelectionDocumentForm
from site_selection.site_feasibility.documents.handler_site_document_get                import handler as list_site_selection_documents_handler, GetSiteSelectionDocumentsForm

from protocol.utils.utils_websocket                                                     import websocket_manager, Message

site_selection_router = APIRouter()

# ------------------------------------------------
# Site Selection Management APIs
# ------------------------------------------------

@site_selection_router.get("/list")
async def get_site_selections(
    user_context: CurrentUserContext,
    db: DBSession,
    org_id: Optional[int] = Query(None, description="Filter by organization ID"),
    trial_id: Optional[str] = Query(None, description="Filter by trial ID"),
    status: Optional[List[str]] = Query(None, description="Filter by site selection statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """Get site selections with optional filtering and pagination"""
    form = SiteSelectionListForm(
        user_id=user_context['user_id'],
        org_id=org_id or user_context['active_org_id'],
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
    return await get_site_selection_handler(form, db)


@site_selection_router.get("/detail/{site_selection_id}")
async def get_site_selection_detail(
    site_selection_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Get detailed information about a specific site selection"""
    form = SiteSelectionDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        site_selection_id=site_selection_id
    )
    return await detail_site_selection_handler(form, db)


@site_selection_router.put("/edit/{site_selection_id}")
async def edit_site_selection(
    site_selection_id: int,
    edit_data: EditSiteSelectionForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Edit a site selection with comprehensive updates including trial information

    - **org_id**: Organization ID
    - **site_selection_id**: Site Selection ID to edit
    - **trial_id**: Optional trial ID to update
    - **protocol_version_name**: Optional version name to update
    - **status**: Optional status to update
    - **tags**: Optional tags to update
    - **notes**: Optional notes to update
    - **trial_title**: Optional trial title to update
    - **conditions**: Optional conditions to update
    - **background_scientific**: Optional background to update
    - **trial_rationale**: Optional rationale to update
    - **trial_constraints**: Optional constraints to update
    - **target_demographic**: Optional demographic to update
    - **primary_indication**: Optional indication to update
    - **study_phase**: Optional study phase to update
    - **study_type**: Optional study type to update
    - **intervention_model**: Optional intervention model to update
    - **primary_purpose**: Optional primary purpose to update
    - **study_design**: Optional study design to update
    """

    edit_data.site_selection_id = site_selection_id
    edit_data.org_id = user_context['active_org_id']

    return await edit_site_selection_handler(edit_data, db)


@site_selection_router.patch("/update/{site_selection_id}")
async def update_site_selection(
    site_selection_id: int,
    update_data: UpdateSiteSelectionForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update a site selection's tags, status, and/or notes
    
    - **org_id**: Organization ID
    - **site_selection_id**: Site Selection ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """
    # Set the org_id in the form if not already set
    update_data.site_selection_id = site_selection_id
    update_data.org_id = user_context['active_org_id']

    return await update_site_selection_handler(update_data, db)


# ------------------------------------------------
# Site Selection Team Management APIs
# ------------------------------------------------
@site_selection_router.get("/team/{site_selection_id}")
async def get_site_selection_team_members(
    site_selection_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Get team members for a site selection"""
    form = GetTeamMembersForm(site_selection_id=site_selection_id)
    return await get_team_members_handler(form, db)


@site_selection_router.post("/team/{site_selection_id}/add")
async def add_site_selection_team_members(
    site_selection_id: int,
    team_data: AddTeamMembersForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Add team members to a site selection"""
    # Override the site_selection_id from the URL path
    team_data.site_selection_id = site_selection_id
    team_data.user_id = user_context['user_id']
    team_data.org_id = user_context['active_org_id']

    return await add_team_members_handler(team_data, db)

@site_selection_router.put("/team/{site_selection_id}/update")
async def update_site_selection_team_members(
    site_selection_id: int,
    team_data: UpdateTeamMembersForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Update team members for a site selection"""
    # Override the site_selection_id from the URL path
    team_data.site_selection_id = site_selection_id
    team_data.user_id = user_context['user_id']
    team_data.org_id = user_context['active_org_id']

    return await update_team_members_handler(team_data, db)


@site_selection_router.put("/team/{site_selection_id}/delete")
async def delete_site_selection_team_members(
    site_selection_id: int,
    team_data: DeleteTeamMembersForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Remove team members from a site selection"""
    # Override the site_selection_id from the URL path
    team_data.site_selection_id = site_selection_id

    return await delete_team_members_handler(team_data, db)


@site_selection_router.delete("/team/{site_selection_id}/members/{user_id_to_delete}")
async def delete_single_site_selection_team_member(
    site_selection_id: int,
    user_id_to_delete: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """Remove a single team member from a site selection"""
    form = DeleteTeamMembersForm(
        site_selection_id=site_selection_id,
        user_ids=[user_id_to_delete]
    )
    
    return await delete_team_members_handler(form, db)


# ------------------------------------------------
# Site Selection Sites Management APIs
# ------------------------------------------------

@site_selection_router.post("/sites/add/{site_selection_id}")
async def add_site_to_site_selection(
    site_selection_id: int,
    add_data: AddSiteToSiteSelectionForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Add a site to a site selection

    - **org_id**: Organization ID
    - **site_selection_id**: Site Selection ID to add the site to
    - **site_id**: Site ID to add
    - **status**: Optional initial status for the site (default: active)
    - **tags**: Optional tags for the site
    - **notes**: Optional notes for the site
    """

    add_data.site_selection_id = site_selection_id
    add_data.org_id = user_context['active_org_id']
    add_data.user_id = user_context['user_id']

    return await add_site_selection_sites_handler(add_data, db)


@site_selection_router.get("/sites/list/{site_selection_id}")
async def get_site_selection_sites(
    site_selection_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    status: Optional[List[str]] = Query(None, description="Filter by site statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    city: Optional[str] = Query(None, description="Filter by city"),
    state: Optional[str] = Query(None, description="Filter by state"),
    country: Optional[str] = Query(None, description="Filter by country"),
    conditions: Optional[List[str]] = Query(None, description="Filter by medical conditions", alias="conditions[]"),
    sponsors: Optional[List[str]] = Query(None, description="Filter by sponsors", alias="sponsors[]"),
    facility_name: Optional[str] = Query(None, description="Filter by facility name"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """Get sites for a specific site selection with filtering and pagination"""
    form = SiteSelectionSitesListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        site_selection_id=site_selection_id,
        status=status,
        tags=tags,
        notes=notes,
        city=city,
        state=state,
        country=country,
        conditions=conditions,
        sponsors=sponsors,
        facility_name=facility_name,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir
        }
    )
    return await get_site_selection_sites_handler(form, db)


@site_selection_router.patch("/sites/update/{site_selection_id}/{site_selection_site_id}")
async def update_site_selection_site(
    site_selection_id: int,
    site_selection_site_id: int,
    update_data: UpdateSiteSelectionSiteForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update a site's tags, status, and/or notes

    - **org_id**: Organization ID
    - **site_selection_id**: Unique site selection ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """

    update_data.site_selection_id = site_selection_id
    update_data.site_selection_site_id = site_selection_site_id
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']

    return await update_site_selection_sites_handler(update_data, db)


@site_selection_router.delete("/delete/{site_selection_id}")
async def delete_sites_from_site_selection(
    site_selection_id: int,
    delete_data: DeleteSiteSelectionSitesForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Delete a site from a site selection
    
    - **org_id**: Organization ID
    - **site_selection_id**: Site Selection ID
    - **site_selection_site_ids**: Site Selection Site IDs to delete
    """

    delete_data.org_id = user_context['active_org_id']
    delete_data.user_id = user_context['user_id']
    delete_data.site_selection_id = site_selection_id

    return await delete_site_selection_sites_handler(delete_data, db)


@site_selection_router.get("/statistics/{site_selection_id}")
async def get_site_selection_statistics(
    site_selection_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get statistics for a specific site selection.
    """
    form = SiteSelectionStatisticsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        site_selection_id=site_selection_id
    )
    return await site_selection_statistics_handler(form, db)


# ------------------------------------------------
# Site Feasibility Management APIs
# ------------------------------------------------
@site_selection_router.post("/activity/add")
async def add_site_selection_activity(
    user_context: CurrentUserContext,
    db: DBSession,
    site_selection_site_id: int = Form(...),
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
    # Parse JSON fields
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
        
        # Build documents list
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
                    
                    documents.append(DocumentUploadInfo(
                        file=file,
                        description=description
                    ))
        
        # Validate document upload requirements
        if not parse_error and activity_type == "document_upload":
            if not documents or len(documents) == 0:
                parse_error = "At least one file is required when activity_type is 'document_upload'"
        
        # If there's a parse error, pass it to handler
        if parse_error:
            return await add_site_selection_activity_handler(
                form=None,
                db=db,
                error=parse_error
            )
        
        # Create form object
        activity_data = AddSiteSelectionActivityForm(
            site_selection_site_id=site_selection_site_id,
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
        
        return await add_site_selection_activity_handler(activity_data, db)
        
    except Exception as e:
        return await add_site_selection_activity_handler(
            form=None,
            db=db,
            error=f"Error processing request: {str(e)}"
        )


@site_selection_router.delete("/activity/delete/{site_selection_site_id}/{activity_id}")
async def delete_site_selection_activity(
    site_selection_site_id: int,
    activity_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Delete an activity from a site within a site selection

    - **org_id**: Organization ID
    - **user_id**: User ID performing the deletion
    - **site_selection_site_id**: Site Selection Site ID
    - **activity_id**: Activity ID to delete
    """
    delete_data = DeleteSiteSelectionActivityForm(
        site_selection_site_id=site_selection_site_id,
        activity_id=activity_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id']
    )

    return await delete_site_selection_activity_handler(delete_data, db)


@site_selection_router.get("/activity/list/{site_selection_site_id}")
async def list_site_selection_activities(
    site_selection_site_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    # Pagination parameters
    page: int = 0,
    page_size: int = 25,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    # Filter parameters
    activity_type: Optional[List[str]] = Query(None),  # No alias - frontend sends without brackets
    priority: Optional[List[str]] = Query(None),  # No alias - frontend sends without brackets
    tags: Optional[List[str]] = Query(None, alias="tags[]"),  # With alias - frontend uses brackets
    notes: Optional[str] = None
):
    """
    List all activities for a site within a site selection

    - **site_selection_site_id**: Site Selection Site ID
    - **page**: Page number (0-indexed)
    - **page_size**: Number of items per page
    - **sort_by**: Sort field (created_at, updated_at, priority)
    - **sort_dir**: Sort direction (asc, desc)
    - **activity_type**: Filter by activity types (repeated: ?activity_type=val1&activity_type=val2)
    - **priority**: Filter by priorities (repeated: ?priority=val1&priority=val2)
    - **tags[]**: Filter by tags (brackets: ?tags[]=val1&tags[]=val2)
    - **notes**: Search in notes field
    """
    from common.models.api_models import PaginationRequest
    
    form = GetSiteSelectionActivitiesForm(
        site_selection_site_id=site_selection_site_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        activity_type=activity_type,
        priority=priority,
        tags=tags,
        notes=notes,
        pagination=PaginationRequest(
            page=page,
            limit=page_size,
            sort_by=sort_by,
            sort_dir=sort_dir
        )
    )

    return await list_site_selection_activities_handler(form, db)


@site_selection_router.patch("/activity/update/{site_selection_site_id}/{activity_id}")
async def update_site_selection_activity(
    site_selection_site_id: int,
    activity_id: int,
    update_data: UpdateSiteSelectionActivityForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update an activity for a site within a site selection

    - **org_id**: Organization ID
    - **site_selection_site_id**: Site Selection Site ID
    - **activity_id**: Activity ID to update
    - **user_id**: User ID performing the update
    """
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    update_data.site_selection_site_id = site_selection_site_id
    update_data.activity_id = activity_id

    return await update_site_selection_activity_handler(update_data, db)

@site_selection_router.put("/activity/edit/{site_selection_site_id}/{activity_id}")
async def edit_site_selection_activity(
    site_selection_site_id: int,
    activity_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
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
    # Parse JSON fields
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
        
        # Build documents list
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
                    
                    from site_selection.site_feasibility.activity.handler_site_activity_edit import DocumentUploadInfo
                    documents.append(DocumentUploadInfo(
                        file=file,
                        description=description
                    ))
        
        # If there's a parse error, pass it to handler
        if parse_error:
            return await edit_site_selection_activity_handler(
                form=None,
                db=db,
                error=parse_error
            )
        
        # Create form object
        from site_selection.site_feasibility.activity.handler_site_activity_edit import EditSiteSelectionActivityForm
        activity_data = EditSiteSelectionActivityForm(
            site_selection_site_id=site_selection_site_id,
            activity_id=activity_id,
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
        
        return await edit_site_selection_activity_handler(activity_data, db)
        
    except Exception as e:
        return await edit_site_selection_activity_handler(
            form=None,
            db=db,
            error=f"Error processing request: {str(e)}"
        )


# ------------------------------------------------
# Site Feasibility Document Management APIs
# ------------------------------------------------
@site_selection_router.post("/documents/add")
async def add_site_selection_documents(
    user_context: CurrentUserContext,
    db: DBSession,
    site_selection_id: int = Form(...),
    documents: List[UploadFile] = File(...),
    titles: Optional[str] = Form(None),
    version_numbers: Optional[str] = Form(None),
    document_types: Optional[str] = Form(None),
    descriptions: Optional[str] = Form(None),
):
    """
    Add one or more documents to a site selection.

    - **site_selection_id**: ID of the site selection
    - **documents**: Files to upload (multiple allowed)
    - **titles**: JSON array or comma-separated list of titles
    - **version_numbers**: JSON array or comma-separated list of version numbers
    - **document_types**: JSON array or comma-separated list of document types
    - **descriptions**: JSON array or comma-separated list of descriptions
    """
    try:
        parse_error = None
        parsed_titles, parsed_versions, parsed_types, parsed_descriptions = [], [], [], []

        # Helper to parse either JSON array or comma-separated string
        def parse_field(field_str):
            if not field_str:
                return []
            try:
                data = json.loads(field_str)
                return data if isinstance(data, list) else [str(data)]
            except json.JSONDecodeError:
                return [x.strip() for x in field_str.split(",") if x.strip()]

        parsed_titles = parse_field(titles)
        parsed_versions = parse_field(version_numbers)
        parsed_types = parse_field(document_types)
        parsed_descriptions = parse_field(descriptions)

        if not documents or len(documents) == 0:
            parse_error = "At least one file is required"

        if not parse_error and any(len(lst) not in (0, len(documents)) for lst in [parsed_titles, parsed_versions, parsed_types]):
            parse_error = (
                "Each of titles, version_numbers, and document_types"
                "must match the number of uploaded documents."
            )

        if parse_error:
            return await add_site_selection_document_handler(form=None, db=db, error=parse_error)

        # Build document info list
        document_items = []
        for idx, file in enumerate(documents):
            title = parsed_titles[idx] if idx < len(parsed_titles) else file.filename
            version_number = float(parsed_versions[idx]) if idx < len(parsed_versions) else 1.0
            document_type = parsed_types[idx] if idx < len(parsed_types) else "general"
            description = parsed_descriptions[idx] if idx < len(parsed_descriptions) else None

            document_items.append(
                DocumentUploadInfo(
                    file=file,
                    title=title,
                    version_number=version_number,
                    document_type=document_type,
                    description=description,
                )
            )

        # Construct form object
        form_data = AddSiteSelectionDocumentsForm(
            site_selection_id=site_selection_id,
            user_id=user_context["user_id"],
            org_id=user_context["active_org_id"],
            documents=document_items,
        )

        return await add_site_selection_document_handler(form_data, db)

    except Exception as e:
        return await add_site_selection_document_handler(
            form=None,
            db=db,
            error=f"Error processing request: {str(e)}",
        )
    

@site_selection_router.delete("/document/delete/{site_selection_id}/{document_id}")
async def delete_site_selection_document(
    site_selection_id: int,
    document_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Delete a document from a site within a site selection

    - **org_id**: Organization ID
    - **user_id**: User ID performing the deletion
    - **site_selection_id**: Site Selection ID
    - **document_id**: Document ID to delete
    """
    delete_data = DeleteSiteSelectionDocumentForm(
        site_selection_id=site_selection_id,
        document_id=document_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id']
    )

    return await delete_site_selection_document_handler(delete_data, db)


@site_selection_router.get("/document/list/{site_selection_id}")
async def list_site_selection_documents(
    site_selection_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    # Pagination parameters
    page: int = 0,
    page_size: int = 25,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    # Filter parameters
    document_type: Optional[List[str]] = Query(None),  # No alias - frontend sends without brackets
    version_number: Optional[float] = Query(None),  # No alias - frontend sends without brackets
    search_query: Optional[str] = None
):
    """
    List all documents for a site within a site selection

    - **site_selection_id**: Site Selection ID
    - **page**: Page number (0-indexed)
    - **page_size**: Number of items per page
    - **sort_by**: Sort field (created_at, updated_at, priority)
    - **sort_dir**: Sort direction (asc, desc)
    - **document_type**: Filter by document types (repeated: ?document_type=val1&document_type=val2)
    - **version_number**: Filter by version numbers (repeated: ?version_number=val1&version_number=val2)
    - **search_query**: Search in document content
    """
    from common.models.api_models import PaginationRequest

    form = GetSiteSelectionDocumentsForm(
        site_selection_id=site_selection_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        document_type=document_type,
        version_number=version_number,
        search_query=search_query,
        pagination=PaginationRequest(
            page=page,
            limit=page_size,
            sort_by=sort_by,
            sort_dir=sort_dir
        )
    )

    return await list_site_selection_documents_handler(form, db)


@site_selection_router.put("/document/edit/{site_selection_id}/{document_id}")
async def edit_site_selection_document(
    site_selection_id: int,
    document_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    title: Optional[str] = Form(None),
    version_number: Optional[float] = Form(None),
    document_type: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    description: Optional[str] = Form(None)
):
    """
    Edit a document for a site within a site selection.

    - **site_selection_id**: Site Selection ID
    - **document_id**: Document ID to edit
    - **title**: Document title
    - **version_number**: Document version number
    - **document_type**: Document type
    - **file**: Document file
    - **description**: Document description
    """
    # Parse JSON fields
    parse_error = None
    
    try:
        if not parse_error and file:
            if not file.filename:
                parse_error = f"File has no filename"
        
        # If there's a parse error, pass it to handler
        if parse_error:
            return await edit_site_selection_document_handler(
                form=None,
                db=db,
                error=parse_error
            )
        
        activity_data = EditSiteSelectionDocumentForm(
            site_selection_id=site_selection_id,
            document_id=document_id,
            user_id=user_context['user_id'],
            org_id=user_context['active_org_id'],
            title=title,
            version_number=version_number,
            document_type=document_type,
            description=description,
            replace_file=file
        )

        return await edit_site_selection_document_handler(activity_data, db)

    except Exception as e:
        return await edit_site_selection_document_handler(
            form=None,
            db=db,
            error=f"Error processing request: {str(e)}"
        )
