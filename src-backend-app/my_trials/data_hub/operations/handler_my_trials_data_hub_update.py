import logging
from typing import Optional, List
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from common.utils.utils_documents import upload_document_to_s3, delete_s3_objects

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub, MyTrialDataHubAssociations
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)
from common.utils.config_settings import get_settings


class UpdateDataHubItemForm(BaseModel):
    user_id: int
    org_id: int
    id: int
    content: Optional[str] = None
    summary: Optional[str] = None
    title: Optional[str] = None
    file_name: Optional[str] = None
    file_type: Optional[str] = None
    file_size_bytes: Optional[int] = None
    category: Optional[str] = None
    source: Optional[str] = None
    additional_metadata: Optional[dict] = None
    notes: Optional[str] = None
    tags: Optional[List[str]] = None
    associated_deliverable_ids: Optional[List[int]] = None
    # Optional file replacement bytes and mime type
    file_bytes: Optional[bytes] = None
    mime_type: Optional[str] = None


async def handler(form: UpdateDataHubItemForm, db: DBSession):
    try:
        settings = get_settings()
        q = select(MyTrialDataHub).where(MyTrialDataHub.id == form.id)

        # Retry once for transient stale/dropped pooled connections.
        item = None
        for attempt in range(2):
            try:
                item = (await db.execute(q)).scalar_one_or_none()
                break
            except DBAPIError as db_err:
                err_text = str(db_err).lower()
                is_transient_conn_drop = (
                    "connectiondoesnotexisterror" in err_text
                    or "connection was closed in the middle of operation" in err_text
                )
                if attempt == 0 and is_transient_conn_drop:
                    logger.warning("Transient DB connection drop while fetching data hub item; retrying once")
                    try:
                        await db.rollback()
                    except Exception:
                        pass
                    continue
                raise

        if not item:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Data hub item not found",
                data=None
            )

        # Keep track of original S3 key before any changes
        original_s3_url = item.s3_url

        # Update provided fields
        for field in [
                "content", "summary", "title", "file_name", "file_type",
                "file_size_bytes", "category", "source", "additional_metadata"
        ]:
            val = getattr(form, field)
            if val is not None:
                # Normalize file_type to respect DB constraint (VARCHAR(50))
                if field == "file_type" and isinstance(val, str):
                    # Preserve original MIME type in metadata when applicable
                    if '/' in val:
                        metadata = dict(item.additional_metadata or {})
                        metadata["mime_type"] = val
                        item.additional_metadata = metadata
                    if len(val) > 50:
                        if form.file_name and '.' in form.file_name:
                            val = form.file_name.split('.')[-1][:50].lower()
                        else:
                            val = val[:50]
                setattr(item, field, val)

        # If file_name is updated, regenerate s3_url keeping the existing prefix
        if form.file_name is not None and item.s3_url:
            try:
                parts = item.s3_url.split('/')
                if len(parts) >= 1:
                    parts[-1] = form.file_name
                    item.s3_url = '/'.join(parts)
            except Exception:
                pass

        # If file_bytes provided, validate and upload new file to S3 using current s3_url key
        if form.file_bytes is not None and item.s3_url:
            # Validate non-empty and max size
            try:
                file_len = len(form.file_bytes or b"")
            except Exception:
                file_len = 0
            if file_len == 0:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Provided file content is empty",
                    data=None
                )
            if file_len > settings.DOCUMENT_MAX_FILE_SIZE:
                max_mb = settings.DOCUMENT_MAX_FILE_SIZE / (1024 * 1024)
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"File exceeds {max_mb:.1f}MB limit",
                    data=None
                )

            content_type = (form.mime_type or form.file_type or "application/octet-stream")

            # Delete the original file from S3 before uploading the new one
            try:
                if original_s3_url:
                    delete_s3_objects([original_s3_url])
            except Exception as _del_err:
                # Log and continue; deletion failure should not prevent update attempt
                logger.warning(f"Failed to delete original S3 object '{original_s3_url}': {_del_err}")

            upload_ok = upload_document_to_s3(
                file_data=form.file_bytes,
                key=item.s3_url,
                content_type=content_type
            )
            if not upload_ok:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Failed to upload updated file to storage",
                    data=None
                )
            # Update file size if not provided
            if form.file_size_bytes is None:
                try:
                    item.file_size_bytes = len(form.file_bytes)
                except Exception:
                    pass
            # Update mime metadata and normalized file_type
            if content_type and '/' in content_type:
                metadata = dict(item.additional_metadata or {})
                metadata["mime_type"] = content_type
                item.additional_metadata = metadata
            # Ensure DB file_type constraint
            if content_type and len(content_type) > 50:
                if item.file_name and '.' in item.file_name:
                    item.file_type = item.file_name.split('.')[-1][:50].lower()
                else:
                    item.file_type = content_type[:50]
            else:
                item.file_type = content_type

        # Update notes and tags directly on model columns
        if form.notes is not None:
            item.notes = form.notes
        if form.tags is not None:
            item.tags = list(set(form.tags))

        # Update associated deliverables if provided (sync to provided set)
        if form.associated_deliverable_ids is not None:
            # Current associations
            existing_q = select(MyTrialDataHubAssociations).where(
                MyTrialDataHubAssociations.data_hub_id == item.id
            )
            existing = (await db.execute(existing_q)).scalars().all()
            current_ids = {a.deliverable_id for a in existing}

            target_ids = set(form.associated_deliverable_ids or [])

            # Validate target ids belong to MyTrialDeliverable
            if target_ids:
                deliverables_q = select(MyTrialDeliverable).where(
                    MyTrialDeliverable.id.in_(list(target_ids))
                )
                deliverables = (await db.execute(deliverables_q)).scalars().all()
                valid_ids = {d.id for d in deliverables}
                # Only keep valid ids
                target_ids = target_ids & valid_ids

            # Delete associations not in target
            to_delete = current_ids - target_ids
            if to_delete:
                for a in existing:
                    if a.deliverable_id in to_delete:
                        await db.delete(a)

            # Add missing associations
            to_add = target_ids - current_ids
            for d_id in to_add:
                db.add(MyTrialDataHubAssociations(
                    data_hub_id=item.id,
                    deliverable_id=d_id
                ))

        await db.commit()
        await db.refresh(item)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Data hub item updated",
            data={
                "id": item.id,
                "org_id": form.org_id,
                "title": item.title,
                "file_name": item.file_name,
                "file_type": item.file_type,
                "file_size_bytes": item.file_size_bytes,
                "category": item.category,
                "source": item.source,
                "s3_url": item.s3_url,
                "notes": item.notes,
                "tags": item.tags or [],
            }
        )
    except Exception as e:
        logger.error(f"Error updating data hub item: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating data hub item: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    req = UpdateDataHubItemForm(user_id=1, org_id=1, id=1, title="New Title", tags=["updated"], notes="rename file", associated_deliverable_ids=[10, 20])
    print(test_handler(handler, req, stage='dev'))
