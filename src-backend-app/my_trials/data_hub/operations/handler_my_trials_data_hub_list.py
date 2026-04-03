import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub, MyTrialDataHubAssociations
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.sqlalchemy_models.my_trials._main.knowledge_base import KnowledgeBaseSource
from common.permissions.permission_checker import PermissionChecker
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
	associated_module_id: Optional[int] = Field(None, description="Filter by associated module ID")
	associated_trial_id: Optional[int] = Field(None, description="Filter by associated trial ID")
	pagination: PaginationRequest = Field(default_factory=PaginationRequest)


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
		# ── Step 1: Fetch items with base filters (category, source, etc.) ────
		# NO association filters or pagination yet
		q = select(MyTrialDataHub).where(
			MyTrialDataHub.trial_id == form.my_trials_id
		)

		if form.category:
			q = q.where(MyTrialDataHub.category == form.category)
		if form.source:
			q = q.where(MyTrialDataHub.source == form.source)
		if form.file_type:
			q = q.where(MyTrialDataHub.file_type == form.file_type)
		if form.search:
			like = f"%{form.search}%"
			q = q.where(
				(MyTrialDataHub.title.ilike(like)) | (MyTrialDataHub.file_name.ilike(like))
			)
		if form.tags:
			q = q.where(MyTrialDataHub.tags.contains(form.tags))

		q = q.order_by(MyTrialDataHub.id.desc())
		result = await db.execute(q)
		items = result.scalars().all()

		# ── Step 2: Permission filter ─────────────────────────────────────
		checker = PermissionChecker(db)
		summary = await checker.get_trial_access_summary(
			user_id=form.user_id,
			org_id=form.org_id,
			trial_id=form.my_trials_id,
		)

		has_broad = summary.get("broad_access", False)
		denied_modules = set(summary.get("denied_modules", []))
		denied_deliverables = set(summary.get("denied_deliverables", []))

		if not has_broad and items:
			# User has granular access - filter items by accessible modules/deliverables
			accessible_modules = set(summary.get("accessible_modules", []))
			accessible_deliverables = set(summary.get("accessible_deliverables", []))
			
			# Fetch all associations for all items
			item_ids = [i.id for i in items]
			assoc_rows = (await db.execute(
				select(MyTrialDataHubAssociations).where(
					MyTrialDataHubAssociations.data_hub_id.in_(item_ids)
				)
			)).scalars().all()

			# Group associations by item
			item_assoc_map: dict = {}
			for a in assoc_rows:
				item_assoc_map.setdefault(a.data_hub_id, []).append(a)

			# Filter: include item if it has no associations (trial-wide doc)
			# or if ANY association is accessible to the user.
			# A trial-only association (trial_id set, module/deliverable null) is also trial-wide.
			filtered = []
			for item in items:
				assocs = item_assoc_map.get(item.id, [])
				if not assocs:
					# No associations = trial-wide doc = accessible (user has some access to trial)
					filtered.append(item)
					continue
				
				# Check if user has access to any of the associated modules/deliverables
				accessible = False
				for a in assocs:
					if a.module_id is None and a.deliverable_id is None:
						# Trial-only association = trial-wide doc, always accessible
						accessible = True
						break
					elif a.module_id is not None:
						if a.module_id in accessible_modules:
							accessible = True
							break
					elif a.deliverable_id is not None:
						if a.deliverable_id in accessible_deliverables:
							accessible = True
							break
				
				if accessible:
					filtered.append(item)
			
			items = filtered

		elif (denied_modules or denied_deliverables) and items:
			# Broad access (owner/trial-level grant) but with granular DENYs on specific resources.
			# Exclude items where every association points to a denied module/deliverable.
			item_ids = [i.id for i in items]
			assoc_rows = (await db.execute(
				select(MyTrialDataHubAssociations).where(
					MyTrialDataHubAssociations.data_hub_id.in_(item_ids)
				)
			)).scalars().all()

			item_assoc_map: dict = {}
			for a in assoc_rows:
				item_assoc_map.setdefault(a.data_hub_id, []).append(a)

			filtered = []
			for item in items:
				assocs = item_assoc_map.get(item.id, [])
				if not assocs:
					filtered.append(item)
					continue
				# Include if ANY association is not denied
				for a in assocs:
					if a.module_id is None and a.deliverable_id is None:
						filtered.append(item)
						break
					elif a.module_id is not None and a.module_id not in denied_modules:
						filtered.append(item)
						break
					elif a.deliverable_id is not None and a.deliverable_id not in denied_deliverables:
						filtered.append(item)
						break
			
			items = filtered

		# ── Step 3: Apply association filters (on the allowed set) ────────
		if form.associated_deliverable_id is not None or form.associated_module_id is not None or form.associated_trial_id is not None:
			if items:
				item_ids = [i.id for i in items]
				assoc_q = select(MyTrialDataHubAssociations).where(
					MyTrialDataHubAssociations.data_hub_id.in_(item_ids)
				)
				if form.associated_deliverable_id is not None:
					assoc_q = assoc_q.where(
						MyTrialDataHubAssociations.deliverable_id == form.associated_deliverable_id
					)
				if form.associated_module_id is not None:
					assoc_q = assoc_q.where(
						MyTrialDataHubAssociations.module_id == form.associated_module_id
					)
				if form.associated_trial_id is not None:
					assoc_q = assoc_q.where(
						MyTrialDataHubAssociations.trial_id == form.associated_trial_id
					)
				filtered_assocs = (await db.execute(assoc_q)).scalars().all()
				filtered_item_ids = {a.data_hub_id for a in filtered_assocs}
				items = [i for i in items if i.id in filtered_item_ids]

		# ── Step 4: Paginate the filtered result ──────────────────────────
		total_items = len(items)
		page = form.pagination.page
		limit = form.pagination.limit
		offset = page * limit
		items = items[offset:offset + limit]

		# ── Step 5: Build association summary for the page ────────────────
		# Build association summary
		item_ids = [i.id for i in items]
		assoc_trial_map = {}
		assoc_deliverable_map = {}
		assoc_module_map = {}
		kb_source_map = {}
		if item_ids:
			assoc_q = select(MyTrialDataHubAssociations).where(MyTrialDataHubAssociations.data_hub_id.in_(item_ids))
			assocs = (await db.execute(assoc_q)).scalars().all()
			for a in assocs:
				if a.trial_id is not None:
					assoc_trial_map.setdefault(a.data_hub_id, []).append(a.trial_id)
				if a.deliverable_id is not None:
					assoc_deliverable_map.setdefault(a.data_hub_id, []).append(a.deliverable_id)
				if a.module_id is not None:
					assoc_module_map.setdefault(a.data_hub_id, []).append(a.module_id)
			
			# Query for knowledge base sources
			kb_q = select(KnowledgeBaseSource.source_data_hub_id).where(
				KnowledgeBaseSource.source_data_hub_id.in_(item_ids)
			).distinct()
			kb_sources = (await db.execute(kb_q)).scalars().all()
			kb_source_map = {kb_id: True for kb_id in kb_sources}

		responses: List[DataHubItemResponse] = [
			DataHubItemResponse(
				id=i.id,
				org_id=form.org_id,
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
						"associated_trials": assoc_trial_map.get(items[idx].id, []),
						"associated_deliverables": assoc_deliverable_map.get(items[idx].id, []),
						"associated_modules": assoc_module_map.get(items[idx].id, []),
						"in_kb": kb_source_map.get(items[idx].id, False)
					}
					for idx, r in enumerate(responses)
				],
				"pagination": get_pagination_dict(
					total_count=total_items,
					page=page,
					limit=limit
				)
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

	req = ListDataHubItemsForm(user_id=1,
							org_id=1,
							my_trials_id=1,
							associated_deliverable_id=None,
							pagination=PaginationRequest(page=0, limit=10))

	result = test_handler(handler, req, stage='dev', db='t')
	print(result)
