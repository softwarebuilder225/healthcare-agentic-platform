"""
Section mapping between database SectionType and protocol template sections
Maps DB sections to the appropriate BaseModel sections in the protocol template
"""

from typing import Dict, Type, Optional
from common.sqlalchemy_models.my_trials._general.enum import SectionType
from my_trials.generate.generate_protocol_template import (
    Section1_ObjectivesEndpoints,
    Section2_StudyDesign,
    Section3_EligibilityCriteria,
    Section4_StudyIntervention,
    Section5_ScheduleOfActivities,
    Section6_StatisticalConsiderations,

)


# Mapping from DB SectionType to protocol template section classes
SECTION_TYPE_TO_TEMPLATE_MAP: Dict[SectionType, tuple[int, Type]] = {
    # Protocol sections (only these are currently in DB)
    SectionType.OBJECTIVES_ENDPOINTS: (1, Section1_ObjectivesEndpoints),
    SectionType.STUDY_DESIGN: (2, Section2_StudyDesign),
    SectionType.ELIGIBILITY_CRITERIA: (3, Section3_EligibilityCriteria),
    SectionType.STUDY_INTERVENTION: (4, Section4_StudyIntervention),
    SectionType.SCHEDULE_ACTIVITIES: (5, Section5_ScheduleOfActivities),
    SectionType.STATISTICAL_CONSIDERATIONS: (6, Section6_StatisticalConsiderations),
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


def get_section_display_name(section_number: int) -> str:
    """Get display name for section number (currently only DB sections)"""
    section_names = {
        1: "OBJECTIVES AND ENDPOINTS",
        2: "STUDY DESIGN",
        3: "ELIGIBILITY CRITERIA",
        4: "STUDY INTERVENTION",
        5: "SCHEDULE OF ACTIVITIES",
        6: "STATISTICAL CONSIDERATIONS",
    }
    return section_names.get(section_number, f"SECTION {section_number}")
