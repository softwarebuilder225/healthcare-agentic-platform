import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from sqlalchemy import select
from fastapi import UploadFile

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub, MyTrialDataHubAssociations
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable, MyTrialModule
from common.utils.utils_general import generate_random_key, validate_document_file
from common.media.storage import MediaBucketS3Storage
from common.media.s3_paths import get_s3_paths
from common.utils.config_settings import get_settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddDataHubItemForm(BaseModel):
	"""Request model for adding a MyTrialDataHub item"""
	user_id: int = Field(..., description="ID of the user making the request")
	org_id: int = Field(..., description="Organization ID")
	my_trials_id: int = Field(..., description="MyTrials PK ID associated with this content eg. 1, 2, 3 etc.")
	source_id_hash: str = Field(..., description="Hash identifying source (e.g., filename/doc id)")
	source_content_hash: str = Field(..., description="SHA-256 hash of content for deduplication")
	content: Optional[str] = Field(None, description="Extracted text content")
	summary: Optional[str] = Field(None, description="AI-generated summary")
	title: Optional[str] = Field(None)
	file_name: Optional[str] = Field(None)
	file_type: Optional[str] = Field(None)
	file_size_bytes: Optional[int] = Field(None)
	# FastAPI upload type; expected for direct upload
	upload_file: Optional[UploadFile] = Field(None, description="FastAPI UploadFile for direct upload path")
	mime_type: Optional[str] = Field(None, description="MIME type of the file for upload and storage")
	category: Optional[str] = Field(None)
	source: Optional[str] = Field(None)
	additional_metadata: Optional[dict] = Field(None)
	notes: Optional[str] = Field(None, description="Notes for this content")
	tags: Optional[List[str]] = Field(None, description="Tags for this content")
	associated_deliverable_ids: Optional[List[int]] = Field(None, description="Deliverable IDs to associate")
	associated_module_ids: Optional[List[int]] = Field(None, description="Module IDs to associate")
	associated_trial_ids: Optional[List[int]] = Field(None, description="Trial IDs to associate")

	model_config = {
		"arbitrary_types_allowed": True
	}


async def handler(form: AddDataHubItemForm, db: DBSession):
	try:
		settings = get_settings()
		# Basic request validation
		if form is None:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Invalid request data",
				data=None
			)
		if not form.org_id:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Organization ID is required",
				data=None
			)
		# Check for duplicate by unique constraint (trial_id + source_content_hash)
		existing_q = select(MyTrialDataHub).where(
			MyTrialDataHub.trial_id == form.my_trials_id,
			MyTrialDataHub.source_content_hash == form.source_content_hash
		)
		existing = (await db.execute(existing_q)).scalar_one_or_none()
		if existing:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Content already exists for this trial",
				data={"id": existing.id}
			)

		metadata = dict(form.additional_metadata or {})

		# Generate S3 key via centralised path definitions
		random_key = generate_random_key()
		s3_key = get_s3_paths(
			"trial_data_hub_file",
			trial_id=form.my_trials_id,
			uuid=random_key,
			filename=form.file_name or "document",
		).key

		# If FastAPI UploadFile provided, validate and upload to S3 using the same pattern as site activity handler
		if form.upload_file is not None:
			file = form.upload_file
			# Validate the incoming file using shared utility
			try:
				validate_document_file(file)
			except ValueError as e:
				return StandardResponse(
					status=ResponseStatus.ERROR,
					message=f"Invalid file '{getattr(file, 'filename', 'document')}': {str(e)}",
					data=None
				)
			# Default file_name and mime_type from upload unless explicitly provided
			if not form.file_name:
				form.file_name = file.filename
			if not form.mime_type:
				form.mime_type = getattr(file, "content_type", None)

			# Read file bytes and reset pointer
			file_data = await file.read()
			file_size = len(file_data)
			# Some UploadFile implementations support async seek
			try:
				await file.seek(0)
			except Exception:
				# Fallback to sync seek if async not available
				try:
					file.file.seek(0)
				except Exception:
					pass

			if file_size == 0:
				raise ValueError(f"File '{form.file_name or 'document'}' is empty")
			if file_size > settings.DOCUMENT_MAX_FILE_SIZE:
				max_mb = settings.DOCUMENT_MAX_FILE_SIZE / (1024 * 1024)
				raise ValueError(f"File exceeds {max_mb:.1f}MB limit")

			content_type = (form.mime_type or file.content_type or form.file_type or "application/octet-stream")
			upload_ok = MediaBucketS3Storage().upload(
				file_data,
				s3_key,
				content_type=content_type
			)
			if not upload_ok:
				raise Exception("Failed to upload file to S3")
			# If file size not provided, set from read bytes
			if form.file_size_bytes is None:
				form.file_size_bytes = file_size
		else:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="No file provided. Please supply 'upload_file' in the request.",
				data=None
			)

		# Normalize file_type to respect DB constraint (VARCHAR(50))
		normalized_file_type = form.file_type or form.mime_type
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

		new_item = MyTrialDataHub(
			trial_id=form.my_trials_id,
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
			# De-duplicate tags while preserving simple list
			new_item.tags = list(set(form.tags))

		db.add(new_item)
		await db.flush()  # get new_item.id before commit

		# Create deliverable associations if provided
		if form.associated_deliverable_ids:
			deliverables_q = select(MyTrialDeliverable).where(
				MyTrialDeliverable.id.in_(form.associated_deliverable_ids)
			)
			deliverables = (await db.execute(deliverables_q)).scalars().all()
			valid_ids = {d.id for d in deliverables}
			for d_id in form.associated_deliverable_ids:
				if d_id in valid_ids:
					db.add(MyTrialDataHubAssociations(
						data_hub_id=new_item.id,
						deliverable_id=d_id
					))

		# Create module associations if provided
		if form.associated_module_ids:
			modules_q = select(MyTrialModule).where(MyTrialModule.id.in_(form.associated_module_ids))
			modules = (await db.execute(modules_q)).scalars().all()
			valid_module_ids = {m.id for m in modules}
			for m_id in form.associated_module_ids:
				if m_id in valid_module_ids:
					db.add(MyTrialDataHubAssociations(
						data_hub_id=new_item.id,
						module_id=m_id
					))

		# Create trial associations if provided
		if form.associated_trial_ids:
			for t_id in form.associated_trial_ids:
				db.add(MyTrialDataHubAssociations(
					data_hub_id=new_item.id,
					trial_id=t_id
				))

		await db.commit()
		await db.refresh(new_item)

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Data hub item added successfully",
			data={
				"id": new_item.id,
				"org_id": form.org_id,
				"trial_id": new_item.trial_id,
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
		my_trials_id=8,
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
	print(test_handler(handler, req, stage='dev', db='t'))
