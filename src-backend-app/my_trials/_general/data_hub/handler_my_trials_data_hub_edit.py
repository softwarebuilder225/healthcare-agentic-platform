import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.data_hub import MyTrialsDataHub, MyTrialsDataHubDeliverables
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class EditDataHubItemForm(BaseModel):
	"""Request model for fetching a single data hub item"""
	user_id: int
	org_id: int
	id: int = Field(..., description="Data hub item id")
	# Optional patchable fields (for PATCH method)
	notes: Optional[str] = None
	tags: Optional[List[str]] = None
	associated_deliverable_ids: Optional[List[int]] = None


async def handler(form: EditDataHubItemForm, db: DBSession):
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

		# If patch fields provided, update notes/tags and associations
		patch_requested = (
			form.notes is not None or form.tags is not None or form.associated_deliverable_ids is not None
		)

		if patch_requested:
			# Update notes/tags
			if form.notes is not None or form.tags is not None:
				md = dict(item.additional_metadata or {})
				if form.notes is not None:
					md["notes"] = form.notes
				if form.tags is not None:
					md["tags"] = form.tags
				item.additional_metadata = md

			# Update associations if provided (replace current)
			if form.associated_deliverable_ids is not None:
				existing_q = select(MyTrialsDataHubDeliverables).where(MyTrialsDataHubDeliverables.data_hub_id == item.id)
				existing = (await db.execute(existing_q)).scalars().all()
				for a in existing:
					await db.delete(a)

				if form.associated_deliverable_ids:
					deliverables_q = select(MyTrialsDeliverables).where(
						MyTrialsDeliverables.id.in_(form.associated_deliverable_ids)
					)
					deliverables = (await db.execute(deliverables_q)).scalars().all()
					valid_ids = {d.id for d in deliverables}
					for d_id in form.associated_deliverable_ids:
						if d_id in valid_ids:
							db.add(MyTrialsDataHubDeliverables(
								data_hub_id=item.id,
								deliverable_id=d_id
							))

			await db.commit()
			await db.refresh(item)

		# Fetch associated deliverables
		assoc_q = select(MyTrialsDataHubDeliverables).where(MyTrialsDataHubDeliverables.data_hub_id == item.id)
		assoc_ids = [a.deliverable_id for a in (await db.execute(assoc_q)).scalars().all()]

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Retrieved data hub item" if not patch_requested else "Data hub item metadata updated",
			data={
				"id": item.id,
				"org_id": item.org_id,
				"source_id_hash": item.source_id_hash,
				"s3_url": item.s3_url,
				"source_content_hash": item.source_content_hash,
				"content": item.content,
				"summary": item.summary,
				"title": item.title,
				"file_name": item.file_name,
				"file_type": item.file_type,
				"file_size_bytes": item.file_size_bytes,
				"category": item.category,
				"source": item.source,
				"additional_metadata": item.additional_metadata,
				"notes": (item.additional_metadata or {}).get("notes"),
				"tags": (item.additional_metadata or {}).get("tags", []),
				"associated_deliverables": assoc_ids,
			}
		)
	except Exception as e:
		logger.error(f"Error retrieving data hub item: {str(e)}")
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error retrieving data hub item: {str(e)}",
			data=None
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	# Test PATCH-like update
	req_patch = EditDataHubItemForm(user_id=1, org_id=1, id=1, notes="patched", tags=["t1"], associated_deliverable_ids=[2,3])
	print(test_handler(handler, req_patch, stage='dev'))
