import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, func, and_, desc, any_
from sqlalchemy.orm import joinedload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.utils.pagination import get_pagination_dict

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelectionSites, SiteSelectionActivity, SiteSelectionActivityDocument
from common.sqlalchemy_models.my_trials.site_selection.enum import PriorityType
from common.utils.config_settings import get_settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# Get application settings
settings = get_settings()

class DocumentInfoResponse(BaseModel):
    """Information about a document"""
    document_id: int
    document_type: str
    file_name: str
    file_path: str
    file_size: Optional[int] = None
    mime_type: Optional[str] = None
    description: Optional[str] = None
    created_at: str
    updated_at: str


class ActivityResponse(BaseModel):
    """Response model for a single activity"""
    id: int
    site_selection_site_id: int
    activity_type: str
    activity_detail: Optional[str] = None
    activity_info: Dict[str, Any] = {}
    priority: str
    tags: List[str] = []
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    documents: List[DocumentInfoResponse] = []


class GetSiteSelectionActivitiesForm(BaseModel):
    """Request model for getting activities for a site selection site"""
    site_selection_site_id  : int = Field(..., description="Site Selection Site ID")

    user_id                 : Optional[int] = Field(None, description="ID of the user requesting the activities")
    org_id                  : Optional[int] = Field(None, description="Organization ID")
    trial_id                : int = Field(..., description="Trial ID (for permission check)")
    module_id               : int = Field(..., description="Site Selection module ID (for permission check)")
    is_kitsa_admin          : bool = Field(False, description="Whether the user is a Kitsa admin")

    # Optional filters
    activity_detail         : Optional[str] = Field(None, description="Search activity detail field (case-insensitive partial match)")
    activity_type           : Optional[List[str]] = Field(None, description="List of activity types to filter by")
    priority                : Optional[List[str]] = Field(None, description="List of priorities to filter by")
    tags                    : Optional[List[str]] = Field(None, description="List of tags to filter by (activities with any of these tags)")
    notes                   : Optional[str] = Field(None, description="Search notes field (case-insensitive partial match)")
    pagination              : PaginationRequest     = Field(default_factory=PaginationRequest, description="Pagination parameters")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_site_id": 789,
                "activity_detail": "Site assessment",
                "activity_type": ["document_upload"],
                "priority": ["high"],
                "tags": ["qualification"],
                "notes": "review"
            }
        }
    }


async def handler(form: GetSiteSelectionActivitiesForm, db: DBSession = None):
    """Main handler for getting site selection activities"""
    try:
        # ── Permission check ─────────────────────────────────────────────
        if not form.is_kitsa_admin:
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
                    message="Access denied: insufficient permissions to view site activities",
                    data=None,
                )

        # Verify the site selection site exists
        site_selection_site_query = select(MySiteSelectionSites).where(
            MySiteSelectionSites.id == form.site_selection_site_id,
            MySiteSelectionSites.trial_id == form.trial_id,
            MySiteSelectionSites.module_id == form.module_id,
        )
        
        site_selection_result = await db.execute(site_selection_site_query)
        site_data = site_selection_result.scalar_one_or_none()
        
        if not site_data:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection site not found",
                data=None
            )
        
        site_selection_site = site_data
        
        # Build query for activities with eager loading of documents
        activities_query = select(SiteSelectionActivity).where(
            SiteSelectionActivity.site_selection_site_id == form.site_selection_site_id
        ).options(
            joinedload(SiteSelectionActivity.documents)
        )
        
        # Apply additional filters
        filters = []
        
        # Apply filters if provided

        # Activity detail filter
        if form.activity_detail:
            filters.append(SiteSelectionActivity.activity_detail.ilike(f"%{form.activity_detail}%"))

        if form.activity_type:
            filters.append(SiteSelectionActivity.activity_type.in_(form.activity_type))
        
        if form.priority:
            try:
                priority_enums = [PriorityType(priority) for priority in form.priority]
                filters.append(SiteSelectionActivity.priority.in_(priority_enums))
            except ValueError as e:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid priority type provided: {str(e)}",
                    data=None
                )

        # Tags filter
        if form.tags:
            tag_conditions = []
            for tag in form.tags:
                # Use array_to_string and ILIKE for case-insensitive matching
                # This avoids set-returning functions in WHERE clause
                tag_conditions.append(
                    func.array_to_string(SiteSelectionActivity.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))
        
        # Search query filter (search in notes)
        if form.notes:
            filters.append(
                SiteSelectionActivity.notes.ilike(f"%{form.notes}%")
            )

        # Apply all filters
        if filters:
            activities_query = activities_query.where(and_(*filters))

        # Get total count for pagination
        count_query = select(func.count(SiteSelectionActivity.id)).where(SiteSelectionActivity.site_selection_site_id == form.site_selection_site_id)
        if filters:
            count_query = count_query.where(and_(*filters))
        
        total_result = await db.execute(count_query)
        total_activities = total_result.scalar() or 0

        # Apply sorting
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir


        if sort_by == "priority":
            sort_column = SiteSelectionActivity.priority
        elif sort_by == "created_at":
            sort_column = SiteSelectionActivity.created_at
        elif sort_by == "updated_at":
            sort_column = SiteSelectionActivity.updated_at
        else:
            sort_column = SiteSelectionActivity.created_at  # Default sort by created_at

        if sort_dir.lower() == "desc":
            sort_column = desc(sort_column)
        
        activities_query = activities_query.order_by(sort_column)
        
        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        activities_query = activities_query.offset(page * limit).limit(limit)
        
        # Execute query
        result = await db.execute(activities_query)
        activities = result.scalars().unique().all()
        
        # Build response
        activities_list = []
        for activity in activities:
            # Build documents list
            documents_list = [
                DocumentInfoResponse(
                    document_id=doc.id,
                    document_type=doc.document_type,
                    file_name=doc.file_name,
                    file_path=settings.s3_key_to_datastore_url(doc.file_path) if doc.file_path else None,
                    file_size=doc.file_size,
                    mime_type=doc.mime_type,
                    description=doc.description,
                    created_at=doc.created_at.isoformat(),
                    updated_at=doc.updated_at.isoformat()
                )
                for doc in activity.documents
            ]
            
            activity_response = ActivityResponse(
                id=activity.id,
                site_selection_site_id=activity.site_selection_site_id,
                activity_type=activity.activity_type,
                activity_detail=activity.activity_detail,
                activity_info=activity.activity_info or {},
                priority=activity.priority.value,
                tags=activity.tags or [],
                notes=activity.notes,
                created_at=activity.created_at.isoformat(),
                updated_at=activity.updated_at.isoformat(),
                documents=documents_list
            )
            activities_list.append(activity_response.model_dump())

        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_activities,
            page=page,
            limit=limit
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Site activities retrieved successfully",
            data={
                "site_activities": activities_list,
                "pagination": pagination
            }
        )
    
    except Exception as e:
        logger.error(f"Error retrieving site selection activities: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving site selection activities: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # # Test 1: Get all activities for a site
    # request_all = GetSiteSelectionActivitiesForm(
    #     user_id=55,
    #     org_id=1,
    #     site_selection_site_id=5
    # )
    
    # print("Testing get all activities:")
    # result1 = test_handler(handler, request_all, stage='dev')
    # print(result1)
    
    # # Test 2: Get activities filtered by type and priority
    # request_filtered = GetSiteSelectionActivitiesForm(
    #     user_id=61,
    #     org_id=1,
    #     trial_id=5,
    #     module_id=18,
    #     site_selection_site_id=3,
    #     activity_type=["document_upload"],
    #     priority=["medium"]
    # )
    
    # print("\nTesting filtered activities:")
    # result2 = test_handler(handler, request_filtered, stage='dev', db="t")
    # print(result2)
    
    # # Test 3: Get activities filtered by tags
    # request_tags = GetSiteSelectionActivitiesForm(
    #     user_id=61,
    #     org_id=1,
    #     trial_id=5,
    #     module_id=18,
    #     site_selection_site_id=3,
    #     tags=["qualification", "important"]
    # )
    
    # print("\nTesting activities filtered by tags:")
    # result3 = test_handler(handler, request_tags, stage='dev', db="t")
    # print(result3)
    
    # Test 4: Get activities filtered by notes search
    # request_notes = GetSiteSelectionActivitiesForm(
    #     user_id=61,
    #     org_id=1,
    #     trial_id=5,
    #     module_id=18,
    #     site_selection_site_id=3,
    #     activity_detail="assessment"
    # )
    
    # print("\nTesting activities filtered by notes:")
    # result4 = test_handler(handler, request_notes, stage='dev', db="t")
    # print(result4)
    
    # # Test 5: Combined filters
    # request_combined = GetSiteSelectionActivitiesForm(
    #     user_id=1,
    #     org_id=1,
    #     site_selection_site_id=2,
    #     priority="high",
    #     tags=["qualification"],
    #     notes="medical team"
    # )
    
    # print("\nTesting combined filters:")
    # result5 = test_handler(handler, request_combined, stage='dev', db="t")
    # print(result5)