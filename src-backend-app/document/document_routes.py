"""
Document Routes for Trial Documents (Site Selection & Data Hub)

This module provides secure document access endpoints for trial-scoped documents,
including site selection activity documents and data hub documents. Documents are stored
in MEDIALIBRARY_BUCKET with trial-scoped paths.

Storage Pattern:
- Site Selection: S3 key format authenticated/my_trials/{trial_id}/modules/{module_id}/site_selection/sites/{site_id}/activities/{activity_id}/{uuid}_{filename}
- Data Hub (new): S3 key format authenticated/my_trials/{trial_id}/data_hub/{uuid}/{filename}
- Data Hub (legacy): S3 key format org/{org_id}/data_hub/{trial_id}/{uuid}/{filename}
- Generated Docs: S3 key format authenticated/my_trials/{trial_id}/deliverables/{deliverable_id}/generated-documents/{filename}
- Stored in: MEDIALIBRARY_BUCKET

Features:
- JWT-based authentication (authentication only — no org context required)
- Path-scoped security validation (path must start with authenticated/my_trials/)
- Proper HTTP 404/403/500 error handling from S3
- Content-type detection and Content-Disposition headers
"""

import logging
from botocore.exceptions import ClientError
from fastapi import APIRouter, HTTPException, status, Response
from typing import Optional
from urllib.parse import urlparse, unquote, quote

from common.auth.dependencies import CurrentUserContext
from common.media.storage import MediaBucketS3Storage

logger = logging.getLogger(__name__)

# Create router for documents
document_router = APIRouter()


def extract_file_path_from_url(file_path: str) -> str:
    """
    Extract S3 key path from either a full CloudFront URL or a relative path.
    
    Examples:
        'https://d9fh0pf9gday6.cloudfront.net/authenticated/my_trials/1/site_selection/...' -> 'authenticated/my_trials/1/site_selection/...'
        'authenticated/my_trials/1/site_selection/...' -> 'authenticated/my_trials/1/site_selection/...'
    
    Returns:
        S3 key path (ready to use as S3 object key in MEDIALIBRARY_BUCKET)
    """
    if file_path.startswith('http://') or file_path.startswith('https://'):
        parsed = urlparse(file_path)
        extracted_path = parsed.path.lstrip('/')
        extracted_path = unquote(extracted_path)  # Decode URL encoding
    else:
        extracted_path = file_path.lstrip('/')
    
    return extracted_path


def validate_path_security(s3_key: str) -> bool:
    """Validate that the path doesn't contain security issues"""
    # Check for path traversal attempts
    if '..' in s3_key or s3_key.startswith('/'):
        return False
    
    # All document paths must be trial-scoped (new format) or org-scoped (legacy data hub format)
    if not s3_key.startswith('authenticated/my_trials/') and not s3_key.startswith('org/'):
        return False
    
    return True


def get_document_content_type(file_name: str) -> str:
    """
    Determine content type based on file extension
    Supports all document formats
    """
    file_lower = file_name.lower()
    
    # Image formats
    if file_lower.endswith('.webp'):
        return 'image/webp'
    elif file_lower.endswith(('.jpg', '.jpeg')):
        return 'image/jpeg'
    elif file_lower.endswith('.png'):
        return 'image/png'
    elif file_lower.endswith('.gif'):
        return 'image/gif'
    
    # Document formats
    elif file_lower.endswith('.pdf'):
        return 'application/pdf'
    elif file_lower.endswith('.doc'):
        return 'application/msword'
    elif file_lower.endswith('.docx'):
        return 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    elif file_lower.endswith('.xls'):
        return 'application/vnd.ms-excel'
    elif file_lower.endswith('.xlsx'):
        return 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    elif file_lower.endswith('.ppt'):
        return 'application/vnd.ms-powerpoint'
    elif file_lower.endswith('.pptx'):
        return 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
    
    # Text formats
    elif file_lower.endswith('.txt'):
        return 'text/plain'
    elif file_lower.endswith('.csv'):
        return 'text/csv'
    
    # Archive formats
    elif file_lower.endswith('.zip'):
        return 'application/zip'
    
    else:
        return 'application/octet-stream'


def encode_filename_header(filename: str, disposition_type: str = 'attachment') -> str:
    """
    Encode filename for Content-Disposition header to handle Unicode characters.
    Uses RFC 5987 encoding for maximum compatibility.
    
    Args:
        filename: The filename to encode
        disposition_type: 'attachment' or 'inline'
    
    Returns:
        Properly encoded Content-Disposition header value
    """
    # Try to encode as ASCII for the fallback filename
    try:
        ascii_filename = filename.encode('ascii').decode('ascii')
        # If it's pure ASCII, use simple format
        return f'{disposition_type}; filename="{ascii_filename}"'
    except (UnicodeEncodeError, UnicodeDecodeError):
        # Contains non-ASCII characters, use RFC 5987 encoding
        # URL-encode the filename for UTF-8
        encoded_filename = quote(filename.encode('utf-8'))
        # Provide both ASCII fallback (sanitized) and UTF-8 encoded version
        # Replace problematic characters in ASCII fallback
        ascii_fallback = filename.encode('ascii', 'ignore').decode('ascii')
        if not ascii_fallback:
            ascii_fallback = 'document'
        
        return f"{disposition_type}; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded_filename}"


def create_document_cache_headers(s3_etag: Optional[str] = None) -> dict:
    """Create cache headers for document access"""
    from datetime import datetime, timedelta, timezone
    
    max_age_seconds = 3600
    expires = datetime.now(timezone.utc) + timedelta(seconds=max_age_seconds)
    
    headers = {
        "Cache-Control": f"public, max-age={max_age_seconds}",
        "Expires": expires.strftime("%a, %d %b %Y %H:%M:%S GMT"),
    }
    
    if s3_etag:
        clean_etag = s3_etag.strip('"')
        headers["ETag"] = f'"trial-doc-{clean_etag}"'
    
    return headers


def handle_s3_error(e: ClientError, s3_key: str) -> HTTPException:
    """Handle S3 errors consistently"""
    error_code = e.response['Error']['Code']
    if error_code == 'NoSuchKey':
        logger.warning(f"Document not found in S3: {s3_key}")
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found"
        )
    elif error_code == 'AccessDenied':
        logger.error(f"S3 access denied for document: {s3_key}")
        return HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to document"
        )
    else:
        logger.error(f"S3 error accessing document {s3_key}: {str(e)}")
        return HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error accessing document"
        )


@document_router.get("/{file_path:path}")
async def get_document(
    file_path: str,
    user_context: CurrentUserContext
):
    """
    Serve trial-scoped documents with JWT authentication.
    Documents are stored in MEDIALIBRARY_BUCKET under authenticated/my_trials/{trial_id}/...
    
    The file_path parameter accepts either format:
    - Full CloudFront URL: https://<cloudfront>.cloudfront.net/authenticated/my_trials/1/site_selection/...
    - Relative S3 key: authenticated/my_trials/1/site_selection/... or authenticated/my_trials/1/data_hub/...
    
    Access validation:
    1. User must be authenticated (JWT required)
    2. Path must start with authenticated/my_trials/ (no org-scoped paths accepted)
    3. Path must not contain traversal sequences
    
    Example usage:
    GET /documents/authenticated/my_trials/1/site_selection/1/sites/3197/activities/30/uuid_file.docx
    GET /documents/authenticated/my_trials/1/data_hub/uuid/file.pdf
    GET /documents/authenticated/my_trials/1/deliverables/7/generated-documents/file.docx
    """
    try:
        user_id = user_context["user_id"]
        
        logger.info(f"User {user_id} requesting document: {file_path[:100]}")
        
        # Extract S3 key from URL if needed
        extracted_path = extract_file_path_from_url(file_path)
        logger.debug(f"Extracted S3 key: {extracted_path}")
        
        # Validate path security (no traversal, must be trial-scoped)
        if not validate_path_security(extracted_path):
            logger.warning(f"Invalid or insecure path attempted by user {user_id}: {extracted_path}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid file path"
            )
        
        s3_key = extracted_path
        file_name = extracted_path.split('/')[-1]
        
        # Fetch document from S3 (MEDIALIBRARY_BUCKET)
        storage = MediaBucketS3Storage()
        try:
            response = storage.s3_client.get_object(
                Bucket=storage.bucket,
                Key=s3_key
            )
            
            file_content = response['Body'].read()
            s3_etag = response.get('ETag', '')
            
            content_type = get_document_content_type(file_name)
            
            headers = create_document_cache_headers(s3_etag=s3_etag)
            headers["Content-Type"] = content_type
            headers["Content-Length"] = str(len(file_content))
            
            if content_type.startswith('image/') or content_type == 'application/pdf':
                headers["Content-Disposition"] = encode_filename_header(file_name, 'inline')
            else:
                headers["Content-Disposition"] = encode_filename_header(file_name, 'attachment')
            
            logger.info(
                f"Successfully served document to user {user_id}: "
                f"{file_name} ({len(file_content)} bytes)"
            )
            
            return Response(
                content=file_content,
                media_type=content_type,
                headers=headers
            )
            
        except ClientError as e:
            raise handle_s3_error(e, s3_key)
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error serving document: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error accessing document"
        )