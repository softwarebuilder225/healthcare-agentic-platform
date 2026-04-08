import json
from typing import Optional, List

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from fastapi import UploadFile, File, Form

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies import CurrentUserContext

from my_trials.data_hub.operations.handler_my_trials_data_hub_add import handler as add_data_hub_handler, AddDataHubItemForm
from my_trials.data_hub.operations.handler_my_trials_data_hub_list import handler as list_data_hub_handler, ListDataHubItemsForm
from my_trials.data_hub.operations.handler_my_trials_data_hub_edit import handler as edit_data_hub_handler, EditDataHubItemForm
from my_trials.data_hub.operations.handler_my_trials_data_hub_update import handler as update_data_hub_handler, UpdateDataHubItemForm
from my_trials.data_hub.operations.handler_my_trials_data_hub_delete import handler as delete_data_hub_handler, DeleteDataHubItemForm
from my_trials.data_hub.operations.handler_my_trials_data_hub_embedd import background_task as embed_bg_task, AddDataHubToKBForm


data_hub_router = APIRouter()


# ------------------------------------------------
# Data Hub APIs
# ------------------------------------------------

@data_hub_router.get("/list/{my_trials_id}")
async def list_data_hub_items(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    my_trials_id: int,
    category: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    file_type: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    tags: Optional[List[str]] = Query(None, alias="tags[]"),
    associated_deliverable_id: Optional[int] = Query(None),
    page: int = Query(0),
    limit: int = Query(25),
):
    form = ListDataHubItemsForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        my_trials_id=my_trials_id,
        category=category,
        source=source,
        file_type=file_type,
        search=search,
        tags=tags,
        associated_deliverable_id=associated_deliverable_id,
        pagination={"page": page, "limit": limit},
    )
    return await list_data_hub_handler(form, db_t)


@data_hub_router.put("/update/{id}")
async def update_data_hub_item(
    id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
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
    return await update_data_hub_handler(form, db_t)


@data_hub_router.post("/add/{my_trials_id}")
async def add_data_hub_item(
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    my_trials_id: int = int,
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
    return await add_data_hub_handler(form, db_t)


@data_hub_router.patch("/edit/{id}")
async def edit_data_hub_item(
    id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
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
    return await edit_data_hub_handler(form, db_t)


@data_hub_router.post("/embed", status_code=202)
async def embed_data_hub_items(
    background_tasks: BackgroundTasks,
    user_context    : CurrentUserContext,
    data_hub_ids    : List[int] = Query(..., description="List of MyTrialDataHub IDs to embed"),
    trial_id        : int = Query(..., description="Trial ID"),
    module_id       : Optional[int] = Query(None, description="Module ID"),
    deliverable_id  : Optional[int] = Query(None),
    section_id      : Optional[int] = Query(None),
):
    """
    Queue Data Hub items for content extraction and embedding (returns 202 immediately).

    Generates embeddings in MyTrialDataHubEmbedding and populates MyTrialDataHub.content.
    Skips items whose embeddings are already up to date.
    """
    form = AddDataHubToKBForm(
        data_hub_ids=data_hub_ids,
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        user_id=user_context['user_id'],
    )
    background_tasks.add_task(embed_bg_task, form)
    return {
        "status": "queued",
        "message": f"Queued {len(data_hub_ids)} item(s) for embedding",
        "data_hub_ids": data_hub_ids,
    }


@data_hub_router.delete("/delete/{id}")
async def delete_data_hub_item(
    id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    form = DeleteDataHubItemForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        id=id,
    )
    return await delete_data_hub_handler(form, db_t)
