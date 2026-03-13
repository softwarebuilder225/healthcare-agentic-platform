import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.models.api_models import StandardResponse, ResponseStatus
from common.permissions.permission_checker import PermissionChecker
from common.models.deliverable_models import DeliverableSectionConfig
from common.sqlalchemy_models.my_trials._main.enum import SectionStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
from common.sqlalchemy_models.my_trials._main.knowledge_base import KnowledgeBase, KnowledgeBaseSource, KnowledgeBaseAssociations
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelectionSites, SiteSelectionActivity
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteSelectionStatus, SiteStatus, PriorityType
from common.sqlalchemy_models.my_trials._main.enum import TrialStatus, SectionType
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub

logger = logging.getLogger(__name__)


class GeneralFilterValuesForm(BaseModel):
    """Request model for general filter values"""
    module              : str = Field(..., description="Module name to get filter values for")
    active_org_id       : Optional[int] = Field(None, description="Active organization ID")
    user_id             : Optional[int] = Field(None, description="User ID")
    trial_id            : Optional[int] = Field(None, description="Trial ID to filter by")
    deliverable_id      : Optional[int] = Field(None, description="Selected Deliverable ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "module"            : "trial_finder_dashboard",
                "active_org_id"     : 1,
            }
        }
    }


async def handler(form: GeneralFilterValuesForm, db_m: WebsiteDB, db_t: PortalDB):
    """FastAPI async handler for general filter values"""
    try:
        org_id = form.active_org_id
        module = form.module

        # Use portal DB for my_trials / site_selection modules, website DB for all others
        _portal_modules = {
            'my_trials_dashboard',
            'content_sections',
            'knowledge_base_dashboard',
            'site_selection',
            'site_selection_dashboard',
            'site_feasibility_dashboard',
            'data_hub_dashboard',
        }
        db = db_t if module in _portal_modules else db_m
        
        # Initialize output
        output = {}

        if module == 'my_trials_dashboard':
            # Resolve accessible trial IDs for this user (KScribe module)
            checker = PermissionChecker(db)
            from common.sqlalchemy_models.my_trials._main.enum import ModuleType
            accessible_trial_ids = await checker.get_accessible_trial_ids(
                user_id=form.user_id,
                org_id=org_id,
                module_type=ModuleType.KSCRIBE,
            )

            # Get unique tags from accessible trials, optionally filtered by a specific trial_id
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(MyTrial.tags, ','),
                    ','
                )))
            ).where(MyTrial.id.in_(accessible_trial_ids))

            if form.trial_id:
                tags_query = tags_query.where(MyTrial.id == form.trial_id)

            tags_query = tags_query.distinct()

            tags_result = await db.execute(tags_query)
            unique_tags = [tag[0] for tag in tags_result.fetchall() if tag[0] and tag[0].strip()]

            # Get unique trial_identifiers
            trial_identifiers_query = select(
                func.unnest(MyTrial.trial_identifiers)
            ).where(MyTrial.id.in_(accessible_trial_ids)).distinct()
            trial_identifiers_result = await db.execute(trial_identifiers_query)
            unique_trial_identifiers = sorted([v[0] for v in trial_identifiers_result.fetchall() if v[0] and v[0].strip()])

            # Get unique conditions
            conditions_query = select(
                func.lower(func.unnest(MyTrial.conditions))
            ).where(MyTrial.id.in_(accessible_trial_ids)).distinct()
            conditions_result = await db.execute(conditions_query)
            unique_conditions = sorted([v[0] for v in conditions_result.fetchall() if v[0] and v[0].strip()])

            # Get unique interventions
            interventions_query = select(
                func.lower(func.unnest(MyTrial.interventions))
            ).where(MyTrial.id.in_(accessible_trial_ids)).distinct()
            interventions_result = await db.execute(interventions_query)
            unique_interventions = sorted([v[0] for v in interventions_result.fetchall() if v[0] and v[0].strip()])

            # Get unique primary_sponsors
            primary_sponsors_query = select(
                func.lower(func.unnest(MyTrial.primary_sponsors))
            ).where(MyTrial.id.in_(accessible_trial_ids)).distinct()
            primary_sponsors_result = await db.execute(primary_sponsors_query)
            unique_primary_sponsors = sorted([v[0] for v in primary_sponsors_result.fetchall() if v[0] and v[0].strip()])

            # Get unique all_sponsors
            all_sponsors_query = select(
                func.lower(func.unnest(MyTrial.all_sponsors))
            ).where(MyTrial.id.in_(accessible_trial_ids)).distinct()
            all_sponsors_result = await db.execute(all_sponsors_query)
            unique_all_sponsors = sorted([v[0] for v in all_sponsors_result.fetchall() if v[0] and v[0].strip()])

            output = {
                'tags': sorted(unique_tags),
                'trial_identifiers': unique_trial_identifiers,
                'conditions': unique_conditions,
                'interventions': unique_interventions,
                'primary_sponsors': unique_primary_sponsors,
                'all_sponsors': unique_all_sponsors,
                'status': [
                    {'value': status.value, 'label': status.value.replace('_', ' ').title()}
                    for status in TrialStatus
                ]
            }

        elif module == 'site_selection':
            # Get accessible trial IDs for this org/user
            checker = PermissionChecker(db)
            from common.sqlalchemy_models.my_trials._main.enum import ModuleType
            accessible_trial_ids = await checker.get_accessible_trial_ids(
                user_id=form.user_id,
                org_id=org_id,
                module_type=ModuleType.SITE_SELECTION,
            )

            # Get unique tags from accessible trials
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(MyTrial.tags, ','),
                    ','
                )))
            ).where(MyTrial.id.in_(accessible_trial_ids)).distinct()

            tags_result = await db.execute(tags_query)
            unique_tags = sorted([tag[0] for tag in tags_result.fetchall() if tag[0] and tag[0].strip()])

            output = {
                'tags': unique_tags,
                'status': [
                    {'value': status.value, 'label': status.value.replace('_', ' ').title()}
                    for status in SiteSelectionStatus
                ]
            }

        elif module == 'site_selection_dashboard':
            # Get accessible trial IDs for this org/user
            checker = PermissionChecker(db)
            from common.sqlalchemy_models.my_trials._main.enum import ModuleType
            accessible_trial_ids = await checker.get_accessible_trial_ids(
                user_id=form.user_id,
                org_id=org_id,
                module_type=ModuleType.SITE_SELECTION,
            )

            # Get unique tags from MySiteSelectionSites scoped to accessible trials
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(MySiteSelectionSites.tags, ','),
                    ','
                )))
            ).where(MySiteSelectionSites.trial_id.in_(accessible_trial_ids))

            if form.trial_id:
                tags_query = tags_query.where(MySiteSelectionSites.trial_id == form.trial_id)

            tags_query = tags_query.distinct()

            tags_result = await db.execute(tags_query)
            unique_tags = sorted([tag[0] for tag in tags_result.fetchall() if tag[0] and tag[0].strip()])

            output = {
                'tags': unique_tags,
                'status': [
                    {'value': status.value, 'label': status.value.replace('_', ' ').title()}
                    for status in SiteStatus
                ]
            }

        elif module == 'site_feasibility_dashboard':
            # Get accessible trial IDs for this org/user
            checker = PermissionChecker(db)
            from common.sqlalchemy_models.my_trials._main.enum import ModuleType
            accessible_trial_ids = await checker.get_accessible_trial_ids(
                user_id=form.user_id,
                org_id=org_id,
                module_type=ModuleType.SITE_SELECTION,
            )

            # Shared join: SiteSelectionActivity → MySiteSelectionSites
            activity_site_join = (
                SiteSelectionActivity.__table__.join(
                    MySiteSelectionSites.__table__,
                    SiteSelectionActivity.site_selection_site_id == MySiteSelectionSites.id
                )
            )
            if form.trial_id:
                trial_filter = MySiteSelectionSites.trial_id == form.trial_id
            else:
                trial_filter = MySiteSelectionSites.trial_id.in_(accessible_trial_ids)

            # Get unique tags
            tags_query = select(
                func.lower(func.unnest(func.string_to_array(
                    func.array_to_string(SiteSelectionActivity.tags, ','),
                    ','
                )))
            ).select_from(activity_site_join).where(trial_filter).distinct()

            tags_result = await db.execute(tags_query)
            unique_tags = sorted([tag[0] for tag in tags_result.fetchall() if tag[0] and tag[0].strip()])

            # Get unique activity types
            activity_query = select(
                func.lower(SiteSelectionActivity.activity_type),
            ).select_from(activity_site_join).where(trial_filter).distinct()

            activity_result = await db.execute(activity_query)
            unique_activity_types = sorted([a[0] for a in activity_result.fetchall() if a[0] and a[0].strip()])

            output = {
                'tags': unique_tags,
                'activity_type': unique_activity_types,
                'priority': [
                    {'value': priority.value, 'label': priority.value.replace('_', ' ').title()}
                    for priority in PriorityType
                ],
            }

        elif module == 'knowledge_base_dashboard':
            if not form.deliverable_id:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="deliverable_id is required for knowledge_base_dashboard",
                    data=None
                )

            # Get unique source types from knowledge base for the deliverable
            sources_query = select(
                KnowledgeBaseSource.source_type
            ).select_from(
                KnowledgeBaseAssociations.__table__.join(
                    KnowledgeBase.__table__,
                    KnowledgeBaseAssociations.knowledge_base_id == KnowledgeBase.id
                ).join(
                    KnowledgeBaseSource.__table__,
                    KnowledgeBase.id == KnowledgeBaseSource.knowledge_base_id
                )
            ).where(
                KnowledgeBaseAssociations.deliverable_id == form.deliverable_id
            ).distinct()

            sources_result = await db.execute(sources_query)
            unique_sources = sorted([
                s[0].value if hasattr(s[0], 'value') else s[0]
                for s in sources_result.fetchall() if s[0]
            ])

            # Get unique tags from knowledge base associations for the deliverable
            tags_query = select(
                func.lower(func.unnest(KnowledgeBaseAssociations.tags))
            ).where(
                KnowledgeBaseAssociations.deliverable_id == form.deliverable_id
            ).distinct()

            tags_result = await db.execute(tags_query)
            unique_tags = sorted([tag[0] for tag in tags_result.fetchall() if tag[0] and tag[0].strip()])

            output = {
                'sources': unique_sources,
                'tags': unique_tags,
            }

        elif module == 'content_sections':
            if not form.deliverable_id:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="deliverable_id is required for content_sections",
                    data=None
                )

            # Get deliverable to determine content sections
            from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable
            deliverable_query = select(MyTrialDeliverable).where(
                MyTrialDeliverable.id == form.deliverable_id
            )
            deliverable_result = await db.execute(deliverable_query)
            deliverable = deliverable_result.scalar_one_or_none()
            
            if not deliverable:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Deliverable not found",
                    data=None
                )
            
            # Get deliverable type to determine content sections
            deliverable_uq_id = deliverable.deliverable_type.value
            
            # Get content sections from central configuration
            content_section_types = DeliverableSectionConfig.get_content_sections_with_labels(deliverable_uq_id)
            
            output = {
                'content_section_types': content_section_types,
                'deliverable_type': deliverable_uq_id
            }

        elif module == 'data_hub_dashboard':
            if not form.trial_id:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="trial_id is required for data_hub_dashboard",
                    data=None
                )

            # Unique categories
            categories_result = await db.execute(
                select(MyTrialDataHub.category)
                .where(
                    MyTrialDataHub.trial_id == form.trial_id,
                    MyTrialDataHub.category.isnot(None),
                )
                .distinct()
                .order_by(MyTrialDataHub.category)
            )
            unique_categories = [
                row[0] for row in categories_result.fetchall()
                if row[0] and row[0].strip()
            ]

            # Unique sources
            sources_result = await db.execute(
                select(MyTrialDataHub.source)
                .where(
                    MyTrialDataHub.trial_id == form.trial_id,
                    MyTrialDataHub.source.isnot(None),
                )
                .distinct()
                .order_by(MyTrialDataHub.source)
            )
            unique_sources = [
                row[0] for row in sources_result.fetchall()
                if row[0] and row[0].strip()
            ]

            # Unique file_types
            file_types_result = await db.execute(
                select(MyTrialDataHub.file_type)
                .where(
                    MyTrialDataHub.trial_id == form.trial_id,
                    MyTrialDataHub.file_type.isnot(None),
                )
                .distinct()
                .order_by(MyTrialDataHub.file_type)
            )
            unique_file_types = [
                row[0] for row in file_types_result.fetchall()
                if row[0] and row[0].strip()
            ]

            # Unique tags (unnest ARRAY column)
            tags_result = await db.execute(
                select(func.lower(func.unnest(MyTrialDataHub.tags)))
                .where(MyTrialDataHub.trial_id == form.trial_id)
                .distinct()
            )
            unique_tags = sorted([
                row[0] for row in tags_result.fetchall()
                if row[0] and row[0].strip()
            ])

            output = {
                'categories': unique_categories,
                'sources': unique_sources,
                'file_types': unique_file_types,
                'tags': unique_tags,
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
    import asyncio, os
    os.environ['STAGE'] = 'dev'
    os.environ['TYPE'] = 'portal'  # Needed to initialise portal DB session factory

    from common.db.multi_db_session import get_multi_db
    from common.cache.redis_config import get_redis_client

    async def run():
        async for db_m in get_multi_db('website'):
            async for db_t in get_multi_db('portal'):

                # Test my_trials_dashboard
                request_my_trials = GeneralFilterValuesForm(
                    module="my_trials_dashboard",
                    active_org_id=1,
                    user_id=1,
                )
                print("\nTesting my_trials_dashboard:")
                result = await handler(request_my_trials, db_m, db_t)
                print(result)

                # Test site_selection
                request_site_selection = GeneralFilterValuesForm(
                    module="site_selection",
                    active_org_id=1,
                )
                print("\nTesting site_selection:")
                result = await handler(request_site_selection, db_m, db_t)
                print(result)

                # Test site_selection_dashboard
                request_site_selection_dashboard = GeneralFilterValuesForm(
                    module="site_selection_dashboard",
                    active_org_id=1,
                )
                print("\nTesting site_selection_dashboard:")
                result = await handler(request_site_selection_dashboard, db_m, db_t)
                print(result)

                # Test site_feasibility_dashboard
                request_site_feasibility_dashboard = GeneralFilterValuesForm(
                    module="site_feasibility_dashboard",
                    active_org_id=1,
                )
                print("\nTesting site_feasibility_dashboard:")
                result = await handler(request_site_feasibility_dashboard, db_m, db_t)
                print(result)

                # Test knowledge_base_dashboard
                request_knowledge_base_dashboard = GeneralFilterValuesForm(
                    module="knowledge_base_dashboard",
                    active_org_id=1,
                    deliverable_id=1,
                )
                print("\nTesting knowledge_base_dashboard:")
                result = await handler(request_knowledge_base_dashboard, db_m, db_t)
                print(result)

                # Test content_sections for protocol
                request_content_sections_protocol = GeneralFilterValuesForm(
                    module="content_sections",
                    active_org_id=1,
                    deliverable_id=3,  # protocol
                )
                print("\nTesting content_sections (protocol):")
                result = await handler(request_content_sections_protocol, db_m, db_t)
                print(result)

                # Test content_sections for CSR
                request_content_sections_csr = GeneralFilterValuesForm(
                    module="content_sections",
                    active_org_id=1,
                    deliverable_id=10,  # CSR
                )
                print("\nTesting content_sections (CSR):")
                result = await handler(request_content_sections_csr, db_m, db_t)
                print(result)

                # Test data_hub_dashboard
                request_data_hub_dashboard = GeneralFilterValuesForm(
                    module="data_hub_dashboard",
                    active_org_id=1,
                    user_id=41,
                    trial_id=5,
                )
                print("\nTesting data_hub_dashboard:")
                result = await handler(request_data_hub_dashboard, db_m, db_t)
                print(result)

    asyncio.run(run())