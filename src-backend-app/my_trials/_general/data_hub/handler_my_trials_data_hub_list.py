import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.data_hub import MyTrialsDataHub, MyTrialsDataHubDeliverables
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.utils.config_settings import get_settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

settings = get_settings()

class ListDataHubItemsForm(BaseModel):
	"""Request model for listing data hub items"""
	user_id: int
	org_id: int
	my_trials_id: int
	category: Optional[str] = None
	source: Optional[str] = None
	file_type: Optional[str] = None
	search: Optional[str] = Field(None, description="Search in title or file_name")
	tags: Optional[List[str]] = Field(None, description="Filter by tags (match any)")
	associated_deliverable_id: Optional[int] = Field(None, description="Filter by associated deliverable ID")
	page: int = Field(1, ge=1)
	page_size: int = Field(25, ge=1, le=200)


class DataHubItemResponse(BaseModel):
	id: int
	org_id: int
	title: Optional[str]
	file_name: Optional[str]
	file_type: Optional[str]
	file_size_bytes: Optional[int]
	category: Optional[str]
	source: Optional[str]
	s3_url: str


async def handler(form: ListDataHubItemsForm, db: DBSession):
	try:
		q = select(MyTrialsDataHub).where(
			MyTrialsDataHub.org_id == form.org_id,
			MyTrialsDataHub.trial_id == form.my_trials_id
		)

		if form.category:
			q = q.where(MyTrialsDataHub.category == form.category)
		if form.source:
			q = q.where(MyTrialsDataHub.source == form.source)
		if form.file_type:
			q = q.where(MyTrialsDataHub.file_type == form.file_type)
		if form.search:
			like = f"%{form.search}%"
			q = q.where(
				(MyTrialsDataHub.title.ilike(like)) | (MyTrialsDataHub.file_name.ilike(like))
			)
		if form.tags:
			# Array containment: requires that 'tags' array contains all provided tags
			q = q.where(MyTrialsDataHub.tags.contains(form.tags))

		if form.associated_deliverable_id is not None:
			# Filter items that have an association to the given deliverable
			assoc_subq = select(MyTrialsDataHubDeliverables.data_hub_id).where(
				MyTrialsDataHubDeliverables.deliverable_id == form.associated_deliverable_id
			)
			q = q.where(MyTrialsDataHub.id.in_(assoc_subq))

		q = q.order_by(MyTrialsDataHub.id.desc())
		offset = (form.page - 1) * form.page_size
		q = q.offset(offset).limit(form.page_size)

		result = await db.execute(q)
		items = result.scalars().all()

		# Build deliverable association summary
		item_ids = [i.id for i in items]
		assoc_map = {}
		if item_ids:
			assoc_q = select(MyTrialsDataHubDeliverables).where(MyTrialsDataHubDeliverables.data_hub_id.in_(item_ids))
			assocs = (await db.execute(assoc_q)).scalars().all()
			for a in assocs:
				assoc_map.setdefault(a.data_hub_id, []).append(a.deliverable_id)

		responses: List[DataHubItemResponse] = [
			DataHubItemResponse(
				id=i.id,
				org_id=i.org_id,
				title=i.title,
				file_name=i.file_name,
				file_type=i.file_type,
				file_size_bytes=i.file_size_bytes,
				category=i.category,
				source=i.source,
				s3_url=(
					i.s3_url if (i.s3_url and str(i.s3_url).startswith("http"))
					else (settings.s3_key_to_datastore_url(i.s3_url) if i.s3_url else None)
				)
			)
			for i in items
		]

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message=f"Retrieved {len(responses)} data hub item(s)",
			data={
				"org_id": form.org_id,
				"my_trials_id": form.my_trials_id,
				"items": [
					{
						**r.model_dump(),
						"notes": items[idx].notes,
						"tags": items[idx].tags or [],
						"associated_deliverables": assoc_map.get(items[idx].id, [])
					}
					for idx, r in enumerate(responses)
				],
				"page": form.page,
				"page_size": form.page_size
			}
		)
	except Exception as e:
		logger.error(f"Error listing data hub items: {str(e)}")
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error listing data hub items: {str(e)}",
			data=None
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	req = ListDataHubItemsForm(user_id=33, org_id=1, my_trials_id=8, page=1, page_size=10, associated_deliverable_id=None)
	print(test_handler(handler, req, stage='dev'))
