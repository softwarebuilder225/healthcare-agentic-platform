import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.data_hub import MyTrialsDataHub, MyTrialsDataHubDeliverables
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.utils.utils_documents import generate_random_key
from common.utils.config_settings import get_settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddDataHubItemForm(BaseModel):
	"""Request model for adding a MyTrialsDataHub item"""
	user_id: int = Field(..., description="ID of the user making the request")
	org_id: int = Field(..., description="Organization ID")
	my_trials_id: int = Field(..., description="MyTrials ID for scoping the document path")
	source_id_hash: str = Field(..., description="Hash identifying source (e.g., filename/doc id)")
	source_content_hash: str = Field(..., description="SHA-256 hash of content for deduplication")
	content: Optional[str] = Field(None, description="Extracted text content")
	summary: Optional[str] = Field(None, description="AI-generated summary")
	title: Optional[str] = Field(None)
	file_name: Optional[str] = Field(None)
	file_type: Optional[str] = Field(None)
	file_size_bytes: Optional[int] = Field(None)
	category: Optional[str] = Field(None)
	source: Optional[str] = Field(None)
	additional_metadata: Optional[dict] = Field(None)
	notes: Optional[str] = Field(None, description="Notes for this content")
	tags: Optional[List[str]] = Field(None, description="Tags for this content")
	associated_deliverable_ids: Optional[List[int]] = Field(None, description="Deliverable IDs to associate")


async def handler(form: AddDataHubItemForm, db: DBSession):
	try:
		settings = get_settings()
		# Check for duplicate by unique constraint (org_id + source_content_hash)
		existing_q = select(MyTrialsDataHub).where(
			MyTrialsDataHub.org_id == form.org_id,
			MyTrialsDataHub.source_content_hash == form.source_content_hash
		)
		existing = (await db.execute(existing_q)).scalar_one_or_none()
		if existing:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Content already exists for this organization",
				data={"id": existing.id}
			)

		metadata = dict(form.additional_metadata or {})

		# Generate S3 key/path in format: {org_id}/data_hub/{my_trials_id}/{random_key}/
		random_key = generate_random_key()
		s3_key = settings.get_org_s3_key(
			f"{form.org_id}/data_hub/{form.my_trials_id}/{random_key}/{form.file_name or 'document'}"
		)

		# Normalize file_type to respect DB constraint (VARCHAR(50))
		normalized_file_type = form.file_type
		if normalized_file_type:
			# Preserve original MIME type in metadata when applicable
			if '/' in normalized_file_type:
				metadata["mime_type"] = normalized_file_type
			# If too long, derive concise type from file extension or truncate
			if len(normalized_file_type) > 50:
				if form.file_name and '.' in form.file_name:
					normalized_file_type = form.file_name.split('.')[-1][:50].lower()
				else:
					normalized_file_type = normalized_file_type[:50]

		new_item = MyTrialsDataHub(
			org_id=form.org_id,
			source_id_hash=form.source_id_hash,
			s3_url=s3_key,
			source_content_hash=form.source_content_hash,
			content=form.content,
			summary=form.summary,
			title=form.title,
			file_name=form.file_name,
			file_type=normalized_file_type,
			file_size_bytes=form.file_size_bytes,
			category=form.category,
			source=form.source,
			additional_metadata=metadata
		)

		# Set notes and tags on model fields directly
		if form.notes is not None:
			new_item.notes = form.notes
		if form.tags is not None:
			# De-duplicate tags
			new_item.tags = list(set(form.tags))

		db.add(new_item)
		await db.flush()  # get new_item.id before commit

		# Create associations if provided
		if form.associated_deliverable_ids:
			# Validate deliverables belong to same org via MyTrialsDeliverables
			deliverables_q = select(MyTrialsDeliverables).where(
				MyTrialsDeliverables.id.in_(form.associated_deliverable_ids)
			)
			deliverables = (await db.execute(deliverables_q)).scalars().all()
			valid_ids = {d.id for d in deliverables}
			for d_id in form.associated_deliverable_ids:
				if d_id in valid_ids:
					db.add(MyTrialsDataHubDeliverables(
						data_hub_id=new_item.id,
						deliverable_id=d_id
					))

		await db.commit()
		await db.refresh(new_item)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Data hub item added",
			data={
				"id": new_item.id,
				"org_id": new_item.org_id,
				"title": new_item.title,
				"file_name": new_item.file_name,
				"file_type": new_item.file_type,
				"category": new_item.category,
				"source": new_item.source,
				"s3_url": new_item.s3_url,
				"notes": new_item.notes,
				"tags": new_item.tags or [],
			}
		)

	except Exception as e:
		logger.error(f"Error adding data hub item: {str(e)}")
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error adding data hub item: {str(e)}",
			data=None
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	req = AddDataHubItemForm(
		user_id=1,
		org_id=1,
		my_trials_id=2,
		source_id_hash="filehash123",
		source_content_hash="sha256hex",
		title="Protocol v1",
		file_name="protocol_v1.pdf",
		file_type="pdf",
		category="Reference Protocols",
		source="Internal",
		notes="Initial upload",
		tags=["protocol","v1"],
	)
	print(test_handler(handler, req, stage='dev'))
