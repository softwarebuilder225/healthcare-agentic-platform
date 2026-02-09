import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.models.deliverable_models import DeliverableSectionConfig
from common.sqlalchemy_models.my_trials._general.enum import SectionStatus, SectionType
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials as MyProtocol
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.knowledge_base import KnowledgeBase
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, MySiteSelectionSites, SiteSelectionActivity
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteSelectionStatus, SiteStatus, ActivityType, PriorityType
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials
from common.sqlalchemy_models.my_trials._general.enum import MyTrialsStatus

logger = logging.getLogger(__name__)


class GeneralFilterValuesForm(BaseModel):
    """Request model for general filter values"""
    module              : str = Field(..., description="Module name to get filter values for")
    active_org_id       : Optional[int] = Field(None, description="Active organization ID")
    deliverable_id      : Optional[int] = Field(None, description="Selected Deliverable ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "module"            : "trial_finder_dashboard",
                "active_org_id"     : 1,
            }
        }
    }


async def handler(form: GeneralFilterValuesForm, db: DBSession):
    """FastAPI async handler for general filter values"""
    try:
        org_id = form.active_org_id
        module = form.module
        
        # Initialize output
        output = {}
        
        if module == 'my_protocol_dashboard':
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(MyProtocol.tags, ','), 
                    ','
                )))
            ).where(MyProtocol.org_id == org_id).distinct()
            
            tags_result = await db.execute(tags_query)
            unique_tags = [tag[0] for tag in tags_result.fetchall()]
            
            output = {
                 'tags': unique_tags,
                'status' : [
                    { 'value': 'draft'          , 'label': 'Draft' },
                    { 'value': 'in_progress'    , 'label': 'In Progress'},
                    { 'value': 'in_review'      , 'label': 'In Review'},
                    { 'value': 'approved'       , 'label': 'Approved'},
                    { 'value': 'finalized'      , 'label': 'Finalized'},
                    { 'value': 'archived'       , 'label': 'Archived'}
                ]
            }

        elif module == 'my_trials_dashboard':
            # Get unique tags from trials for the organization
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(MyTrials.tags, ','), 
                    ','
                )))
            ).where(MyTrials.org_id == org_id).distinct()
            
            tags_result = await db.execute(tags_query)
            unique_tags = [tag[0] for tag in tags_result.fetchall() if tag[0] and tag[0].strip()]
            
            output = {
                'tags': sorted(unique_tags),  # Sort tags alphabetically
                'status': [
                    {'value': status.value, 'label': status.value.replace('_', ' ').title()}
                    for status in MyTrialsStatus
                ]
            }

        elif module == 'site_selection':
            # Get unique tags from site selections for the organization
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(MySiteSelection.tags, ','), 
                    ','
                )))
            ).where(MySiteSelection.org_id == org_id).distinct()
            
            tags_result = await db.execute(tags_query)
            unique_tags = [tag[0] for tag in tags_result.fetchall() if tag[0] and tag[0].strip()]
            
            output = {
                'tags': sorted(unique_tags),  # Sort tags alphabetically
                'status': [
                    {'value': status.value, 'label': status.value.replace('_', ' ').title()}
                    for status in SiteSelectionStatus
                ]
            }

        elif module == 'site_selection_dashboard':
            # Get unique tags from site selection sites for the organization
            # Join with MySiteSelection to filter by org_id
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(MySiteSelectionSites.tags, ','), 
                    ','
                )))
            ).select_from(
                MySiteSelectionSites.__table__.join(
                    MySiteSelection.__table__, 
                    MySiteSelectionSites.site_selection_id == MySiteSelection.id
                )
            ).where(MySiteSelection.org_id == org_id).distinct()
            
            tags_result = await db.execute(tags_query)
            unique_tags = [tag[0] for tag in tags_result.fetchall() if tag[0] and tag[0].strip()]
            
            output = {
                'tags': sorted(unique_tags),  # Sort tags alphabetically
                'status': [
                    {'value': status.value, 'label': status.value.replace('_', ' ').title()}
                    for status in SiteStatus
                ]
            }

        elif module == 'site_feasibility_dashboard':
            # Get unique tags from site feasibility for the organization
            # Join with MySiteSelection to filter by org_id
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(SiteSelectionActivity.tags, ','), 
                    ','
                )))
            ).select_from(
                SiteSelectionActivity.__table__.join(
                    MySiteSelectionSites.__table__, 
                    SiteSelectionActivity.site_selection_site_id == MySiteSelectionSites.id
                    ).join(
                    MySiteSelection.__table__, 
                    MySiteSelectionSites.site_selection_id == MySiteSelection.id
                )
            ).where(MySiteSelection.org_id == org_id).distinct()
            
            tags_result = await db.execute(tags_query)
            unique_tags = [tag[0] for tag in tags_result.fetchall() if tag[0] and tag[0].strip()]

            # Get unique activity types from site activity table for the organization
            # Join with MySiteSelection to filter by org_id
            activity_query = select(
                func.lower(SiteSelectionActivity.activity_type),
            ).select_from(
                SiteSelectionActivity.__table__.join(
                    MySiteSelectionSites.__table__,
                    SiteSelectionActivity.site_selection_site_id == MySiteSelectionSites.id
                ).join(
                    MySiteSelection.__table__,
                    MySiteSelectionSites.site_selection_id == MySiteSelection.id
                )
            ).where(MySiteSelection.org_id == org_id).distinct()

            activity_result = await db.execute(activity_query)
            unique_activity_types = [activity[0] for activity in activity_result.fetchall() if activity[0] and activity[0].strip()]

            output = {
                'tags': sorted(unique_tags),  # Sort tags alphabetically
                'activity_type': sorted(unique_activity_types),  # Sort activity types alphabetically
                'priority': [
                    {'value': priority.value, 'label': priority.value.replace('_', ' ').title()}
                    for priority in PriorityType
                ],
            }

        elif module == 'sections_dashboard':
            if not form.deliverable_id:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="deliverable_id is required for sections_dashboard",
                    data=None
                )

            # Build the expression for flattening and lowering tags
            flattened_tags = func.array_to_string(SectionList.tags, ',', '')
            unnested_tags = func.unnest(func.string_to_array(flattened_tags, ','))
            lowered_tags = func.lower(unnested_tags)

            # Build the query
            stmt = select(lowered_tags).distinct().where(
                SectionList.deliverable_id == form.deliverable_id
            )

            # Execute the query asynchronously
            result = await db.execute(stmt)
            unique_tags = [row[0] for row in result.fetchall()]

            output = {
                'tags': unique_tags,
                'status': [
                    {'value': status.value, 'label': status.value.replace('_', ' ').title()}
                    for status in SectionStatus
                ],
                'section_types': [
                    {'value': section_type.value, 'label': section_type.value.replace('_', ' '.title())}
                    for section_type in SectionType
                ]
            }

        elif module == 'knowledge_base_dashboard':
            if not form.deliverable_id:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="deliverable_id is required for knowledge_base_dashboard",
                    data=None
                )

            # Get unique tags from knowledge base for the protocol
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(KnowledgeBase.tags, ','), 
                    ','
                )))
            ).where(
                KnowledgeBase.deliverable_id == form.deliverable_id,
                KnowledgeBase.is_active == True
            ).distinct()
            
            tags_result = await db.execute(tags_query)
            unique_tags = [tag[0] for tag in tags_result.fetchall() if tag[0] and tag[0].strip()]

            output = {
                'tags': sorted(unique_tags),  # Sort tags alphabetically
            }

        elif module == 'content_sections':
            if not form.deliverable_id:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="deliverable_id is required for content_sections",
                    data=None
                )

            # Get deliverable to determine content sections
            from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
            deliverable_query = select(MyTrialsDeliverables).where(
                MyTrialsDeliverables.id == form.deliverable_id
            )
            deliverable_result = await db.execute(deliverable_query)
            deliverable = deliverable_result.scalar_one_or_none()
            
            if not deliverable:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Deliverable not found",
                    data=None
                )
            
            # Get deliverable unique ID to determine content sections
            deliverable_uq_id = deliverable.deliverable_uq_id.value
            
            # Get content sections from central configuration
            content_section_types = DeliverableSectionConfig.get_content_sections_with_labels(deliverable_uq_id)
            
            output = {
                'content_section_types': content_section_types,
                'deliverable_type': deliverable_uq_id
            }

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Filter values retrieved successfully",
            data=output
        )

    except Exception as e:
        logger.error(f"Error in general filter values handler: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving filter values: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    # Test my_protocol_dashboard
    request_protocol = GeneralFilterValuesForm(
        module="my_protocol_dashboard",
        active_org_id=1,
    )
    
    # Test my_trials_dashboard
    request_my_trials = GeneralFilterValuesForm(
        module="my_trials_dashboard",
        active_org_id=1,
    )
    
    # Test site_selection (for site selections)
    request_site_selection = GeneralFilterValuesForm(
        module="site_selection",
        active_org_id=1,
    )
    
    # Test site_selection_dashboard (for sites within site selections)
    request_site_selection_dashboard = GeneralFilterValuesForm(
        module="site_selection_dashboard",
        active_org_id=1,
    )

    # Test site_feasibility_dashboard (for sites within site selections)
    request_site_feasibility_dashboard = GeneralFilterValuesForm(
        module="site_feasibility_dashboard",
        active_org_id=1,
    )
    
    # Test knowledge_base_dashboard
    request_knowledge_base_dashboard = GeneralFilterValuesForm(
        module="knowledge_base_dashboard",
        active_org_id=1,
        deliverable_id=1,
    )
    
    # Test content_sections for protocol
    request_content_sections_protocol = GeneralFilterValuesForm(
        module="content_sections",
        active_org_id=1,
        deliverable_id=3,  # protocol
    )
    
    # Test content_sections for CSR
    request_content_sections_csr = GeneralFilterValuesForm(
        module="content_sections",
        active_org_id=1,
        deliverable_id=10,  # CSR
    )
    
    
    print("Testing my_protocol_dashboard:")
    result = test_handler(handler, request_protocol, stage='dev')
    print(result)
    
    print("\nTesting my_trials_dashboard:")
    result = test_handler(handler, request_my_trials, stage='dev')
    print(result)
    
    print("\nTesting site_selection:")
    result = test_handler(handler, request_site_selection, stage='dev')
    print(result)
    
    print("\nTesting site_selection_dashboard:")
    result = test_handler(handler, request_site_selection_dashboard, stage='dev')
    print(result)

    print("\nTesting site_feasibility_dashboard:")
    result = test_handler(handler, request_site_feasibility_dashboard, stage='dev')
    print(result)
    
    print("\nTesting knowledge_base_dashboard:")
    result = test_handler(handler, request_knowledge_base_dashboard, stage='dev')
    print(result)
    
    print("\nTesting content_sections (protocol):")
    result = test_handler(handler, request_content_sections_protocol, stage='dev')
    print(result)
    
    print("\nTesting content_sections (CSR):")
    result = test_handler(handler, request_content_sections_csr, stage='dev')
    print(result)