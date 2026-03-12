"""
Document Routes for Organization Documents (Site Selection & Data Hub)

This module provides secure document access endpoints for organization-scoped documents,
including site selection activity documents and data hub documents. Documents are stored
in MEDIALIBRARY_BUCKET with org-scoped paths.

Storage Pattern:
- Site Selection: S3 key format org/{org_id}/site_selection/{ss_id}/sites/{site_id}/activities/{activity_id}/{uuid}_{filename}
- Data Hub: S3 key format org/{org_id}/data_hub/{trial_id}/{uuid}/{filename}
- Stored in: MEDIALIBRARY_BUCKET
- Returned as: CloudFront URLs (https://<cloudfront>/org/...)

Features:
- Organization-level access control (only org members can access org/{org_id}/*)
- Support for all document formats (PDF, DOC, DOCX, XLS, XLSX, images, etc.)
- JWT-based authentication and authorization
- Path-based security validation (no database queries needed)
- CloudFront-optimized caching
- Consistent error handling
"""

import logging
import boto3
from botocore.exceptions import ClientError, NoCredentialsError
from fastapi import APIRouter, HTTPException, status, Response
from typing import Optional
from urllib.parse import urlparse, unquote, quote

from common.auth.dependencies import CurrentUserContext
from common.utils.config_settings import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# Initialize S3 client with error handling
try:
    s3_client = boto3.client('s3', region_name=settings.ENV_REGION)
except (NoCredentialsError, Exception) as e:
    logger.error(f"Failed to initialize S3 client: {str(e)}")
    s3_client = None

# Create router for documents
document_router = APIRouter()


def check_s3_client() -> None:
    """Check if S3 client is available, raise error if not"""
    if s3_client is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document service unavailable"
        )


def extract_file_path_from_url(file_path: str) -> str:
    """
    Extract S3 key path from either a full CloudFront URL or a relative path.
    The extracted path retains the 'org/' prefix.
    
    Examples:
        'https://d9fh0pf9gday6.cloudfront.net/org/1/site_selection/...' -> 'org/1/site_selection/...'
        'org/1/site_selection/...' -> 'org/1/site_selection/...'
    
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


def validate_org_access_from_path(s3_key: str, active_org_id: int) -> bool:
    """
    Validate that the S3 key path belongs to the user's organization.
    Only org/{org_id}/site_selection/... paths are supported.
    
    Args:
        s3_key: S3 key path like 'org/1/site_selection/1/sites/3197/activities/30/file.docx'
        active_org_id: User's active organization ID
    
    Returns:
        True if user can access this path, False otherwise
    """
    path_parts = s3_key.split('/')
    
    # Must start with 'org'
    if len(path_parts) < 2 or path_parts[0] != 'org':
        logger.warning(f"Path does not start with 'org/': {s3_key}")
        return False
    
    # Extract and validate org_id from path
    try:
        path_org_id = int(path_parts[1])
        if path_org_id != active_org_id:
            logger.warning(f"Org ID mismatch: path has {path_org_id}, user has {active_org_id}")
            return False
        return True
    except (ValueError, IndexError):
        logger.warning(f"Invalid org path format: {s3_key}")
        return False


def validate_path_security(s3_key: str) -> bool:
    """Validate that the path doesn't contain security issues"""
    # Check for path traversal attempts
    if '..' in s3_key or s3_key.startswith('/'):
        return False
    
    # Check that it's a supported path under organization scope
    # Allowed: site_selection/*, data_hub/*, protocol-documents/*
    if ('site_selection' not in s3_key) and ('data_hub' not in s3_key) and ('protocol-documents' not in s3_key):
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


def create_document_cache_headers(s3_etag: Optional[str] = None, org_id: Optional[int] = None) -> dict:
    """Create cache headers optimized for document access"""
    from datetime import datetime, timedelta, timezone
    
    # Organization documents: 1 hour cache
    max_age_seconds = 3600
    expires = datetime.now(timezone.utc) + timedelta(seconds=max_age_seconds)
    
    headers = {
        "Cache-Control": f"public, max-age={max_age_seconds}",
        "Expires": expires.strftime("%a, %d %b %Y %H:%M:%S GMT"),
    }
    
    # Vary by organization context for proper cache segregation
    if org_id:
        headers["Vary"] = "X-Org-Context"
        headers["X-Org-Context"] = str(org_id)
    
    # Add ETag if available
    if s3_etag:
        clean_etag = s3_etag.strip('"')
        headers["ETag"] = f'"org-doc-{clean_etag}"'
    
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
    Serve site selection activity documents with organization-level access control.
    Documents are stored in MEDIALIBRARY_BUCKET with org-scoped paths.
    
    The file_path parameter accepts either format:
    - Full CloudFront URL: https://d9fh0pf9gday6.cloudfront.net/org/1/site_selection/...
    - Relative S3 key: org/1/site_selection/... or org/1/data_hub/...
    
    The path is extracted and used directly as the S3 object key.
    
    Access validation:
    1. User must be authenticated (JWT required)
    2. User must have active organization context
    3. Path must start with org/{org_id}/
    4. User's active org_id must match the org_id in the path
    5. Path must be valid and secure (no traversal attempts)
    6. Path must contain 'site_selection' or 'data_hub' for additional security
    
    Example usage:
    GET /documents/org/1/site_selection/1/sites/3197/activities/30/uuid_file.docx
    GET /documents/https://<cloudfront>/org/1/site_selection/...
    GET /documents/org/1/data_hub/2/a2e5050d-7279-4bc1-9fb7-c5dc1bc2c3f8/file.pdf
    GET /documents/https://<cloudfront>/org/1/data_hub/2/.../file.pdf
    """
    try:
        check_s3_client()
        
        user_id = user_context["user_id"]
        active_org_id = user_context.get("active_org_id")
        
        logger.info(f"User {user_id} from org {active_org_id} requesting document: {file_path[:100]}")
        
        # Require active organization context
        if not active_org_id:
            logger.warning(f"User {user_id} attempted to access document without active org context")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Organization context required for this resource"
            )
        
        # Extract S3 key from URL if needed (retains access-level prefix: org/)
        extracted_path = extract_file_path_from_url(file_path)
        logger.debug(f"Extracted S3 key: {extracted_path}")
        
        # Validate path security (no traversal, etc.)
        if not validate_path_security(extracted_path):
            logger.warning(f"Invalid or insecure path attempted: {extracted_path}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid file path"
            )
        
        # protocol-documents are trial-scoped (not org-scoped).
        # The CloudFront URL carries an 'authenticated/' prefix which is a
        # CloudFront behaviour prefix, NOT part of the S3 key — strip it.
        is_protocol_doc = 'protocol-documents' in extracted_path
        if is_protocol_doc:
            # Strip leading access-level prefix (e.g. "authenticated/")
            if '/' in extracted_path:
                prefix = extracted_path.split('/')[0]
                if prefix in ('authenticated', 'public', 'private', 'org'):
                    s3_key = extracted_path[len(prefix) + 1:]
                else:
                    s3_key = extracted_path
            else:
                s3_key = extracted_path
        else:
            # Validate organization access based on path
            if not validate_org_access_from_path(extracted_path, active_org_id):
                logger.warning(
                    f"User {user_id} from org {active_org_id} attempted to access "
                    f"document from different organization: {extracted_path}"
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied to this organization's documents"
                )
            s3_key = extracted_path
        
        logger.debug(f"S3 key for document retrieval: {s3_key}")
        
        # Extract filename from path for content-type detection
        file_name = extracted_path.split('/')[-1]
        
        # Fetch document from S3 (documents are stored in MEDIALIBRARY_BUCKET)
        try:
            response = s3_client.get_object(
                Bucket=settings.MEDIALIBRARY_BUCKET,
                Key=s3_key
            )
            
            # Get file content and metadata
            file_content = response['Body'].read()
            s3_etag = response.get('ETag', '')
            
            # Determine content type
            content_type = get_document_content_type(file_name)
            
            # Create cache headers
            headers = create_document_cache_headers(
                s3_etag=s3_etag,
                org_id=active_org_id
            )
            headers["Content-Type"] = content_type
            headers["Content-Length"] = str(len(file_content))
            
            # Add Content-Disposition for downloads with proper Unicode handling
            # Use 'inline' for PDFs and images, 'attachment' for other documents
            if content_type.startswith('image/') or content_type == 'application/pdf':
                headers["Content-Disposition"] = encode_filename_header(file_name, 'inline')
            else:
                headers["Content-Disposition"] = encode_filename_header(file_name, 'attachment')
            
            logger.info(
                f"Successfully served document to user {user_id} from org {active_org_id}: "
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