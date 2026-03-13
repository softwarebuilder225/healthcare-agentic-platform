"""
Template resolver for document generation.

Resolution order:
  1. Data-hub template: provided by the frontend via data_hub_id (passed directly by the caller).
  2. Type-specific global default:
     authenticated/kscribe/templates/{deliverable_type}_template_default.docx

Callers that pass a data_hub template key bypass this resolver entirely.
If no type-specific default is found in S3, a RuntimeError is raised with the
expected upload path.
"""
import logging

logger = logging.getLogger(__name__)


async def resolve_template_key(deliverable_type: str, s3_client) -> str:
    """
    Return the S3 key of the type-specific default DOCX template.

    Args:
        deliverable_type: DeliverableType enum value string (e.g. "full_protocol").
        s3_client:        An S3MediaStorage instance with .exists(key) -> bool.

    Returns:
        S3 key string.

    Raises:
        RuntimeError if no template is found, with the expected upload path.
    """
    default_key = f"authenticated/kscribe/templates/{deliverable_type}_template_default.docx"

    if await _key_exists(s3_client, default_key):
        logger.info("Using type-specific default template: %s", default_key)
        return default_key

    raise RuntimeError(
        f"No template found for deliverable type '{deliverable_type}'. "
        f"Upload a default template at: authenticated/kscribe/templates/{deliverable_type}_template_default.docx"
    )


async def _key_exists(s3_client, key: str) -> bool:
    """Check whether a key exists in S3. Handles both sync and async .exists() methods."""
    import asyncio
    import inspect
    try:
        result = s3_client.exists(key)
        if inspect.isawaitable(result):
            result = await result
        return bool(result)
    except Exception:
        return False
