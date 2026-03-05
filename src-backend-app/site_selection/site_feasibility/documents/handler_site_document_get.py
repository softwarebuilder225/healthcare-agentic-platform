import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, func, and_, desc
from sqlalchemy.orm import selectinload
from sympy import O

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.utils.pagination import get_pagination_dict

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionDocument
from common.utils.utils_user_details import _get_user_details
from common.utils.config_settings import get_settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# Get application settings
settings = get_settings()

class UserDetail(BaseModel):
    """Basic user information"""
    email: str
    name: str
    profile_photo_thumbnail_url: Optional[str] = None

class DocumentResponse(BaseModel):
    """Response model for a single document"""
    id                      : int
    site_selection_id       : int
    title                   : str
    version_number          : float
    document_type           : str
    file_name               : str
    file_path               : str
    file_size               : Optional[int] = None
    mime_type               : Optional[str] = None
    description             : Optional[str] = None

    created_at              : str
    created_by              : Optional[int] = None
    created_by_details      : Optional[UserDetail] = None
    updated_at              : str
    updated_by              : Optional[int] = None
    updated_by_details      : Optional[UserDetail] = None


class GetSiteSelectionDocumentsForm(BaseModel):
    """Request model for getting documents for a site selection"""
    site_selection_id       : int = Field(..., description="Site Selection ID")

    user_id                 : Optional[int] = Field(None, description="ID of the user requesting the documents")
    org_id                  : Optional[int] = Field(None, description="Organization ID")
    trial_id    : Optional[int] = Field(None, description="Trial ID (for permission check)")
    module_id   : Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
    is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")

    # Optional filters
    document_type           : Optional[List[str]] = Field(None, description="List of document types to filter by")
    version_number          : Optional[float] = Field(None, description="Filter by specific version number")
    search_query            : Optional[str] = Field(None, description="Search in title and description (case-insensitive)")

    pagination              : PaginationRequest = Field(default_factory=PaginationRequest, description="Pagination parameters")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_id": 789,
                "document_type": ["protocol", "ICF"],
                "version_number": 1.0,
                "search_query": "consent"
            }
        }
    }


async def handler(form: GetSiteSelectionDocumentsForm, db: DBSession = None):
    """Main handler for getting site selection documents"""
    try:
        # ── Permission check ─────────────────────────────────────────────
        if not form.is_kitsa_admin and form.trial_id and form.module_id and form.user_id and form.org_id:
            checker = PermissionChecker(db)
            has_access, _ = await checker.check_module_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                module_id=form.module_id,
                required_level=AccessLevel.VIEW,
            )
            if not has_access:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Access denied: insufficient permissions to view this resource",
                    data=None,
                )

        # Verify the site selection exists
        site_selection_query = (
            select(MySiteSelection)
            .where(MySiteSelection.id == form.site_selection_id)
        )
        
        if form.org_id:
            site_selection_query = site_selection_query.where(
                MySiteSelection.org_id == form.org_id
            )
        
        site_selection_result = await db.execute(site_selection_query)
        site_selection = site_selection_result.scalar_one_or_none()
        
        if not site_selection:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection not found",
                data=None
            )
        
        # Build query for documents
        documents_query = select(SiteSelectionDocument).where(
            SiteSelectionDocument.site_selection_id == form.site_selection_id
        )
        
        # Apply filters
        filters = []
        
        # Document type filter
        if form.document_type:
            filters.append(SiteSelectionDocument.document_type.in_(form.document_type))
        
        # Version filters
        if form.version_number is not None:
            filters.append(SiteSelectionDocument.version_number == form.version_number)
        
        # Search query filter (search in title and description)
        if form.search_query:
            search_conditions = [
                SiteSelectionDocument.title.ilike(f"%{form.search_query}%"),
                SiteSelectionDocument.description.ilike(f"%{form.search_query}%")
            ]
            filters.append(or_(*search_conditions))
        
        # Apply all filters
        if filters:
            documents_query = documents_query.where(and_(*filters))
        
        # Get total count for pagination
        count_query = select(func.count(SiteSelectionDocument.id)).where(
            SiteSelectionDocument.site_selection_id == form.site_selection_id
        )
        if filters:
            count_query = count_query.where(and_(*filters))
        
        total_result = await db.execute(count_query)
        total_documents = total_result.scalar() or 0
        
        # Apply sorting
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir
        
        if sort_by == "version_number":
            sort_column = SiteSelectionDocument.version_number
        elif sort_by == "document_type":
            sort_column = SiteSelectionDocument.document_type
        elif sort_by == "title":
            sort_column = SiteSelectionDocument.title
        elif sort_by == "created_at":
            sort_column = SiteSelectionDocument.created_at
        elif sort_by == "updated_at":
            sort_column = SiteSelectionDocument.updated_at
        else:
            sort_column = SiteSelectionDocument.created_at  # Default sort by created_at
        
        if sort_dir.lower() == "desc":
            sort_column = desc(sort_column)
        
        documents_query = documents_query.order_by(sort_column)
        
        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        documents_query = documents_query.offset(page * limit).limit(limit)
        
        # Execute query
        result = await db.execute(documents_query)
        documents = result.scalars().all()

        # Get unique user IDs for created_by and updated_by fields
        user_ids = set()

        for doc in documents:
            if doc.created_by:
                user_ids.add(doc.created_by)
            if doc.updated_by:
                user_ids.add(doc.updated_by)

        # Get user details using the utility function
        user_details = await _get_user_details(db, list(user_ids))

        # Build response
        documents_list = []
        for doc in documents:
            document_response = DocumentResponse(
                id=doc.id,
                site_selection_id=doc.site_selection_id,
                title=doc.title,
                version_number=doc.version_number,
                document_type=doc.document_type,
                file_name=doc.file_name,
                file_path=settings.s3_key_to_datastore_url(doc.file_path) if doc.file_path else None,
                file_size=doc.file_size,
                mime_type=doc.mime_type,
                description=doc.description,
                created_at=doc.created_at.isoformat(),
                created_by=doc.created_by,
                created_by_details=user_details.get(doc.created_by) if doc.created_by else None,
                updated_at=doc.updated_at.isoformat(),
                updated_by=doc.updated_by,
                updated_by_details=user_details.get(doc.updated_by) if doc.updated_by else None,
            )
            documents_list.append(document_response.model_dump())
        
        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_documents,
            page=page,
            limit=limit
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Site selection documents retrieved successfully",
            data={
                "site_selection_id": site_selection.id,
                "site_selection_uq_id": site_selection.site_selection_uq_id,
                "documents": documents_list,
                "pagination": pagination
            }
        )
    
    except Exception as e:
        logger.error(f"Error retrieving site selection documents: {str(e)}", exc_info=True)
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving site selection documents: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    # Test 1: Get all documents for a site selection
    print("\n=== Test 1: Get All Documents ===")
    request_all = GetSiteSelectionDocumentsForm(
        user_id=55,
        org_id=1,
        site_selection_id=2
    )
    
    result1 = test_handler(handler, request_all, stage='dev')
    print(result1)
    
    # Test 2: Get documents filtered by type
    # print("\n=== Test 2: Filter by Document Type ===")
    # request_filtered = GetSiteSelectionDocumentsForm(
    #     user_id=55,
    #     org_id=1,
    #     site_selection_id=2,
    #     document_type=["protocol", "ICF"]
    # )
    
    # result2 = test_handler(handler, request_filtered, stage='dev')
    # print(result2)
    
    
    # # Test 3: Search documents by title/description
    # print("\n=== Test 4: Search Documents ===")
    # request_search = GetSiteSelectionDocumentsForm(
    #     user_id=55,
    #     org_id=1,
    #     site_selection_id=2,
    #     search_query="study drug",
    #     version_number=1.2
    # )
    
    # result4 = test_handler(handler, request_search, stage='dev')
    # print(result4)