"""
Section mapping between database SectionType and protocol template sections
Maps DB sections to the appropriate BaseModel sections in the protocol template
"""

from typing import Dict, Type, Optional
from common.sqlalchemy_models.my_trials._general.enum import SectionType
from my_trials.generate.generate_protocol_template import (
    Section_ObjectivesEndpoints,
    Section_StudyDesign,
    Section_EligibilityCriteria,
    Section_StudyIntervention,
    Section_ScheduleOfActivities,
    Section_StatisticalConsiderations,

)


# Mapping from DB SectionType to protocol template section classes
SECTION_TYPE_TO_TEMPLATE_MAP: Dict[SectionType, tuple[int, Type]] = {
    # Protocol sections (only these are currently in DB)
    SectionType.OBJECTIVES_ENDPOINTS: Section_ObjectivesEndpoints,
    SectionType.STUDY_DESIGN: Section_StudyDesign,
    SectionType.ELIGIBILITY_CRITERIA: Section_EligibilityCriteria,
    SectionType.STUDY_INTERVENTION: Section_StudyIntervention,
    SectionType.SCHEDULE_ACTIVITIES: Section_ScheduleOfActivities,
    SectionType.STATISTICAL_CONSIDERATIONS:Section_StatisticalConsiderations,
}


# No default sections - we only generate sections that exist in DB
DEFAULT_SECTIONS = {}


def get_template_section_class(section_type: SectionType) -> Optional[tuple[int, Type]]:
    """
    Get the template section class and number for a given DB section type
    
    Args:
        section_type: Database SectionType enum
        
    Returns:
        Tuple of (section_number, section_class) or None if not mapped
    """
    return SECTION_TYPE_TO_TEMPLATE_MAP.get(section_type)


