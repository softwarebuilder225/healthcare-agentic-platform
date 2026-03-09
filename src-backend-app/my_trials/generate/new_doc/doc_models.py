"""
doc_models.py

Generic document models for regulatory document generation.

Building blocks
---------------
Para, SubSection, Section       — composable document primitives
ImageElement, TableElement      — embedded media

Generic generation output
--------------------------
DocumentSectionContent          — output type for any section agent run
RenderedDocument                — the assembled document sent to the template filler

Backward-compatible concrete section models (used by template_to_docx fallback)
--------------------------------------------------------------
Section_ObjectivesEndpoints, Section_StudyDesign, Section_EligibilityCriteria,
Section_StudyIntervention, Section_ScheduleOfActivities,
Section_StatisticalConsiderations, ClinicalTrialProtocol
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


# ============================================================================
# BASE BUILDING BLOCKS
# ============================================================================

class Section(BaseModel):
    """Base class for all document sections."""
    model_config = ConfigDict(extra='forbid')

    section_title: str = Field(description="Section title")
    uncertain_fields: List[str] = Field(
        default_factory=list,
        description="Field names whose generated content is uncertain; rendered with yellow highlight in DOCX",
    )


class ImageElement(BaseModel):
    """Image/Figure in the document."""
    model_config = ConfigDict(extra='forbid')

    caption: Optional[str] = None
    image_data: Optional[bytes] = None
    image_path: Optional[str] = None
    format: Literal["png", "jpg", "jpeg", "svg", "gif"] = "png"
    alt_text: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None


class TableElement(BaseModel):
    """Table in the document."""
    model_config = ConfigDict(extra='forbid')

    caption: Optional[str] = None
    headers: List[str] = Field(default_factory=list)
    rows: List[List[str]] = Field(default_factory=list)
    footnotes: Optional[List[str]] = None
    style: Optional[str] = None


class Para(BaseModel):
    """Basic paragraph building block."""
    model_config = ConfigDict(extra='forbid')

    title: Optional[str] = None
    title_number: Optional[str] = Field(
        default=None,
        description="Numbering for the title in format x.1.1 (e.g., 'x.1.1', 'x.2.3') where x represents section number",
    )
    content: Optional[str] = Field(default=None, description="Text content of the paragraph")
    images: Optional[List[ImageElement]] = Field(default_factory=list)
    tables: Optional[List[TableElement]] = Field(default_factory=list)

    is_bulleted_list: bool = False
    is_numbered_list: bool = False
    list_index: Optional[int] = None
    indent_level: int = 0


class SubSection(BaseModel):
    """SubSection containing multiple paragraphs."""
    model_config = ConfigDict(extra='forbid')

    number: Optional[str] = None
    title: Optional[str] = None
    paragraphs: List[Para] = Field(default_factory=list)

    def get_total_images(self) -> int:
        return sum(len(p.images or []) for p in self.paragraphs)

    def get_total_tables(self) -> int:
        return sum(len(p.tables or []) for p in self.paragraphs)


# ============================================================================
# GENERIC SECTION OUTPUT — used by all pipeline section agents
# ============================================================================

class DocumentSectionContent(Section):
    """
    Generic output model for any regulatory document section.

    Section agents use this as their ``output_type`` regardless of the
    section type, making the pipeline fully driven by DB configuration
    rather than hardcoded class registries.

    The LLM populates ``subsections`` with however many sub-topics are
    appropriate for the section, guided by its system prompt and the
    ``section_name`` field.
    """
    model_config = ConfigDict(extra='forbid')

    section_name: str = Field(
        description="Canonical section name as stored in the database (SectionList.title).",
    )
    subsections: List[SubSection] = Field(
        default_factory=list,
        description="Main named subsections for this section, each with paragraphs.",
    )
    additional_subsections: List[SubSection] = Field(
        default_factory=list,
        description="Any supplementary subsections generated beyond the primary ones.",
    )

    def get_all_subsections(self) -> List[SubSection]:
        return self.subsections + self.additional_subsections


# ============================================================================
# RENDERED DOCUMENT — assembled result passed to template filler
# ============================================================================

class RenderedDocument(BaseModel):
    """
    Assembled output of the generation pipeline.

    Carries document-level metadata (for header/footer filling) plus an
    ordered list of generated sections.  The template filler uses the
    section names to semantically match each section against headings in
    the DOCX template.
    """
    model_config = ConfigDict(extra='forbid')

    # ── Document-level metadata (used by header/footer filler) ───────────────
    document_title: Optional[str] = None
    document_number: Optional[str] = None
    document_version: Optional[str] = None
    document_date: Optional[str] = None
    sponsor: Optional[str] = None
    principal_investigator: Optional[str] = None
    medical_monitor: Optional[str] = None
    biostatistician: Optional[str] = None
    ind_number: Optional[str] = None

    # ── Generated sections ────────────────────────────────────────────────────
    sections: List[DocumentSectionContent] = Field(default_factory=list)

    def get_section(self, name: str) -> Optional[DocumentSectionContent]:
        """Case-insensitive section lookup by name."""
        name_lower = name.lower()
        return next((s for s in self.sections if s.section_name.lower() == name_lower), None)

    def sections_dict(self) -> Dict[str, Dict]:
        """Return ``{section_name: model_dump()}`` for all sections."""
        return {s.section_name: s.model_dump(exclude_none=True) for s in self.sections}


# ============================================================================
# BACKWARD-COMPATIBLE CONCRETE SECTION MODELS
# (used by template_to_docx.py programmatic fallback only)
# ============================================================================

class Section_ObjectivesEndpoints(Section):
    """Section: Objectives and Endpoints"""
    model_config = ConfigDict(extra='forbid')

    section_title: str = Field(default="Objectives and Endpoints")

    primary_objectives: SubSection = Field(default_factory=lambda: SubSection(title="Primary Objectives"))
    secondary_objectives: SubSection = Field(default_factory=lambda: SubSection(title="Secondary Objectives"))
    exploratory_objectives: SubSection = Field(default_factory=lambda: SubSection(title="Tertiary/Exploratory Objectives"))
    primary_endpoints: SubSection = Field(default_factory=lambda: SubSection(title="Primary Endpoints"))
    secondary_endpoints: SubSection = Field(default_factory=lambda: SubSection(title="Secondary Endpoints"))
    exploratory_endpoints: SubSection = Field(default_factory=lambda: SubSection(title="Tertiary/Exploratory Endpoints"))
    endpoint_justification: SubSection = Field(default_factory=lambda: SubSection(title="Justification for Endpoints"))
    additional_subsections: List[SubSection] = Field(default_factory=list)

    def get_all_subsections(self) -> List[SubSection]:
        return [
            self.primary_objectives, self.secondary_objectives, self.exploratory_objectives,
            self.primary_endpoints, self.secondary_endpoints, self.exploratory_endpoints,
            self.endpoint_justification,
        ] + self.additional_subsections


class Section_StudyDesign(Section):
    """Section: Study Design"""
    model_config = ConfigDict(extra='forbid')

    section_title: str = Field(default="Study Design")

    overall_design: SubSection = Field(default_factory=lambda: SubSection(title="Overall Design"))
    scientific_rationale: SubSection = Field(default_factory=lambda: SubSection(title="Scientific Rationale for Study Design"))
    dose_justification: SubSection = Field(default_factory=lambda: SubSection(title="Justification for Dose"))
    end_of_study_definition: SubSection = Field(default_factory=lambda: SubSection(title="End of Study Definition"))
    additional_subsections: List[SubSection] = Field(default_factory=list)

    def get_all_subsections(self) -> List[SubSection]:
        return [
            self.overall_design, self.scientific_rationale,
            self.dose_justification, self.end_of_study_definition,
        ] + self.additional_subsections


class Section_EligibilityCriteria(Section):
    """Section: Study Population / Eligibility Criteria"""
    model_config = ConfigDict(extra='forbid')

    section_title: str = Field(default="Study Population")

    inclusion_criteria: SubSection = Field(default_factory=lambda: SubSection(title="Inclusion Criteria"))
    exclusion_criteria: SubSection = Field(default_factory=lambda: SubSection(title="Exclusion Criteria"))
    lifestyle_considerations: SubSection = Field(default_factory=lambda: SubSection(title="Lifestyle Considerations"))
    screen_failures: SubSection = Field(default_factory=lambda: SubSection(title="Screen Failures"))
    recruitment_retention: SubSection = Field(default_factory=lambda: SubSection(title="Strategies for Recruitment and Retention"))
    additional_subsections: List[SubSection] = Field(default_factory=list)

    def get_all_subsections(self) -> List[SubSection]:
        return [
            self.inclusion_criteria, self.exclusion_criteria, self.lifestyle_considerations,
            self.screen_failures, self.recruitment_retention,
        ] + self.additional_subsections


class Section_StudyIntervention(Section):
    """Section: Study Intervention"""
    model_config = ConfigDict(extra='forbid')

    section_title: str = Field(default="Study Intervention")

    intervention_admin: SubSection = Field(default_factory=lambda: SubSection(title="Study Intervention(s) Administration"))
    preparation_handling: SubSection = Field(default_factory=lambda: SubSection(title="Preparation/Handling/Storage/Accountability"))
    acquisition_accountability: SubSection = Field(default_factory=lambda: SubSection(title="Acquisition and accountability"))
    formulation_packaging: SubSection = Field(default_factory=lambda: SubSection(title="Formulation, Appearance, Packaging, and Labeling"))
    storage_stability: SubSection = Field(default_factory=lambda: SubSection(title="Product Storage and Stability"))
    preparation: SubSection = Field(default_factory=lambda: SubSection(title="Preparation"))
    randomization_blinding: SubSection = Field(default_factory=lambda: SubSection(title="Measures to Minimize Bias: Randomization and Blinding"))
    compliance: SubSection = Field(default_factory=lambda: SubSection(title="Study Intervention Compliance"))
    concomitant_therapy: SubSection = Field(default_factory=lambda: SubSection(title="Concomitant Therapy"))
    rescue_medicine: SubSection = Field(default_factory=lambda: SubSection(title="Rescue Medicine"))
    additional_subsections: List[SubSection] = Field(default_factory=list)

    def get_all_subsections(self) -> List[SubSection]:
        return [
            self.intervention_admin, self.preparation_handling, self.acquisition_accountability,
            self.formulation_packaging, self.storage_stability, self.preparation,
            self.randomization_blinding, self.compliance, self.concomitant_therapy, self.rescue_medicine,
        ] + self.additional_subsections


class Section_ScheduleOfActivities(Section):
    """Section: Schedule of Activities"""
    model_config = ConfigDict(extra='forbid')

    section_title: str = Field(default="Schedule of Activities")

    schedule_table: SubSection = Field(default_factory=lambda: SubSection(title="Schedule of Activities Table"))
    visit_windows: SubSection = Field(default_factory=lambda: SubSection(title="Visit Windows"))
    additional_subsections: List[SubSection] = Field(default_factory=list)

    def get_all_subsections(self) -> List[SubSection]:
        return [self.schedule_table, self.visit_windows] + self.additional_subsections


class Section_StatisticalConsiderations(Section):
    """Section: Statistical Considerations"""
    model_config = ConfigDict(extra='forbid')

    section_title: str = Field(default="Statistical Considerations")

    statistical_hypotheses: SubSection = Field(default_factory=lambda: SubSection(title="Statistical Hypotheses"))
    sample_size: SubSection = Field(default_factory=lambda: SubSection(title="Sample Size Determination"))
    analysis_populations: SubSection = Field(default_factory=lambda: SubSection(title="Populations for Analyses"))
    statistical_analyses: SubSection = Field(default_factory=lambda: SubSection(title="Statistical Analyses"))
    general_approach: SubSection = Field(default_factory=lambda: SubSection(title="General Approach"))
    primary_analysis: SubSection = Field(default_factory=lambda: SubSection(title="Analysis of the Primary Efficacy Endpoint(s)"))
    secondary_analysis: SubSection = Field(default_factory=lambda: SubSection(title="Analysis of the Secondary Endpoint(s)"))
    safety_analyses: SubSection = Field(default_factory=lambda: SubSection(title="Safety Analyses"))
    baseline_statistics: SubSection = Field(default_factory=lambda: SubSection(title="Baseline Descriptive Statistics"))
    interim_analyses: SubSection = Field(default_factory=lambda: SubSection(title="Planned Interim Analyses"))
    subgroup_analyses: SubSection = Field(default_factory=lambda: SubSection(title="Sub-Group Analyses"))
    individual_data: SubSection = Field(default_factory=lambda: SubSection(title="Tabulation of Individual Participant Data"))
    exploratory_analyses: SubSection = Field(default_factory=lambda: SubSection(title="Exploratory Analyses"))
    additional_subsections: List[SubSection] = Field(default_factory=list)

    def get_all_subsections(self) -> List[SubSection]:
        return [
            self.statistical_hypotheses, self.sample_size, self.analysis_populations,
            self.statistical_analyses, self.general_approach, self.primary_analysis,
            self.secondary_analysis, self.safety_analyses, self.baseline_statistics,
            self.interim_analyses, self.subgroup_analyses, self.individual_data,
            self.exploratory_analyses,
        ] + self.additional_subsections


class ClinicalTrialProtocol(BaseModel):
    """
    Concrete protocol model used by the programmatic DOCX fallback (template_to_docx.py).
    The primary pipeline uses RenderedDocument instead.
    """
    model_config = ConfigDict(extra='forbid')

    protocol_number: str
    protocol_version: str
    protocol_date: date
    ind_number: Optional[str] = None

    study_title: str
    sponsor: str
    principal_investigator: Optional[str] = None
    medical_monitor: Optional[str] = None
    biostatistician: Optional[str] = None

    section_objectives_endpoints: Section_ObjectivesEndpoints
    section_study_design: Section_StudyDesign
    section_eligibility_criteria: Section_EligibilityCriteria
    section_study_intervention: Section_StudyIntervention
    section_schedule_activities: Section_ScheduleOfActivities
    section_statistical: Section_StatisticalConsiderations

    def get_all_sections(self) -> List[Any]:
        return [
            self.section_objectives_endpoints, self.section_study_design,
            self.section_eligibility_criteria, self.section_study_intervention,
            self.section_schedule_activities, self.section_statistical,
        ]
