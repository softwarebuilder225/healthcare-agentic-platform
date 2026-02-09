from typing     import Optional, List
import json
from fastapi    import APIRouter, Query, File, Form, UploadFile

from common.db.dependencies     import DBSession
from common.auth.dependencies   import CurrentUserContext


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
from site_selection.my_site_selection_sites.handler_sites_search                        import handler as search_sites_handler, SearchSitesForm

from site_selection.site_feasibility.activity.handler_site_activity_add                 import handler as add_site_selection_activity_handler, AddSiteSelectionActivityForm, DocumentUploadInfo as ActivityDocumentUploadInfo
from site_selection.site_feasibility.activity.handler_site_activity_delete              import handler as delete_site_selection_activity_handler, DeleteSiteSelectionActivityForm
from site_selection.site_feasibility.activity.handler_site_activity_get                 import handler as list_site_selection_activities_handler, GetSiteSelectionActivitiesForm
from site_selection.site_feasibility.activity.handler_site_activity_update              import handler as update_site_selection_activity_handler, UpdateSiteSelectionActivityForm
from site_selection.site_feasibility.activity.handler_site_activity_edit                import handler as edit_site_selection_activity_handler, EditSiteSelectionActivityForm, DocumentUploadInfo as EditActivityDocumentUploadInfo

from site_selection.site_feasibility.documents.handler_site_document_add                import handler as add_site_selection_document_handler, AddSiteSelectionDocumentsForm, DocumentUploadInfo as SiteDocumentUploadInfo
from site_selection.site_feasibility.documents.handler_site_document_delete             import handler as delete_site_selection_document_handler, DeleteSiteSelectionDocumentForm
from site_selection.site_feasibility.documents.handler_site_document_edit               import handler as edit_site_selection_document_handler, EditSiteSelectionDocumentForm
from site_selection.site_feasibility.documents.handler_site_document_get                import handler as list_site_selection_documents_handler, GetSiteSelectionDocumentsForm

from site_selection.site_feasibility.my_team_members.handler_my_site_team_member_add          import handler as add_my_site_team_member_handler, AddMySiteTeamMemberForm
from site_selection.site_feasibility.my_team_members.handler_my_site_team_member_get          import handler as get_my_site_team_members_handler, GetMySiteTeamMembersForm
from site_selection.site_feasibility.my_team_members.handler_my_site_team_member_detail       import handler as get_my_site_team_member_detail_handler, GetMySiteTeamMemberDetailForm
from site_selection.site_feasibility.my_team_members.handler_my_site_team_member_update       import handler as update_my_site_team_member_handler, UpdateMySiteTeamMemberForm
from site_selection.site_feasibility.my_team_members.handler_my_site_team_member_edit         import handler as edit_my_site_team_member_handler, EditMySiteTeamMemberForm
from site_selection.site_feasibility.my_team_members.handler_my_site_team_member_delete       import handler as delete_my_site_team_member_handler, DeleteMySiteTeamMemberForm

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
    AddFeasibilityFormSentRequest,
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
    - **trial_info**: Optional trial information to update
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

@site_selection_router.get("/sites/search")
async def search_sites(
    user_context: CurrentUserContext,
    db: DBSession,
    site_name: Optional[str] = Query(None, description="Filter by site name"),
    kitsa_id: Optional[str] = Query(None, description="Filter by Kitsa ID"),
    profile_id: Optional[str] = Query(None, description="Filter by Profile ID"),
    city: Optional[str] = Query(None, description="Filter by city"),
    state: Optional[str] = Query(None, description="Filter by state"),
    country: Optional[str] = Query(None, description="Filter by country"),
    zip: Optional[str] = Query(None, description="Filter by zip code"),
    is_verified: Optional[bool] = Query(None, description="Filter by verification status"),
    is_ehr_connected: Optional[bool] = Query(None, description="Filter by EHR connection status"),
    is_parent: Optional[bool] = Query(None, description="Filter by parent status"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(100, description="Max number of results"),
    sort_by: str = Query("site_name", description="Sort field"),
    sort_dir: str = Query("asc", description="Sort direction (asc/desc)")
):
    """Search for sites with filtering and pagination"""
    form = SearchSitesForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        site_name=site_name,
        kitsa_id=kitsa_id,
        profile_id=profile_id,
        city=city,
        state=state,
        country=country,
        zip=zip,
        is_verified=is_verified,
        is_ehr_connected=is_ehr_connected,
        is_parent=is_parent,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir
        }
    )
    return await search_sites_handler(form, db)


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


@site_selection_router.post("/delete/{site_selection_id}")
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
                    
                    documents.append(ActivityDocumentUploadInfo(
                        file=file,
                        description=description
                    ))
        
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
                    
                    documents.append(EditActivityDocumentUploadInfo(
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
# Feasibility Form Question Bank APIs
# ------------------------------------------------

@site_selection_router.get("/feasibility/form/questions/list")
async def list_feasibility_form_questions(
    user_context: CurrentUserContext,
    db: DBSession,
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
    return await get_feasibility_form_questions_handler(form, db)


@site_selection_router.post("/feasibility/form/questions/add")
async def add_feasibility_form_question(
    question_data: AddFeasibilityFormQuestionForm,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Add a new question to the global feasibility form question bank."""
    question_data.user_id = user_context["user_id"]
    question_data.org_id = user_context.get("active_org_id")
    return await add_feasibility_form_question_handler(question_data, db)


@site_selection_router.patch("/feasibility/form/questions/update/{question_id}")
async def update_feasibility_form_question(
    question_id: str,
    question_data: UpdateFeasibilityFormQuestionForm,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Partially update a question in the global feasibility form question bank."""
    question_data.question_id = question_id
    question_data.user_id = user_context["user_id"]
    question_data.org_id = user_context.get("active_org_id")
    return await update_feasibility_form_question_handler(question_data, db)


# ------------------------------------------------
# Feasibility Form (Org) APIs
# ------------------------------------------------

@site_selection_router.get("/feasibility/form/org/list")
async def list_feasibility_form_org(
    user_context: CurrentUserContext,
    db: DBSession,
    site_selection_id: Optional[int] = Query(None, description="Filter by site selection id"),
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
    return await list_feasibility_form_org_handler(form, db)


@site_selection_router.get("/feasibility/form/org/get/{form_uq_id}")
async def get_feasibility_form_org(
    form_uq_id: str,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Get a single feasibility form for the active organization."""
    form = GetFeasibilityFormOrgForm(
        form_uq_id=form_uq_id,
        user_id=user_context["user_id"],
    )
    return await get_feasibility_form_org_handler(form, db)

@site_selection_router.post("/feasibility/form/org/add")
async def add_feasibility_form_org(
    form_data: AddFeasibilityFormOrgRequest,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Create a feasibility form for the active organization."""
    validated_form = AddFeasibilityFormOrgForm(
        **form_data.model_dump(),
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await add_feasibility_form_org_handler(validated_form, db)


@site_selection_router.patch("/feasibility/form/org/update/{form_uq_id}")
async def update_feasibility_form_org(
    form_uq_id: str,
    form_data: UpdateFeasibilityFormOrgRequest,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Partially update a feasibility form for the active organization."""
    validated_form = UpdateFeasibilityFormOrgForm(
        **form_data.model_dump(exclude_unset=True),
        form_uq_id=form_uq_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await update_feasibility_form_org_handler(validated_form, db)


@site_selection_router.put("/feasibility/form/org/edit/{form_uq_id}")
async def edit_feasibility_form_org(
    form_uq_id: str,
    form_data: EditFeasibilityFormOrgRequest,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Edit a feasibility form for the active organization."""
    validated_form = EditFeasibilityFormOrgForm(
        **form_data.model_dump(exclude_unset=True),
        form_uq_id=form_uq_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await edit_feasibility_form_org_handler(validated_form, db)


@site_selection_router.delete("/feasibility/form/org/delete/{form_uq_id}")
async def delete_feasibility_form_org(
    form_uq_id: str,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Delete a feasibility form for the active organization."""
    form = DeleteFeasibilityFormOrgForm(
        form_uq_id=form_uq_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await delete_feasibility_form_org_handler(form, db)


@site_selection_router.post("/feasibility/form/org/publish/{form_uq_id}")
async def publish_feasibility_form_org(
    form_uq_id: str,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Publish a feasibility form for the active organization (sets status to active)."""
    form = PublishFeasibilityFormOrgForm(
        form_uq_id=form_uq_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await publish_feasibility_form_org_handler(form, db)


# ------------------------------------------------
# Feasibility Form (Sent) APIs
# ------------------------------------------------


@site_selection_router.get("/feasibility/form/sent/list")
async def list_feasibility_form_sent(
    user_context: CurrentUserContext,
    db: DBSession,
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
    return await list_feasibility_form_sent_handler(form, db)


@site_selection_router.post("/feasibility/form/sent/add")
async def add_feasibility_form_sent(
    form_data: AddFeasibilityFormSentRequest,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Send a feasibility form from the active org to another org."""
    validated_form = AddFeasibilityFormSentForm(
        **form_data.model_dump(),
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await add_feasibility_form_sent_handler(validated_form, db)


@site_selection_router.patch("/feasibility/form/sent/update/{sent_id}")
async def update_feasibility_form_sent(
    sent_id: int,
    form_data: UpdateFeasibilityFormSentRequest,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Partially update a feasibility sent record for the active organization."""
    validated_form = UpdateFeasibilityFormSentForm(
        **form_data.model_dump(exclude_unset=True),
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await update_feasibility_form_sent_handler(validated_form, db)


@site_selection_router.put("/feasibility/form/sent/edit/{sent_id}")
async def edit_feasibility_form_sent(
    sent_id: int,
    form_data: EditFeasibilityFormSentRequest,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Edit a feasibility sent record for the active organization."""
    validated_form = EditFeasibilityFormSentForm(
        **form_data.model_dump(exclude_unset=True),
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await edit_feasibility_form_sent_handler(validated_form, db)


@site_selection_router.delete("/feasibility/form/sent/delete/{sent_id}")
async def delete_feasibility_form_sent(
    sent_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Delete a feasibility sent record (sender org only)."""
    form = DeleteFeasibilityFormSentForm(
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await delete_feasibility_form_sent_handler(form, db)


# ------------------------------------------------
# Feasibility Form Responses APIs
# ------------------------------------------------


@site_selection_router.get("/feasibility/form/response/get/{sent_id}")
async def get_feasibility_form_response(
    sent_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    include_questions: bool = Query(False, description="Include question metadata"),
):
    """Get all responses for a sent feasibility form."""
    form = GetFeasibilityFormResponseForm(
        sent_id=sent_id,
        include_questions=include_questions,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await get_feasibility_form_response_handler(form, db)


@site_selection_router.post("/feasibility/form/response/add")
async def add_feasibility_form_response(
    payload: AddFeasibilityFormResponseRequest,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Bulk save (upsert) responses for a sent feasibility form (typically on Submit)."""
    validated_form = AddFeasibilityFormResponseForm(
        **payload.model_dump(),
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await add_feasibility_form_response_handler(validated_form, db)


@site_selection_router.patch("/feasibility/form/response/update/{sent_id}")
async def update_feasibility_form_response(
    sent_id: int,
    payload: UpdateFeasibilityFormResponseRequest,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Bulk PATCH upsert for a subset of responses."""
    validated_form = UpdateFeasibilityFormResponseForm(
        **payload.model_dump(exclude_unset=True),
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await update_feasibility_form_response_handler(validated_form, db)


@site_selection_router.put("/feasibility/form/response/edit/{sent_id}")
async def edit_feasibility_form_response(
    sent_id: int,
    payload: EditFeasibilityFormResponseRequest,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Replace all responses for a sent feasibility form."""
    validated_form = EditFeasibilityFormResponseForm(
        **payload.model_dump(exclude_unset=True),
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await edit_feasibility_form_response_handler(validated_form, db)


@site_selection_router.delete("/feasibility/form/response/delete/{sent_id}")
async def delete_feasibility_form_response(
    sent_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
):
    """Delete all responses for a sent feasibility form (response org only)."""
    form = DeleteFeasibilityFormResponseForm(
        sent_id=sent_id,
        user_id=user_context["user_id"],
        org_id=user_context.get("active_org_id"),
    )
    return await delete_feasibility_form_response_handler(form, db)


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
                SiteDocumentUploadInfo(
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


# ------------------------------------------------
# My Site Team Member Management APIs
# ------------------------------------------------

@site_selection_router.post("/my-site-team-member/add")
async def add_my_site_team_member(
    user_context: CurrentUserContext,
    db: DBSession,
    site_id: int = Form(...),
    first_name: str = Form(...),
    last_name: str = Form(...),
    role: str = Form(...),
    middle_name: Optional[str] = Form(None),
    title: Optional[str] = Form(None),
    email: Optional[str] = Form(None),
    phone: Optional[str] = Form(None),
    mobile_phone: Optional[str] = Form(None),
    department: Optional[str] = Form(None),
    job_title: Optional[str] = Form(None),
    is_active: Optional[bool] = Form(True),
    credentials: Optional[str] = Form(None),
    qualifications: Optional[str] = Form(None),
    social_profiles: Optional[str] = Form(None),
    cv_info: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    external_references: Optional[str] = Form(None),
    cv_file: Optional[UploadFile] = File(None)
):
    """
    Add a team member to a site
    
    - **site_id**   : Site ID
    - **first_name**: First name (required)
    - **last_name** : Last name (required)
    - **role**      : Role at the site (required)
    - **cv_file**   : Optional CV file upload
    """
    parse_error = None
    
    try:
        # Parse JSON fields
        parsed_credentials = None
        parsed_qualifications = None
        parsed_social_profiles = None
        parsed_cv_info = None
        parsed_tags = None
        parsed_external_references = None
        
        if credentials:
            try:
                parsed_credentials = json.loads(credentials)
                if not isinstance(parsed_credentials, list):
                    parse_error = "Credentials must be a JSON array"
            except json.JSONDecodeError:
                parse_error = f"Invalid JSON in credentials: {credentials}"
        
        if not parse_error and qualifications:
            try:
                parsed_qualifications = json.loads(qualifications)
                if not isinstance(parsed_qualifications, dict):
                    parse_error = "Qualifications must be a JSON object"
            except json.JSONDecodeError:
                parse_error = f"Invalid JSON in qualifications: {qualifications}"
        
        if not parse_error and social_profiles:
            try:
                parsed_social_profiles = json.loads(social_profiles)
                if not isinstance(parsed_social_profiles, dict):
                    parse_error = "Social profiles must be a JSON object"
            except json.JSONDecodeError:
                parse_error = f"Invalid JSON in social_profiles: {social_profiles}"
        
        if not parse_error and cv_info:
            try:
                parsed_cv_info = json.loads(cv_info)
                if not isinstance(parsed_cv_info, list):
                    parse_error = "CV info must be a JSON array"
            except json.JSONDecodeError:
                parse_error = f"Invalid JSON in cv_info: {cv_info}"
        
        if not parse_error and tags:
            try:
                parsed_tags = json.loads(tags)
                if not isinstance(parsed_tags, list):
                    parse_error = "Tags must be a JSON array"
            except json.JSONDecodeError:
                # Try comma-separated
                parsed_tags = [t.strip() for t in tags.split(',')]
        
        if not parse_error and external_references:
            try:
                parsed_external_references = json.loads(external_references)
                if not isinstance(parsed_external_references, dict):
                    parse_error = "External references must be a JSON object"
            except json.JSONDecodeError:
                parse_error = f"Invalid JSON in external_references: {external_references}"
        
        if parse_error:
            return await add_my_site_team_member_handler(
                form=None,
                db=db,
                error=parse_error
            )
        
        form = AddMySiteTeamMemberForm(
            site_id=site_id,
            org_id=user_context['active_org_id'],
            user_id=user_context['user_id'],
            first_name=first_name,
            last_name=last_name,
            middle_name=middle_name,
            title=title,
            email=email,
            phone=phone,
            mobile_phone=mobile_phone,
            department=department,
            role=role,
            job_title=job_title,
            is_active=is_active,
            credentials=parsed_credentials,
            qualifications=parsed_qualifications,
            social_profiles=parsed_social_profiles,
            cv_info=parsed_cv_info,
            tags=parsed_tags,
            notes=notes,
            external_references=parsed_external_references,
            cv_file=cv_file
        )
        
        return await add_my_site_team_member_handler(form, db)
        
    except Exception as e:
        parse_error = f"Error parsing request: {str(e)}"
        return await add_my_site_team_member_handler(
            form=None,
            db=db,
            error=parse_error
        )


@site_selection_router.get("/my-site-team-member/list/{site_id}")
async def list_my_site_team_members(
    site_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    # Pagination parameters
    page: int = 0,
    page_size: int = 25,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    # Filter parameters
    role: Optional[List[str]] = Query(None),
    department: Optional[List[str]] = Query(None),
    is_active: Optional[bool] = Query(None),
    tags: Optional[List[str]] = Query(None, alias="tags[]"),
    search_name: Optional[str] = None,
    search_email: Optional[str] = None,
    credentials: Optional[List[str]] = Query(None)
):
    """
    List all team members for a site
    
    - **site_id**       : Site ID
    - **page**          : Page number (0-indexed)
    - **page_size**     : Number of items per page
    - **sort_by**       : Sort field (created_at, updated_at, last_name, first_name)
    - **sort_dir**      : Sort direction (asc, desc)
    - **role**          : Filter by roles
    - **department**    : Filter by departments
    - **is_active**     : Filter by active status
    - **tags[]**        : Filter by tags
    - **search_name**   : Search in name fields
    - **search_email**  : Search in email field
    - **credentials**   : Filter by credentials
    """
    from common.models.api_models import PaginationRequest

    form = GetMySiteTeamMembersForm(
        site_id=site_id,
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        role=role,
        department=department,
        is_active=is_active,
        tags=tags,
        search_name=search_name,
        search_email=search_email,
        credentials=credentials,
        pagination=PaginationRequest(
            page=page,
            limit=page_size,
            sort_by=sort_by,
            sort_dir=sort_dir
        )
    )
    
    return await get_my_site_team_members_handler(form, db)


@site_selection_router.get("/my-site-team-member/detail/{site_id}/{team_member_id}")
async def get_my_site_team_member_detail(
    site_id: int,
    team_member_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get detailed information about a specific team member
    
    - **site_id**       : Site ID
    - **team_member_id**: Team Member ID
    """
    form = GetMySiteTeamMemberDetailForm(
        site_id=site_id,
        team_member_id=team_member_id,
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id']
    )
    
    return await get_my_site_team_member_detail_handler(form, db)


@site_selection_router.patch("/my-site-team-member/update/{site_id}/{team_member_id}")
async def update_my_site_team_member(
    site_id: int,
    team_member_id: int,
    update_data: UpdateMySiteTeamMemberForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update a team member's status, tags, and/or notes (partial update)
    
    - **site_id**       : Site ID
    - **team_member_id**: Team Member ID
    - **is_active**     : Update active status
    - **tags**          : Update tags
    - **notes**         : Update notes
    """
    update_data.site_id = site_id
    update_data.team_member_id = team_member_id
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    
    return await update_my_site_team_member_handler(update_data, db)


@site_selection_router.put("/my-site-team-member/edit/{site_id}/{team_member_id}")
async def edit_my_site_team_member(
    site_id: int,
    team_member_id: int,
    user_context: CurrentUserContext,
    db: DBSession,
    first_name: Optional[str] = Form(None),
    last_name: Optional[str] = Form(None),
    middle_name: Optional[str] = Form(None),
    title: Optional[str] = Form(None),
    email: Optional[str] = Form(None),
    phone: Optional[str] = Form(None),
    mobile_phone: Optional[str] = Form(None),
    department: Optional[str] = Form(None),
    role: Optional[str] = Form(None),
    job_title: Optional[str] = Form(None),
    is_active: Optional[bool] = Form(None),
    credentials: Optional[str] = Form(None),
    qualifications: Optional[str] = Form(None),
    social_profiles: Optional[str] = Form(None),
    cv_info: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    external_references: Optional[str] = Form(None),
    cv_file: Optional[UploadFile] = File(None),
    delete_cv: Optional[bool] = Form(False)
):
    """
    Edit a team member with comprehensive updates
    
    - **site_id**       : Site ID
    - **team_member_id**: Team Member ID
    - **cv_file**       : Optional new CV file to upload
    - **delete_cv**     : Set to true to delete existing CV
    """
    parse_error = None
    
    try:
        # Parse JSON fields
        parsed_credentials = None
        parsed_qualifications = None
        parsed_social_profiles = None
        parsed_cv_info = None
        parsed_tags = None
        parsed_external_references = None
        
        if credentials:
            try:
                parsed_credentials = json.loads(credentials)
                if not isinstance(parsed_credentials, list):
                    parse_error = "Credentials must be a JSON array"
            except json.JSONDecodeError:
                parse_error = f"Invalid JSON in credentials: {credentials}"
        
        if not parse_error and qualifications:
            try:
                parsed_qualifications = json.loads(qualifications)
                if not isinstance(parsed_qualifications, dict):
                    parse_error = "Qualifications must be a JSON object"
            except json.JSONDecodeError:
                parse_error = f"Invalid JSON in qualifications: {qualifications}"
        
        if not parse_error and social_profiles:
            try:
                parsed_social_profiles = json.loads(social_profiles)
                if not isinstance(parsed_social_profiles, dict):
                    parse_error = "Social profiles must be a JSON object"
            except json.JSONDecodeError:
                parse_error = f"Invalid JSON in social_profiles: {social_profiles}"
        
        if not parse_error and cv_info:
            try:
                parsed_cv_info = json.loads(cv_info)
                if not isinstance(parsed_cv_info, list):
                    parse_error = "CV info must be a JSON array"
            except json.JSONDecodeError:
                parse_error = f"Invalid JSON in cv_info: {cv_info}"
        
        if not parse_error and tags:
            try:
                parsed_tags = json.loads(tags)
                if not isinstance(parsed_tags, list):
                    parse_error = "Tags must be a JSON array"
            except json.JSONDecodeError:
                # Try comma-separated
                parsed_tags = [t.strip() for t in tags.split(',')]
        
        if not parse_error and external_references:
            try:
                parsed_external_references = json.loads(external_references)
                if not isinstance(parsed_external_references, dict):
                    parse_error = "External references must be a JSON object"
            except json.JSONDecodeError:
                parse_error = f"Invalid JSON in external_references: {external_references}"
        
        if parse_error:
            return await edit_my_site_team_member_handler(
                form=None,
                db=db,
                error=parse_error
            )
        
        form = EditMySiteTeamMemberForm(
            site_id=site_id,
            team_member_id=team_member_id,
            org_id=user_context['active_org_id'],
            user_id=user_context['user_id'],
            first_name=first_name,
            last_name=last_name,
            middle_name=middle_name,
            title=title,
            email=email,
            phone=phone,
            mobile_phone=mobile_phone,
            department=department,
            role=role,
            job_title=job_title,
            is_active=is_active,
            credentials=parsed_credentials,
            qualifications=parsed_qualifications,
            social_profiles=parsed_social_profiles,
            cv_info=parsed_cv_info,
            tags=parsed_tags,
            notes=notes,
            external_references=parsed_external_references,
            cv_file=cv_file,
            delete_cv=delete_cv
        )
        
        return await edit_my_site_team_member_handler(form, db)
        
    except Exception as e:
        parse_error = f"Error parsing request: {str(e)}"
        return await edit_my_site_team_member_handler(
            form=None,
            db=db,
            error=parse_error
        )


@site_selection_router.delete("/my-site-team-member/delete/{site_id}")
async def delete_my_site_team_members(
    site_id: int,
    delete_data: DeleteMySiteTeamMemberForm,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Delete team member(s) from a site
    
    - **site_id**           : Site ID
    - **team_member_ids**   : List of Team Member IDs to delete
    """
    delete_data.site_id = site_id
    delete_data.org_id = user_context['active_org_id']
    delete_data.user_id = user_context['user_id']
    
    return await delete_my_site_team_member_handler(delete_data, db)


@site_selection_router.delete("/my-site-team-member/delete/{site_id}/{team_member_id}")
async def delete_single_my_site_team_member(
    site_id: int,
    team_member_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Delete a single team member from a site
    
    - **site_id**       : Site ID
    - **team_member_id**: Team Member ID to delete
    """
    form = DeleteMySiteTeamMemberForm(
        site_id=site_id,
        team_member_ids=[team_member_id],
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id']
    )
    
    return await delete_my_site_team_member_handler(form, db)
