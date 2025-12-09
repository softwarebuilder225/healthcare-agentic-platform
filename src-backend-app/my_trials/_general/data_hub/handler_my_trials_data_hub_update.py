import logging
from typing import Optional, List
from pydantic import BaseModel
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.data_hub import MyTrialsDataHub, MyTrialsDataHubDeliverables
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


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


async def handler(form: UpdateDataHubItemForm, db: DBSession):
    try:
        q = select(MyTrialsDataHub).where(
            MyTrialsDataHub.id == form.id,
            MyTrialsDataHub.org_id == form.org_id
        )
        item = (await db.execute(q)).scalar_one_or_none()
        if not item:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Data hub item not found",
                data=None
            )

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
                # Split existing key and replace the last segment (filename)
                parts = item.s3_url.split('/')
                if len(parts) >= 1:
                    parts[-1] = form.file_name
                    item.s3_url = '/'.join(parts)
            except Exception:
                # Non-fatal; keep existing s3_url if something goes wrong
                pass

        # Update notes and tags directly on model columns
        if form.notes is not None:
            item.notes = form.notes
        if form.tags is not None:
            item.tags = list(set(form.tags))

        # Update associated deliverables if provided (sync to provided set)
        if form.associated_deliverable_ids is not None:
            # Current associations
            existing_q = select(MyTrialsDataHubDeliverables).where(
                MyTrialsDataHubDeliverables.data_hub_id == item.id
            )
            existing = (await db.execute(existing_q)).scalars().all()
            current_ids = {a.deliverable_id for a in existing}

            target_ids = set(form.associated_deliverable_ids or [])

            # Validate target ids belong to MyTrialsDeliverables
            if target_ids:
                deliverables_q = select(MyTrialsDeliverables).where(
                    MyTrialsDeliverables.id.in_(list(target_ids))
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
                db.add(MyTrialsDataHubDeliverables(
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
                "org_id": item.org_id,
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
