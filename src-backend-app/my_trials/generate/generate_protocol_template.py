"""
Clinical Trial Protocol Template Models
Contains only the 6 protocol sections currently in database

This follows a flexible structure:
- Para (Paragraph): Building block with title, content, images, tables
- SubSection: Collection of paragraphs
- Section: Collection of subsections with some predefined required ones
"""

from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any, Literal
from datetime import date


# ==================== BASE BUILDING BLOCKS ====================

class ImageElement(BaseModel):
    """Image/Figure in the document"""
    caption: Optional[str] = None
    image_data: Optional[bytes] = None
    image_path: Optional[str] = None
    format: Literal["png", "jpg", "jpeg", "svg", "gif"] = "png"
    alt_text: Optional[str] = None
    width: Optional[int] = None  # in pixels or DXA
    height: Optional[int] = None


class TableElement(BaseModel):
    """Table in the document"""
    caption: Optional[str] = None
    headers: List[str] = Field(default_factory=list)
    rows: List[List[str]] = Field(default_factory=list)
    footnotes: Optional[List[str]] = None
    style: Optional[str] = None  # "striped", "bordered", etc.


class Para(BaseModel):
    """
    Basic paragraph building block
    Can contain title, content, and optional visual elements
    """
    title: Optional[str] = None  # e.g., "2.1 Disease Background"
    content: str  # Main text content
    images: List[ImageElement] = Field(default_factory=list)
    tables: List[TableElement] = Field(default_factory=list)
    
    # Optional formatting hints
    is_bulleted_list: bool = False
    is_numbered_list: bool = False
    indent_level: int = 0


class SubSection(BaseModel):
    """
    SubSection containing multiple paragraphs
    e.g., "2.1 Disease Background", "2.2 Current Standard of Care"
    """
    number: Optional[str] = None  # e.g., "2.1"
    title: Optional[str] = None  # e.g., "Disease Background"
    paragraphs: List[Para] = Field(default_factory=list)


# ==================== SECTION 1: OBJECTIVES AND ENDPOINTS ====================

class Section1_ObjectivesEndpoints(BaseModel):
    """
    Section 1: Objectives and Endpoints (DB mapped)
    Defines study objectives and corresponding endpoints
    """
    
    # Predefined required subsections
    primary_objective: SubSection = Field(
        default_factory=lambda: SubSection(
            number="1.1",
            title="PRIMARY OBJECTIVE",
            paragraphs=[]
        ),
        description="Primary study objective"
    )
    
    primary_endpoint: SubSection = Field(
        default_factory=lambda: SubSection(
            number="1.2",
            title="PRIMARY ENDPOINT",
            paragraphs=[]
        ),
        description="Primary efficacy endpoint"
    )
    
    secondary_objectives: SubSection = Field(
        default_factory=lambda: SubSection(
            number="1.3",
            title="SECONDARY OBJECTIVES",
            paragraphs=[]
        ),
        description="Secondary study objectives"
    )
    
    secondary_endpoints: SubSection = Field(
        default_factory=lambda: SubSection(
            number="1.4",
            title="SECONDARY ENDPOINTS",
            paragraphs=[]
        ),
        description="Secondary endpoints including efficacy, safety, PRO, biomarkers"
    )
    
    exploratory_endpoints: Optional[SubSection] = Field(
        default_factory=lambda: SubSection(
            number="1.5",
            title="EXPLORATORY ENDPOINTS",
            paragraphs=[]
        ),
        description="Exploratory endpoints"
    )
    
    # Flexible additional subsections
    additional_subsections: List[SubSection] = Field(
        default_factory=list
    )
    
    def get_all_subsections(self) -> List[SubSection]:
        """Get all subsections in order"""
        base = [
            self.primary_objective,
            self.primary_endpoint,
            self.secondary_objectives,
            self.secondary_endpoints
        ]
        if self.exploratory_endpoints:
            base.append(self.exploratory_endpoints)
        return base + self.additional_subsections


# ==================== SECTION 2: STUDY DESIGN ====================

class Section2_StudyDesign(BaseModel):
    """
    Section 2: Study Design (DB mapped)
    Comprehensive study design details including design, population, randomization, etc.
    """
    
    # Predefined required subsections
    overall_study_design: SubSection = Field(
        default_factory=lambda: SubSection(
            number="2.1",
            title="Overall Study Design",
            paragraphs=[]
        ),
        description="High-level study design overview"
    )
    
    scientific_rationale: SubSection = Field(
        default_factory=lambda: SubSection(
            number="2.2",
            title="Scientific Rationale for Study Design",
            paragraphs=[]
        ),
        description="Justification for design choices"
    )
    
    study_population_setting: SubSection = Field(
        default_factory=lambda: SubSection(
            number="2.3",
            title="Study Population and Setting",
            paragraphs=[]
        ),
        description="Target population and study sites"
    )
    
    randomization_stratification: SubSection = Field(
        default_factory=lambda: SubSection(
            number="2.4",
            title="Randomization and Stratification",
            paragraphs=[]
        ),
        description="Randomization method and stratification factors"
    )
    
    treatment_arms: SubSection = Field(
        default_factory=lambda: SubSection(
            number="2.5",
            title="Treatment Arms",
            paragraphs=[]
        ),
        description="Description of experimental and control arms"
    )
    
    sample_size: SubSection = Field(
        default_factory=lambda: SubSection(
            number="2.6",
            title="Sample Size and Statistical Considerations",
            paragraphs=[]
        ),
        description="Sample size justification and key assumptions"
    )
    
    # Optional but common subsections
    study_schema: Optional[SubSection] = Field(
        default_factory=lambda: SubSection(
            number="2.7",
            title="Study Schema",
            paragraphs=[]
        ),
        description="Visual study flow diagram"
    )
    
    adaptive_design_features: Optional[SubSection] = Field(
        default=None,
        description="Adaptive features like interim analyses"
    )
    
    study_conduct: Optional[SubSection] = Field(
        default=None,
        description="Study conduct and quality assurance"
    )
    
    # Flexible additional subsections
    additional_subsections: List[SubSection] = Field(
        default_factory=list
    )
    
    def get_all_subsections(self) -> List[SubSection]:
        """Get all subsections in order"""
        base = [
            self.overall_study_design,
            self.scientific_rationale,
            self.study_population_setting,
            self.randomization_stratification,
            self.treatment_arms,
            self.sample_size
        ]
        
        if self.study_schema:
            base.append(self.study_schema)
        if self.adaptive_design_features:
            base.append(self.adaptive_design_features)
        if self.study_conduct:
            base.append(self.study_conduct)
        
        return base + self.additional_subsections


# ==================== SECTION 3: ELIGIBILITY CRITERIA ====================

class Section3_EligibilityCriteria(BaseModel):
    """
    Section 3: Eligibility Criteria (DB mapped)
    Inclusion and exclusion criteria for study participation
    """
    
    # Predefined required subsections
    inclusion_criteria: SubSection = Field(
        default_factory=lambda: SubSection(
            number="3.1",
            title="Inclusion Criteria",
            paragraphs=[]
        ),
        description="Criteria that patients must meet to enroll"
    )
    
    exclusion_criteria: SubSection = Field(
        default_factory=lambda: SubSection(
            number="3.2",
            title="Exclusion Criteria",
            paragraphs=[]
        ),
        description="Criteria that prevent patient enrollment"
    )
    
    # Optional subsections
    screening_procedures: Optional[SubSection] = Field(
        default=None,
        description="Procedures to assess eligibility"
    )
    
    biomarker_assessment: Optional[SubSection] = Field(
        default=None,
        description="Biomarker testing requirements (e.g., Trop-2 H-score)"
    )
    
    # Flexible additional subsections
    additional_subsections: List[SubSection] = Field(
        default_factory=list
    )
    
    def get_all_subsections(self) -> List[SubSection]:
        """Get all subsections in order"""
        base = [self.inclusion_criteria, self.exclusion_criteria]
        
        if self.screening_procedures:
            base.append(self.screening_procedures)
        if self.biomarker_assessment:
            base.append(self.biomarker_assessment)
        
        return base + self.additional_subsections


# ==================== SECTION 4: STUDY INTERVENTION ====================

class Section4_StudyIntervention(BaseModel):
    """
    Section 4: Study Intervention (DB mapped)
    Details about investigational product, control, dosing, administration
    """
    
    # Predefined required subsections
    investigational_product: SubSection = Field(
        default_factory=lambda: SubSection(
            number="4.1",
            title="Investigational Product",
            paragraphs=[]
        ),
        description="Description of investigational drug/device"
    )
    
    control_treatment: SubSection = Field(
        default_factory=lambda: SubSection(
            number="4.2",
            title="Control Treatment",
            paragraphs=[]
        ),
        description="Description of control/comparator"
    )
    
    dose_administration: SubSection = Field(
        default_factory=lambda: SubSection(
            number="4.3",
            title="Dose and Administration",
            paragraphs=[]
        ),
        description="Dosing regimen and administration details"
    )
    
    concomitant_medications: SubSection = Field(
        default_factory=lambda: SubSection(
            number="4.4",
            title="Concomitant Medications",
            paragraphs=[]
        ),
        description="Allowed and prohibited concomitant medications"
    )
    
    # Optional subsections
    dose_modifications: Optional[SubSection] = Field(
        default=None,
        description="Dose reduction and delay criteria"
    )
    
    treatment_discontinuation: Optional[SubSection] = Field(
        default=None,
        description="Criteria for treatment discontinuation"
    )
    
    drug_supply: Optional[SubSection] = Field(
        default=None,
        description="Drug supply, storage, and accountability"
    )
    
    # Flexible additional subsections
    additional_subsections: List[SubSection] = Field(
        default_factory=list
    )
    
    def get_all_subsections(self) -> List[SubSection]:
        """Get all subsections in order"""
        base = [
            self.investigational_product,
            self.control_treatment,
            self.dose_administration,
            self.concomitant_medications
        ]
        
        if self.dose_modifications:
            base.append(self.dose_modifications)
        if self.treatment_discontinuation:
            base.append(self.treatment_discontinuation)
        if self.drug_supply:
            base.append(self.drug_supply)
        
        return base + self.additional_subsections


# ==================== SECTION 5: SCHEDULE OF ACTIVITIES ====================

class Section5_ScheduleOfActivities(BaseModel):
    """Section 5: Schedule of Activities (DB mapped)"""
    
    schedule_table: SubSection = Field(
        default_factory=lambda: SubSection(
            number="5.1",
            title="Schedule of Assessments",
            paragraphs=[]
        ),
        description="Table showing visit schedule and assessments"
    )
    
    additional_subsections: List[SubSection] = Field(default_factory=list)
    
    def get_all_subsections(self) -> List[SubSection]:
        return [self.schedule_table] + self.additional_subsections


# ==================== SECTION 6: STATISTICAL CONSIDERATIONS ====================

class Section6_StatisticalConsiderations(BaseModel):
    """Section 6: Statistical Considerations (DB mapped)"""
    
    sample_size_calculation: SubSection = Field(
        default_factory=lambda: SubSection(
            number="6.1",
            title="Sample Size Calculation",
            paragraphs=[]
        )
    )
    
    analysis_populations: SubSection = Field(
        default_factory=lambda: SubSection(
            number="6.2",
            title="Analysis Populations",
            paragraphs=[]
        )
    )
    
    statistical_methods: SubSection = Field(
        default_factory=lambda: SubSection(
            number="6.3",
            title="Statistical Methods",
            paragraphs=[]
        )
    )
    
    interim_analyses: Optional[SubSection] = None
    handling_missing_data: Optional[SubSection] = None
    
    additional_subsections: List[SubSection] = Field(default_factory=list)
    
    def get_all_subsections(self) -> List[SubSection]:
        base = [self.sample_size_calculation, self.analysis_populations, self.statistical_methods]
        if self.interim_analyses:
            base.append(self.interim_analyses)
        if self.handling_missing_data:
            base.append(self.handling_missing_data)
        return base + self.additional_subsections


# ==================== SIMPLIFIED PROTOCOL TEMPLATE ====================

class ClinicalTrialProtocol(BaseModel):
    """
    Simplified Clinical Trial Protocol Template (DB-mapped sections only)
    Contains only the 6 sections currently in database
    """
    
    # Document metadata
    protocol_number: str
    protocol_version: str
    protocol_date: date
    ind_number: Optional[str] = None
    
    study_title: str
    sponsor: str
    principal_investigator: Optional[str] = None
    medical_monitor: Optional[str] = None
    biostatistician: Optional[str] = None
    
    # Only DB-mapped sections (6 sections)
    section_1_objectives_endpoints: Section1_ObjectivesEndpoints
    section_2_study_design: Section2_StudyDesign
    section_3_eligibility_criteria: Section3_EligibilityCriteria
    section_4_study_intervention: Section4_StudyIntervention
    section_5_schedule_activities: Section5_ScheduleOfActivities
    section_6_statistical: Section6_StatisticalConsiderations
    
    def get_all_sections(self) -> List[tuple[str, Any]]:
        """Get all sections with their titles"""
        return [
            ("1. OBJECTIVES AND ENDPOINTS", self.section_1_objectives_endpoints),
            ("2. STUDY DESIGN", self.section_2_study_design),
            ("3. ELIGIBILITY CRITERIA", self.section_3_eligibility_criteria),
            ("4. STUDY INTERVENTION", self.section_4_study_intervention),
            ("5. SCHEDULE OF ACTIVITIES", self.section_5_schedule_activities),
            ("6. STATISTICAL CONSIDERATIONS", self.section_6_statistical),
        ]
    
    def get_total_subsections(self) -> int:
        """Count total subsections across all sections"""
        total = 0
        for _, section in self.get_all_sections():
            total += len(section.get_all_subsections())
        return total
    
    def get_total_paragraphs(self) -> int:
        """Count total paragraphs across all sections"""
        total = 0
        for _, section in self.get_all_sections():
            for subsection in section.get_all_subsections():
                total += len(subsection.paragraphs)
        return total
