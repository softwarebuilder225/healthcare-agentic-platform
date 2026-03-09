from typing     import Optional, List
import json
from fastapi    import APIRouter, Query, File, Form, UploadFile

from common.db.dependencies             import DBSession
from common.db.multi_db_dependencies    import WebsiteDB, PortalDB
from common.auth.dependencies           import CurrentUserContext

from site_selection.site_feasibility.activity.operations.handler_site_activity_add    import handler as add_site_selection_activity_handler, AddSiteSelectionActivityForm, DocumentUploadInfo as ActivityDocumentUploadInfo
from site_selection.site_feasibility.activity.operations.handler_site_activity_delete import handler as delete_site_selection_activity_handler, DeleteSiteSelectionActivityForm
from site_selection.site_feasibility.activity.operations.handler_site_activity_get    import handler as list_site_selection_activities_handler, GetSiteSelectionActivitiesForm
from site_selection.site_feasibility.activity.operations.handler_site_activity_update import handler as update_site_selection_activity_handler, UpdateSiteSelectionActivityForm
from site_selection.site_feasibility.activity.operations.handler_site_activity_edit   import handler as edit_site_selection_activity_handler, EditSiteSelectionActivityForm, DocumentUploadInfo as EditActivityDocumentUploadInfo

from site_selection.site_feasibility.activity.documents.handler_site_document_add     import handler as add_site_selection_document_handler, AddSiteSelectionDocumentsForm, DocumentUploadInfo as SiteDocumentUploadInfo
from site_selection.site_feasibility.activity.documents.handler_site_document_delete  import handler as delete_site_selection_document_handler, DeleteSiteSelectionDocumentForm
from site_selection.site_feasibility.activity.documents.handler_site_document_edit    import handler as edit_site_selection_document_handler, EditSiteSelectionDocumentForm
from site_selection.site_feasibility.activity.documents.handler_site_document_get     import handler as list_site_selection_documents_handler, GetSiteSelectionDocumentsForm

site_feasibility_activity_router = APIRouter()


def _is_kitsa_admin(user_context: dict) -> bool:
    """Return True when the caller is a Kitsa platform admin."""
    return (
        user_context.get("org_type") == "kitsa"
        and user_context.get("role") in ("admin", "superadmin")
    )


# ------------------------------------------------
# Site Feasibility Activity APIs
# ------------------------------------------------

@site_feasibility_activity_router.post("/activity/add")
async def add_site_selection_activity(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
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
):
    """
    Delete an activity from a site within a site selection

    - **site_selection_site_id**: Site Selection Site ID
    - **activity_id**: Activity ID to delete
    """
    delete_data = DeleteSiteSelectionActivityForm(
        site_selection_site_id=site_selection_site_id,
        activity_id=activity_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id']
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
    activity_type: Optional[List[str]] = Query(None),
    priority: Optional[List[str]] = Query(None),
    tags: Optional[List[str]] = Query(None, alias="tags[]"),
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
    from common.models.api_models import PaginationRequest
    
    form = GetSiteSelectionActivitiesForm(
        site_selection_site_id=site_selection_site_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        trial_id=trial_id,
        module_id=module_id,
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

    return await list_site_selection_activities_handler(form, db_t)


@site_feasibility_activity_router.patch("/activity/update/{site_selection_site_id}/{activity_id}")
async def update_site_selection_activity(
    site_selection_site_id: int,
    activity_id: int,
    update_data: UpdateSiteSelectionActivityForm,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Update an activity for a site within a site selection

    - **site_selection_site_id**: Site Selection Site ID
    - **activity_id**: Activity ID to update
    """
    update_data.org_id = user_context['active_org_id']
    update_data.user_id = user_context['user_id']
    update_data.site_selection_site_id = site_selection_site_id
    update_data.activity_id = activity_id

    return await update_site_selection_activity_handler(update_data, db_t)


@site_feasibility_activity_router.put("/activity/edit/{site_selection_site_id}/{activity_id}")
async def edit_site_selection_activity(
    site_selection_site_id: int,
    activity_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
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
# Site Feasibility Document Management APIs
# ------------------------------------------------

@site_feasibility_activity_router.post("/documents/add")
async def add_site_selection_documents(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Form(...),
    module_id: int = Form(...),
    documents: List[UploadFile] = File(...),
    titles: Optional[str] = Form(None),
    version_numbers: Optional[str] = Form(None),
    document_types: Optional[str] = Form(None),
    descriptions: Optional[str] = Form(None),
):
    """
    Add one or more documents to a site selection.

    - **trial_id**: Trial ID
    - **module_id**: Site Selection module ID
    - **documents**: Files to upload (multiple allowed)
    - **titles**: JSON array or comma-separated list of titles
    - **version_numbers**: JSON array or comma-separated list of version numbers
    - **document_types**: JSON array or comma-separated list of document types
    - **descriptions**: JSON array or comma-separated list of descriptions
    """
    try:
        parse_error = None
        parsed_titles, parsed_versions, parsed_types, parsed_descriptions = [], [], [], []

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
            return await add_site_selection_document_handler(form=None, db=db_t, error=parse_error)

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

        form_data = AddSiteSelectionDocumentsForm(
            trial_id=trial_id,
            module_id=module_id,
            user_id=user_context["user_id"],
            org_id=user_context["active_org_id"],
            documents=document_items,
        )

        return await add_site_selection_document_handler(form_data, db_t)

    except Exception as e:
        return await add_site_selection_document_handler(
            form=None,
            db=db_t,
            error=f"Error processing request: {str(e)}",
        )


@site_feasibility_activity_router.delete("/document/delete/{trial_id}/{module_id}/{document_id}")
async def delete_site_selection_document(
    trial_id: int,
    module_id: int,
    document_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Delete a document from a site selection.

    - **trial_id**: Trial ID
    - **module_id**: Site Selection module ID
    - **document_id**: Document ID to delete
    """
    delete_data = DeleteSiteSelectionDocumentForm(
        trial_id=trial_id,
        module_id=module_id,
        document_id=document_id,
        org_id=user_context['active_org_id'],
        user_id=user_context['user_id']
    )

    return await delete_site_selection_document_handler(delete_data, db_t)


@site_feasibility_activity_router.get("/document/list/{trial_id}/{module_id}")
async def list_site_selection_documents(
    trial_id: int,
    module_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    page: int = 0,
    page_size: int = 25,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    document_type: Optional[List[str]] = Query(None),
    version_number: Optional[float] = Query(None),
    search_query: Optional[str] = None
):
    """
    List all documents for a site selection.

    - **trial_id**: Trial ID
    - **module_id**: Site Selection module ID
    - **page**: Page number (0-indexed)
    - **page_size**: Number of items per page
    - **sort_by**: Sort field (created_at, updated_at, version_number, document_type, title)
    - **sort_dir**: Sort direction (asc, desc)
    - **document_type**: Filter by document types
    - **version_number**: Filter by specific version number
    - **search_query**: Search in title and description
    """
    from common.models.api_models import PaginationRequest

    form = GetSiteSelectionDocumentsForm(
        trial_id=trial_id,
        module_id=module_id,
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

    return await list_site_selection_documents_handler(form, db_t)


@site_feasibility_activity_router.put("/document/edit/{trial_id}/{module_id}/{document_id}")
async def edit_site_selection_document(
    trial_id: int,
    module_id: int,
    document_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    title: Optional[str] = Form(None),
    version_number: Optional[float] = Form(None),
    document_type: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    description: Optional[str] = Form(None)
):
    """
    Edit a document for a site selection.

    - **trial_id**: Trial ID
    - **module_id**: Site Selection module ID
    - **document_id**: Document ID to edit
    - **title**: Document title
    - **version_number**: Document version number
    - **document_type**: Document type
    - **file**: Replacement file (optional)
    - **description**: Document description
    """
    parse_error = None
    
    try:
        if file and not file.filename:
            parse_error = "File has no filename"
        
        if parse_error:
            return await edit_site_selection_document_handler(
                form=None,
                db=db_t,
                error=parse_error
            )
        
        activity_data = EditSiteSelectionDocumentForm(
            trial_id=trial_id,
            module_id=module_id,
            document_id=document_id,
            user_id=user_context['user_id'],
            org_id=user_context['active_org_id'],
            title=title,
            version_number=version_number,
            document_type=document_type,
            description=description,
            replace_file=file
        )

        return await edit_site_selection_document_handler(activity_data, db_t)

    except Exception as e:
        return await edit_site_selection_document_handler(
            form=None,
            db=db_t,
            error=f"Error processing request: {str(e)}"
        )
