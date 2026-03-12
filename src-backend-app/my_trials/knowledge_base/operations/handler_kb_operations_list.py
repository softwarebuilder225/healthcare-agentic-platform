import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc, case, String
from fastapi import HTTPException

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.my_trials._main.knowledge_base import (
    KnowledgeBase,
    KnowledgeBaseAssociations,
    KnowledgeBaseSource
)
from common.sqlalchemy_models.my_trials._agent.kb_research_agent import KnowledgeBaseResearchAgent
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub
from common.sqlalchemy_models.ctgov.ctgov_content import CtgovContent
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetKnowledgeBaseForm(BaseModel):
    """Form for fetching knowledge base entries for a deliverable."""
    user_id: Optional[int] = Field(None, description="ID of user making the request")
    org_id: Optional[int] = Field(None, description="Organization ID")
    trial_id: int = Field(..., description="Trial ID (REQUIRED)")
    module_id: Optional[int] = Field(None, description="Module ID to filter by")
    deliverable_id: Optional[int] = Field(None, description="Deliverable ID to filter by")
    section_id: Optional[int] = Field(None, description="Section ID to filter by")
    document_name: Optional[str] = Field(None, description="Search document title")
    source_type: Optional[str] = Field(None, description="Filter by source type (research_agent, ctgov, data_hub)")
    tags: Optional[List[str]] = Field(None, description="List of tags to filter by")
    notes: Optional[str] = Field(None, description="Search notes field")
    pagination: PaginationRequest = Field(default_factory=PaginationRequest, description="Pagination parameters")

    model_config = {
        "json_schema_extra": {
            "example": {
                "trial_id": 1,
                "deliverable_id": 2,
                "user_id": 1,
                "org_id": 1,
                "document_name": "clinical",
                "source_type": "research_agent",
                "tags": ["oncology"],
                "notes": "study protocol",
                "pagination": {
                    "page": 0,
                    "limit": 20,
                    "sort_by": "updated_at",
                    "sort_dir": "desc"
                }
            }
        }
    }


class KnowledgeBaseItemResponse(BaseModel):
    """Response model for knowledge base entries"""
    id: int
    kb_id: int
    trial_id: int
    module_id: Optional[int] = None
    deliverable_id: Optional[int] = None
    section_id: Optional[int] = None
    source_type: str
    title: Optional[str] = None
    url: Optional[str] = None
    nct_id: Optional[str] = None
    file_name: Optional[str] = None
    tags: Optional[List[str]] = None
    notes: Optional[str] = None


async def handler(form: GetKnowledgeBaseForm, db: DBSession) -> StandardResponse:
    """
    Fetch knowledge base entries with filtering and pagination.
    Supports filtering by trial, module, deliverable, or section for granular access control.
    
    Uses the new 3-table structure:
    - KnowledgeBase: Main content storage
    - KnowledgeBaseSource: Source tracking
    - KnowledgeBaseAssociations: Hierarchy associations
    
    Args:
        form: GetKnowledgeBaseForm with search and pagination parameters
        db: Database session
        
    Returns:
        StandardResponse with knowledge base items and pagination metadata
    """
    try:
        # Build base query joining all necessary tables with labeled columns
        query = (
            select(
                KnowledgeBaseAssociations.id.label('assoc_id'),
                KnowledgeBaseAssociations.trial_id,
                KnowledgeBaseAssociations.module_id,
                KnowledgeBaseAssociations.deliverable_id,
                KnowledgeBaseAssociations.section_id,
                KnowledgeBaseAssociations.tags,
                KnowledgeBaseAssociations.notes,
                KnowledgeBase.id.label('kb_id'),
                KnowledgeBase.title,
                KnowledgeBase.url.label('kb_url'),
                KnowledgeBase.nct_id.label('kb_nct_id'),
                KnowledgeBase.file_name,
                KnowledgeBaseSource.source_type,
                KnowledgeBaseResearchAgent.source_url.label('research_url'),
                MyTrialDataHub.s3_url,
                CtgovContent.nct_id.label('ctgov_nct_id')
            )
            .join(KnowledgeBase, KnowledgeBaseAssociations.knowledge_base_id == KnowledgeBase.id)
            .join(KnowledgeBaseSource, KnowledgeBase.id == KnowledgeBaseSource.knowledge_base_id)
            .outerjoin(KnowledgeBaseResearchAgent, KnowledgeBaseSource.source_research_agent_id == KnowledgeBaseResearchAgent.id)
            .outerjoin(MyTrialDataHub, KnowledgeBaseSource.source_data_hub_id == MyTrialDataHub.id)
            .outerjoin(CtgovContent, KnowledgeBaseSource.source_ctgov_content_id == CtgovContent.id)
        )

        # Build filters list
        filters = []
        
        # ALWAYS filter by trial_id (mandatory field)
        filters.append(KnowledgeBaseAssociations.trial_id == form.trial_id)
        
        # Hierarchy filters
        if form.module_id:
            filters.append(KnowledgeBaseAssociations.module_id == form.module_id)
        if form.deliverable_id:
            filters.append(KnowledgeBaseAssociations.deliverable_id == form.deliverable_id)
        if form.section_id:
            filters.append(KnowledgeBaseAssociations.section_id == form.section_id)

        # Document name filter - search in KB title
        if form.document_name:
            filters.append(KnowledgeBase.title.ilike(f"%{form.document_name}%"))

        # Source type filter - cast enum to String before ILIKE (enum type has no ~~ operator)
        if form.source_type:
            filters.append(KnowledgeBaseSource.source_type.cast(String).ilike(f"%{form.source_type}%"))

        # Tags filter (any tag matches) - case insensitive
        if form.tags:
            tag_conditions = []
            for tag in form.tags:
                tag_conditions.append(
                    func.array_to_string(KnowledgeBaseAssociations.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))

        # Notes filter - case insensitive
        if form.notes:
            filters.append(KnowledgeBaseAssociations.notes.ilike(f"%{form.notes}%"))

        # Apply all filters
        query = query.where(and_(*filters))

        # ── Deduplicate at SQL level ──────────────────────────────────────
        # A KB item can have multiple association rows at different hierarchy
        # levels (e.g. deliverable-level + several section-level). Use
        # ROW_NUMBER() to pick the most specific row per kb_id in the DB,
        # avoiding Python-level dedup over large result sets.
        # Specificity: section (0) > deliverable (1) > module (2) > trial (3)
        specificity_expr = case(
            (KnowledgeBaseAssociations.section_id.isnot(None), 0),
            (KnowledgeBaseAssociations.deliverable_id.isnot(None), 1),
            (KnowledgeBaseAssociations.module_id.isnot(None), 2),
            else_=3
        )
        inner_q = query.add_columns(
            func.row_number().over(
                partition_by=KnowledgeBase.id,
                order_by=specificity_expr
            ).label('rn')
        ).subquery('deduped')

        query = select(inner_q).where(inner_q.c.rn == 1)

        # Apply sorting on outer query
        sort_by = form.pagination.sort_by or ""
        sort_dir = form.pagination.sort_dir or "asc"

        if sort_by == "document_name":
            sort_col = inner_q.c.title
        elif sort_by == "source_type":
            sort_col = inner_q.c.source_type
        elif sort_by and hasattr(inner_q.c, sort_by):
            sort_col = getattr(inner_q.c, sort_by)
        else:
            sort_col = inner_q.c.assoc_id

        if sort_dir.lower() == "desc":
            sort_col = desc(sort_col)

        query = query.order_by(sort_col)

        # Execute query
        result = await db.execute(query)
        rows = result.all()

        # ── Permission filtering ──────────────────────────────────────────
        if rows:
            checker = PermissionChecker(db)
            summary = await checker.get_trial_access_summary(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
            )

            has_broad = summary.get("broad_access", False)
            denied_modules = set(summary.get("denied_modules", []))
            denied_deliverables = set(summary.get("denied_deliverables", []))
            denied_sections = set(summary.get("denied_sections", []))

            if not has_broad:
                # User has granular access - filter by accessible hierarchy
                accessible_modules = set(summary.get("accessible_modules", []))
                accessible_deliverables = set(summary.get("accessible_deliverables", []))
                accessible_sections = set(summary.get("accessible_sections", []))
                
                filtered_rows = []
                for row in rows:
                    accessible = False
                    
                    # Check hierarchy from most specific to least specific
                    if row.section_id is not None:
                        if row.section_id in accessible_sections:
                            accessible = True
                    elif row.deliverable_id is not None:
                        if row.deliverable_id in accessible_deliverables:
                            accessible = True
                    elif row.module_id is not None:
                        if row.module_id in accessible_modules:
                            accessible = True
                    else:
                        # Trial-wide item (no specific hierarchy) - accessible to all with trial access
                        accessible = True
                    
                    if accessible:
                        filtered_rows.append(row)
                
                rows = filtered_rows

            elif denied_modules or denied_deliverables or denied_sections:
                # Broad access (owner/trial-level grant) but with granular DENYs on specific resources.
                # Exclude rows where the specific resource is explicitly denied.
                filtered_rows = []
                for row in rows:
                    if row.section_id is not None:
                        if row.section_id not in denied_sections:
                            filtered_rows.append(row)
                    elif row.deliverable_id is not None:
                        if row.deliverable_id not in denied_deliverables:
                            filtered_rows.append(row)
                    elif row.module_id is not None:
                        if row.module_id not in denied_modules:
                            filtered_rows.append(row)
                    else:
                        # Trial-wide — always accessible under broad access
                        filtered_rows.append(row)
                rows = filtered_rows

        # ── Pagination ────────────────────────────────────────────────────
        total_items = len(rows)
        page = form.pagination.page
        limit = form.pagination.limit
        offset = page * limit
        paginated_rows = rows[offset:offset + limit]

        # Convert results to response models
        knowledge_base_items = []
        for row in paginated_rows:
            # Determine which URL to use based on source type
            source_type_value = row.source_type.value if hasattr(row.source_type, 'value') else row.source_type
            
            if source_type_value == 'research_agent':
                url = row.research_url
            elif source_type_value == 'data_hub':
                url = row.s3_url
            else:
                url = row.kb_url  # Fallback to KB url field
            
            item = KnowledgeBaseItemResponse(
                id=row.assoc_id,
                kb_id=row.kb_id,
                trial_id=row.trial_id,
                module_id=row.module_id,
                deliverable_id=row.deliverable_id,
                section_id=row.section_id,
                source_type=source_type_value,
                title=row.title,
                url=url,
                nct_id=row.ctgov_nct_id or row.kb_nct_id,  # Use CTGov nct_id or KB's nct_id
                file_name=row.file_name,
                tags=row.tags if row.tags else None,
                notes=row.notes
            )
            knowledge_base_items.append(item.model_dump())

        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_items,
            page=page,
            limit=limit
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Knowledge base entries retrieved successfully",
            data={
                "knowledge_base_items": knowledge_base_items,
                "pagination": pagination
            }
        )

    except Exception as e:
        logger.error(f"Error fetching knowledge base entries: {e}", exc_info=True)
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving knowledge base entries: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    # Test get knowledge base list
    request = GetKnowledgeBaseForm(
        user_id=1,
        org_id=1,
        trial_id=3,
        deliverable_id=30,
        # document_name="clinical",
        # source_type="research_agent",
        # tags=["oncology"],
        pagination=PaginationRequest(
            page=0,
            limit=20,
            sort_by="id",
            sort_dir="desc"
        )
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print("Knowledge base list result:", result)
