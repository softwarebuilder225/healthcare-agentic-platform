"""
Template resolver for document generation.

Resolution order:
  1. Trial-specific template: templates/{trial_id}/protocol_template.docx
  2. Global default:          templates/protocol_template_default.docx
  3. Procedural fallback:     template_to_docx.protocol_to_docx() (builds from Pydantic model)

Returns an S3 key (str) for options 1/2, or bytes for option 3.
Callers check the return type to decide whether to download from S3 or use bytes directly.
"""
import logging
from typing import Union

logger = logging.getLogger(__name__)

TRIAL_TEMPLATE_PATH  = "templates/{trial_id}/protocol_template.docx"
DEFAULT_TEMPLATE_KEY = "templates/protocol_template_default.docx"


async def resolve_template_key(trial_id: int, s3_client) -> str:
    """
    Return the S3 key of the best available DOCX template for this trial.

    Tries trial-specific first, falls back to the global default.
    Raises RuntimeError if neither exists (caller should then use
    build_fallback_template() to generate one programmatically).

    Args:
        trial_id:  Numeric trial ID used to scope the per-trial path.
        s3_client: An S3MediaStorage instance (or any object with .exists(key) -> bool).

    Returns:
        S3 key string.
    """
    trial_key = TRIAL_TEMPLATE_PATH.format(trial_id=trial_id)

    if await _key_exists(s3_client, trial_key):
        logger.info("Using trial-specific template: %s", trial_key)
        return trial_key

    if await _key_exists(s3_client, DEFAULT_TEMPLATE_KEY):
        logger.info("Trial template not found — using global default: %s", DEFAULT_TEMPLATE_KEY)
        return DEFAULT_TEMPLATE_KEY

    raise RuntimeError(
        f"No DOCX template found for trial {trial_id}. "
        "Upload a trial-specific template or a global default, "
        "or call build_fallback_template() to generate one programmatically."
    )


def build_fallback_template(protocol) -> bytes:
    """
    Generate a DOCX template programmatically from the protocol Pydantic model.
    Used only when no S3 template is available.

    Args:
        protocol: Populated ClinicalTrialProtocol instance.

    Returns:
        Raw DOCX bytes.
    """
    from my_trials.generate.new_doc.template_to_docx import protocol_to_docx
    logger.warning("No S3 template available — building fallback template from protocol model")
    return protocol_to_docx(protocol)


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
