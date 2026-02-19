"""
Clinical Trial Protocol Template Models - With Mandatory Subsections as Fields
Updated based on KITSA.doc template structure

This version includes mandatory subsections as explicit Pydantic fields with
Field descriptions explaining what content they must contain.
"""

from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Dict, Any, Literal
from datetime import date


# ==================== BASE BUILDING BLOCKS ====================

class Section(BaseModel):
    """
    Base class for all protocol sections.
    Section numbers can be set dynamically by the LLM.
    """
    model_config = ConfigDict(extra='forbid')
    
    section_title: str = Field(description="Section title")


class ImageElement(BaseModel):
    """Image/Figure in the document"""
    model_config = ConfigDict(extra='forbid')
    
    caption: Optional[str] = None
    image_data: Optional[bytes] = None
    image_path: Optional[str] = None
    format: Literal["png", "jpg", "jpeg", "svg", "gif"] = "png"
    alt_text: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None


class TableElement(BaseModel):
    """Table in the document"""
    model_config = ConfigDict(extra='forbid')
    
    caption: Optional[str] = None
    headers: List[str] = Field(default_factory=list)
    rows: List[List[str]] = Field(default_factory=list)
    footnotes: Optional[List[str]] = None
    style: Optional[str] = None


class Para(BaseModel):
    """
    Basic paragraph building block
    Can contain title, content, and optional visual elements
    """
    model_config = ConfigDict(extra='forbid')
    
    title: Optional[str] = None
    title_number: Optional[str]  = Field(default=None, description="Numbering for the title in format x.1.1 (e.g., 'x.1.1', 'x.2.3') where x represents section number")
    content: Optional[str] = Field(default=None, description="Text content of the paragraph")
    images: Optional[List[ImageElement]] = Field(default_factory=list)
    tables: Optional[List[TableElement]] = Field(default_factory=list)
    
    # Optional formatting hints
    is_bulleted_list: bool = False
    is_numbered_list: bool = False
    list_index: Optional[int] = None
    indent_level: int = 0


class SubSection(BaseModel):
    """
    SubSection containing multiple paragraphs
    """
    model_config = ConfigDict(extra='forbid')
    
    number: Optional[str] = None
    title: Optional[str] = None
    paragraphs: List[Para] = Field(default_factory=list)
    
    def get_total_images(self) -> int:
        """Count total images in this subsection"""
        total = 0
        for para in self.paragraphs:
            if para.images:
                total += len(para.images)
        return total
    
    def get_total_tables(self) -> int:
        """Count total tables in this subsection"""
        total = 0
        for para in self.paragraphs:
            if para.tables:
                total += len(para.tables)
        return total


# ==================== SECTION 1: OBJECTIVES AND ENDPOINTS ====================

class Section_ObjectivesEndpoints(Section):
    """
    Section 3: Objectives and Endpoints
    
    This section describes what the study is designed to accomplish (objectives)
    and how success will be measured (endpoints).
    """
    model_config = ConfigDict(extra='forbid')
    
    section_title: str = Field(default="Objectives and Endpoints", description="Section title")
    
    primary_objectives: SubSection = Field(
        default_factory=lambda: SubSection(title="Primary Objectives"),
        description="The main research questions or hypotheses that the study is designed to answer. "
                    "Should clearly state what the study aims to demonstrate or evaluate. "
                    "Example: 'To evaluate the efficacy of Drug X in reducing tumor size compared to placebo.'"
    )
    
    secondary_objectives: SubSection = Field(
        default_factory=lambda: SubSection(title="Secondary Objectives"),
        description="Additional research questions beyond the primary objective. "
                    "May include evaluating additional efficacy measures, safety, quality of life, etc. "
                    "Example: 'To assess the safety and tolerability of Drug X' or "
                    "'To evaluate the effect of Drug X on progression-free survival.'"
    )
    
    exploratory_objectives: SubSection = Field(
        default_factory=lambda: SubSection(title="Tertiary/Exploratory Objectives"),
        description="Hypothesis-generating objectives that are not formally tested. "
                    "May include biomarker analyses, pharmacokinetic studies, or other exploratory analyses. "
                    "Example: 'To explore the relationship between biomarker levels and treatment response.'"
    )
    
    primary_endpoints: SubSection = Field(
        default_factory=lambda: SubSection(title="Primary Endpoints"),
        description="The specific measurement(s) used to answer the primary objective. "
                    "Must be clearly defined, measurable, and include timing of assessment. "
                    "Example: 'Change from baseline in tumor size at 12 weeks, measured by CT scan per RECIST criteria.'"
    )
    
    secondary_endpoints: SubSection = Field(
        default_factory=lambda: SubSection(title="Secondary Endpoints"),
        description="Specific measurements used to answer secondary objectives. "
                    "Should be clearly defined with timing and measurement methods. "
                    "Example: 'Incidence of treatment-emergent adverse events through Week 52' or "
                    "'Overall survival at 1 year.'"
    )
    
    exploratory_endpoints: SubSection = Field(
        default_factory=lambda: SubSection(title="Tertiary/Exploratory Endpoints"),
        description="Measurements for exploratory objectives. May be less rigorously defined. "
                    "Example: 'Changes in circulating tumor DNA levels' or "
                    "'Patient-reported quality of life scores.'"
    )
    
    endpoint_justification: SubSection = Field(
        default_factory=lambda: SubSection(title="Justification for Endpoints"),
        description="Scientific and clinical rationale for selecting the endpoints. "
                    "Should explain why these endpoints are appropriate for answering the objectives. "
                    "May reference FDA guidance, clinical practice, or published literature. "
                    "Example: 'Tumor size reduction is a validated surrogate endpoint for clinical benefit "
                    "in this indication, as supported by FDA guidance.'"
    )
    
    # Optional: Additional subsections that experts may add
    additional_subsections: List[SubSection] = Field(
        default_factory=list,
        description="Any additional subsections beyond the mandatory ones"
    )
    
    def get_all_subsections(self) -> List[SubSection]:
        """Return all subsections (mandatory + additional) in this section"""
        return [
            self.primary_objectives,
            self.secondary_objectives,
            self.exploratory_objectives,
            self.primary_endpoints,
            self.secondary_endpoints,
            self.exploratory_endpoints,
            self.endpoint_justification,
        ] + self.additional_subsections


# ==================== SECTION 2: STUDY DESIGN ==

class Section_StudyDesign(Section):
    """
    Section 4: Study Design
    
    This section provides a comprehensive description of the study design
    and scientific rationale.
    """
    model_config = ConfigDict(extra='forbid')
    
    section_title: str = Field(default="Study Design", description="Section title")
    
    overall_design: SubSection = Field(
        default_factory=lambda: SubSection(title="Overall Design"),
        description="High-level description of the study design including: "
                    "- Study type (e.g., randomized, controlled, open-label, blinded) "
                    "- Study phase (Phase I, II, III, IV) "
                    "- Treatment arms and randomization ratio "
                    "- Study duration and key time points "
                    "- Number of sites and participants "
                    "Example: 'This is a Phase III, randomized, double-blind, placebo-controlled study. "
                    "Approximately 300 participants will be randomized 2:1 to Drug X or placebo for 24 weeks.'"
    )
    
    scientific_rationale: SubSection = Field(
        default_factory=lambda: SubSection(title="Scientific Rationale for Study Design"),
        description="Scientific justification for the chosen study design. Should explain: "
                    "- Why this design is appropriate for the objectives "
                    "- Why this design is superior to alternatives "
                    "- How the design minimizes bias "
                    "- Previous studies supporting this approach "
                    "Example: 'A double-blind, placebo-controlled design was chosen to minimize bias "
                    "in subjective endpoints. The 2:1 randomization provides additional safety data "
                    "while maintaining statistical power.'"
    )
    
    dose_justification: SubSection = Field(
        default_factory=lambda: SubSection(title="Justification for Dose"),
        description="Rationale for the selected dose(s), including: "
                    "- Preclinical data supporting the dose "
                    "- Previous human studies (PK/PD, dose-finding) "
                    "- Safety considerations "
                    "- Expected efficacy at this dose "
                    "Example: 'The 100mg dose was selected based on Phase II data showing optimal "
                    "efficacy/safety ratio, with PK data demonstrating adequate exposure.'"
    )
    
    end_of_study_definition: SubSection = Field(
        default_factory=lambda: SubSection(title="End of Study Definition"),
        description="Clear definition of when the study will be considered complete. Should specify: "
                    "- Date of last visit of last participant, OR "
                    "- Date of database lock, OR "
                    "- Other clearly defined endpoint "
                    "Example: 'The end of study is defined as the date of the last visit of the last "
                    "participant in the study, or the date of early study termination.'"
    )
    
    # Optional: Additional subsections
    additional_subsections: List[SubSection] = Field(
        default_factory=list,
        description="Any additional subsections beyond the mandatory ones"
    )
    
    def get_all_subsections(self) -> List[SubSection]:
        """Return all subsections (mandatory + additional) in this section"""
        return [
            self.overall_design,
            self.scientific_rationale,
            self.dose_justification,
            self.end_of_study_definition,
        ] + self.additional_subsections


# ==================== SECTION 3: ELIGIBILITY CRITERIA ==

class Section_EligibilityCriteria(Section):
    """
    Section 5: Study Population / Eligibility Criteria
    
    This section defines who can participate in the study.
    """
    model_config = ConfigDict(extra='forbid')
    
    section_title: str = Field(default="Study Population", description="Section title")
    
    inclusion_criteria: SubSection = Field(
        default_factory=lambda: SubSection(title="Inclusion Criteria"),
        description="List of criteria that participants MUST meet to be eligible. Should include: "
                    "- Age requirements "
                    "- Diagnosis/disease characteristics "
                    "- Disease severity or stage "
                    "- Required lab values or test results "
                    "- Contraception requirements (if applicable) "
                    "- Ability to provide informed consent "
                    "Use numbered list format. Example: "
                    "'1. Age 18-75 years at screening "
                    "2. Confirmed diagnosis of Disease X by [specific criteria] "
                    "3. Disease severity score of Y or greater'"
    )
    
    exclusion_criteria: SubSection = Field(
        default_factory=lambda: SubSection(title="Exclusion Criteria"),
        description="List of criteria that would prevent participation. Should include: "
                    "- Prohibited medications or therapies "
                    "- Prohibited medical conditions or comorbidities "
                    "- Abnormal lab values "
                    "- Prior/concurrent therapies that would interfere "
                    "- Pregnancy/nursing "
                    "- Substance abuse "
                    "Use numbered list format. Example: "
                    "'1. Prior treatment with Drug X within 6 months "
                    "2. Severe renal impairment (CrCl <30 mL/min) "
                    "3. Pregnant or nursing women'"
    )
    
    lifestyle_considerations: SubSection = Field(
        default_factory=lambda: SubSection(title="Lifestyle Considerations"),
        description="Any lifestyle restrictions or requirements during the study. May include: "
                    "- Dietary restrictions "
                    "- Exercise limitations "
                    "- Alcohol/smoking restrictions "
                    "- Travel restrictions "
                    "Example: 'Participants must avoid grapefruit juice during the study. "
                    "Alcohol consumption should be limited to no more than 2 drinks per day.'"
    )
    
    screen_failures: SubSection = Field(
        default_factory=lambda: SubSection(title="Screen Failures"),
        description="Definition and handling of screen failures. Should specify: "
                    "- How screen failures are defined "
                    "- Whether re-screening is allowed "
                    "- Data collected from screen failures "
                    "Example: 'Participants who sign consent but do not meet all eligibility criteria "
                    "are considered screen failures. Re-screening is allowed once after 30 days if the "
                    "reason for screen failure was a transient condition.'"
    )
    
    recruitment_retention: SubSection = Field(
        default_factory=lambda: SubSection(title="Strategies for Recruitment and Retention"),
        description="Plans for recruiting and retaining participants. May include: "
                    "- Recruitment methods and sources "
                    "- Advertising plans "
                    "- Retention strategies "
                    "- Compensation/reimbursement "
                    "Example: 'Participants will be recruited from clinic populations and through "
                    "IRB-approved advertisements. Participants will receive parking reimbursement and "
                    "reminder calls before visits to improve retention.'"
    )
    
    # Optional: Additional subsections
    additional_subsections: List[SubSection] = Field(
        default_factory=list,
        description="Any additional subsections beyond the mandatory ones"
    )
    
    def get_all_subsections(self) -> List[SubSection]:
        """Return all subsections (mandatory + additional) in this section"""
        return [
            self.inclusion_criteria,
            self.exclusion_criteria,
            self.lifestyle_considerations,
            self.screen_failures,
            self.recruitment_retention,
        ] + self.additional_subsections


# ==================== SECTION 4: STUDY INTERVENTION ==

class Section_StudyIntervention(Section):
    """
    Section 6: Study Intervention
    
    Describes the study drug/intervention including administration procedures, storage, 
    randomization/blinding, compliance monitoring, and concomitant therapy policies.
    """
    model_config = ConfigDict(extra='forbid')
    
    section_title: str = Field(default="Study Intervention", description="Section title")
    
    # 6.1 Study Intervention(s) Administration
    intervention_admin: SubSection = Field(
        default_factory=lambda: SubSection(
            title="Study Intervention(s) Administration",
            paragraphs=[
                Para(
                    title="Study Intervention Description",
                ),
                Para(
                    title="Dosing and Administration",
                )
            ]
        ),
        description="Contains two paragraphs: Study Intervention Description (drug name, class, mechanism, formulation) "
                    "and Dosing and Administration (dose, frequency, route, duration, modifications)"
    )
    
    # 6.2 Preparation/Handling/Storage/Accountability
    preparation_handling: SubSection = Field(
        default_factory=lambda: SubSection(title="Preparation/Handling/Storage/Accountability"),
        description="Overview of drug management procedures"
    )
    
    acquisition_accountability: SubSection = Field(
        default_factory=lambda: SubSection(title="Acquisition and accountability"),
        description="How study drug will be obtained and tracked. Should include: "
                    "- Source of study drug (sponsor, pharmacy, manufacturer) "
                    "- Shipping and receiving procedures "
                    "- Accountability records and reconciliation "
                    "- Return/destruction of unused drug "
                    "Example: 'Study drug will be supplied by the sponsor and shipped to site pharmacies. "
                    "Pharmacies will maintain accountability logs documenting receipt, dispensing, and return.'"
    )
    
    formulation_packaging: SubSection = Field(
        default_factory=lambda: SubSection(title="Formulation, Appearance, Packaging, and Labeling"),
        description="Physical characteristics of the study drug. Should describe: "
                    "- Formulation type (tablet, capsule, injection, etc.) "
                    "- Appearance (color, size, markings) "
                    "- Packaging (bottle, blister pack, vial, etc.) "
                    "- Labeling information "
                    "Example: 'Drug X is supplied as white, round, 50mg tablets in bottles of 30. "
                    "Placebo tablets are identical in appearance. Bottles are labeled with protocol number, "
                    "randomization number, and storage instructions.'"
    )
    
    storage_stability: SubSection = Field(
        default_factory=lambda: SubSection(title="Product Storage and Stability"),
        description="Storage requirements and stability information. Should include: "
                    "- Storage temperature "
                    "- Light/moisture protection "
                    "- Expiration dating "
                    "- Special handling precautions "
                    "Example: 'Store at room temperature (20-25°C). Protect from moisture. "
                    "Expiration date is printed on bottle. Use within 90 days of opening.'"
    )
    
    preparation: SubSection = Field(
        default_factory=lambda: SubSection(title="Preparation"),
        description="Instructions for preparing the study drug for administration. Should include: "
                    "- Reconstitution procedures (if applicable) "
                    "- Dilution instructions "
                    "- Equipment needed "
                    "- Special precautions "
                    "Example: 'No preparation required for oral tablets. For IV formulation: "
                    "Reconstitute vial with 10mL sterile water, then dilute in 100mL normal saline. "
                    "Use within 4 hours of preparation.'"
    )
    
    # 6.3-6.5
    randomization_blinding: SubSection = Field(
        default_factory=lambda: SubSection(title="Measures to Minimize Bias: Randomization and Blinding"),
        description="Procedures to minimize bias. Should describe: "
                    "- Randomization method (block, stratified, adaptive, etc.) "
                    "- Randomization timing and procedure "
                    "- Who performs randomization "
                    "- Blinding procedures "
                    "- Who is blinded (participant, investigator, assessor) "
                    "- Emergency unblinding procedures "
                    "Example: 'Participants will be randomized 2:1 using a centralized IVRS system with "
                    "permuted blocks of 6, stratified by disease severity. Participants, investigators, and "
                    "assessors will be blinded. Emergency unblinding available 24/7 through IVRS.'"
    )
    
    compliance: SubSection = Field(
        default_factory=lambda: SubSection(title="Study Intervention Compliance"),
        description="Methods for monitoring and ensuring compliance. Should include: "
                    "- How compliance will be measured "
                    "- Pill counts, diary cards, or other tracking "
                    "- Acceptable compliance range "
                    "- Procedures for non-compliance "
                    "Example: 'Compliance will be assessed by pill counts at each visit. Participants "
                    "must take ≥80% of scheduled doses to be considered compliant. Non-compliance will be "
                    "documented and addressed with the participant.'"
    )
    
    concomitant_therapy: SubSection = Field(
        default_factory=lambda: SubSection(title="Concomitant Therapy"),
        description="Policies on other medications and therapies during the study. Should specify: "
                    "- Prohibited medications "
                    "- Allowed medications "
                    "- Medications requiring approval "
                    "- Washout requirements "
                    "Example: 'Prohibited: Other investigational drugs, immunosuppressants. "
                    "Allowed: Stable doses of chronic medications. "
                    "Requires approval: New chronic medications, changes to existing medications.'"
    )
    
    rescue_medicine: SubSection = Field(
        default_factory=lambda: SubSection(title="Rescue Medicine"),
        description="Procedures for rescue medications. Should define: "
                    "- What constitutes need for rescue "
                    "- Allowed rescue medications "
                    "- Documentation requirements "
                    "- Impact on study participation "
                    "Example: 'If pain score >7, participants may use acetaminophen up to 3g/day. "
                    "Use of rescue medication must be documented. Participants requiring rescue >3 days/week "
                    "will be evaluated for study discontinuation.'"
    )
    
    # Optional: Additional subsections
    additional_subsections: List[SubSection] = Field(
        default_factory=list,
        description="Any additional subsections beyond the mandatory ones"
    )
    
    def get_all_subsections(self) -> List[SubSection]:
        """Return all subsections (mandatory + additional) in this section"""
        return [
            self.intervention_admin,
            self.preparation_handling,
            self.acquisition_accountability,
            self.formulation_packaging,
            self.storage_stability,
            self.preparation,
            self.randomization_blinding,
            self.compliance,
            self.concomitant_therapy,
            self.rescue_medicine,
        ] + self.additional_subsections


# ==================== SECTION 5: SCHEDULE OF ACTIVITIES ==

class Section_ScheduleOfActivities(Section):
    """
    Section: Schedule of Activities
    
    This section typically contains a table showing all study procedures by visit.
    """
    model_config = ConfigDict(extra='forbid')
    
    section_title: str = Field(default="Schedule of Activities", description="Section title")
    
    schedule_table: SubSection = Field(
        default_factory=lambda: SubSection(title="Schedule of Activities Table"),
        description="Table showing all procedures, assessments, and timing by visit. Should include: "
                    "- All study visits (screening, treatment, follow-up) "
                    "- All procedures (lab tests, vital signs, questionnaires, etc.) "
                    "- Timing/windows for each visit "
                    "- Which procedures occur at which visits (marked with X or •) "
                    "Typically formatted as a large table with visits as columns and procedures as rows."
    )
    
    visit_windows: SubSection = Field(
        default_factory=lambda: SubSection(title="Visit Windows"),
        description="Acceptable time windows for each study visit. "
                    "Example: 'Week 4 visit may occur ±3 days. Week 12 visit may occur ±7 days.'"
    )
    
    # Optional: Additional subsections
    additional_subsections: List[SubSection] = Field(
        default_factory=list,
        description="Any additional subsections beyond the mandatory ones"
    )
    
    def get_all_subsections(self) -> List[SubSection]:
        """Return all subsections (mandatory + additional) in this section"""
        return [
            self.schedule_table,
            self.visit_windows,
        ] + self.additional_subsections


# ==================== SECTION 6: STATISTICAL CONSIDERATIONS ==

class Section_StatisticalConsiderations(Section):
    """
    Section 9: Statistical Considerations
    
    This section describes the statistical methods for the study.
    """
    model_config = ConfigDict(extra='forbid')
    
    section_title: str = Field(default="Statistical Considerations", description="Section title")
    
    # 9.1 Statistical Hypotheses
    statistical_hypotheses: SubSection = Field(
        default_factory=lambda: SubSection(title="Statistical Hypotheses"),
        description="Formal statistical hypotheses for primary and secondary endpoints. Should include: "
                    "- Null hypothesis (H0) "
                    "- Alternative hypothesis (H1 or Ha) "
                    "- For each endpoint "
                    "Example: 'Primary: H0: There is no difference in mean change from baseline in "
                    "tumor size between Drug X and placebo. Ha: There is a difference.'"
    )
    
    sample_size: SubSection = Field(
        default_factory=lambda: SubSection(title="Sample Size Determination"),
        description="Justification for sample size. Should include: "
                    "- Target sample size "
                    "- Power calculation assumptions (effect size, alpha, power) "
                    "- Expected dropout rate "
                    "- Rationale for assumptions "
                    "Example: 'A sample of 300 participants (200 Drug X, 100 placebo) provides 90% power "
                    "to detect a 15% difference in response rate with alpha=0.05 (two-sided), assuming 10% dropout.'"
    )
    
    analysis_populations: SubSection = Field(
        default_factory=lambda: SubSection(title="Populations for Analyses"),
        description="Definition of analysis populations. Should define: "
                    "- Intent-to-treat (ITT) population "
                    "- Per-protocol (PP) population "
                    "- Safety population "
                    "- Which endpoints use which populations "
                    "Example: 'ITT: All randomized participants. PP: ITT participants with no major protocol "
                    "violations and ≥80% compliance. Safety: All participants who received ≥1 dose. "
                    "Primary efficacy will be analyzed in ITT and PP populations.'"
    )
    
    # 9.4 Statistical Analyses
    statistical_analyses: SubSection = Field(
        default_factory=lambda: SubSection(title="Statistical Analyses"),
        description="Overview of statistical analysis approaches"
    )
    
    general_approach: SubSection = Field(
        default_factory=lambda: SubSection(title="General Approach"),
        description="General statistical principles and methods. Should include: "
                    "- Statistical software to be used "
                    "- Significance levels "
                    "- Multiple comparison adjustments "
                    "- Missing data handling "
                    "Example: 'Analyses will be performed using SAS 9.4. Two-sided tests with alpha=0.05 "
                    "will be used. Multiplicity will be controlled using hierarchical testing. Missing data "
                    "will be handled using multiple imputation.'"
    )
    
    primary_analysis: SubSection = Field(
        default_factory=lambda: SubSection(title="Analysis of the Primary Efficacy Endpoint(s)"),
        description="Detailed statistical methods for primary endpoint(s). Should specify: "
                    "- Statistical test to be used (t-test, ANOVA, regression, etc.) "
                    "- Model covariates "
                    "- Handling of missing data "
                    "- Sensitivity analyses "
                    "Example: 'The primary endpoint will be analyzed using ANCOVA with treatment as factor "
                    "and baseline value as covariate. Missing data will be imputed using LOCF as primary "
                    "analysis, with multiple imputation as sensitivity analysis.'"
    )
    
    secondary_analysis: SubSection = Field(
        default_factory=lambda: SubSection(title="Analysis of the Secondary Endpoint(s)"),
        description="Statistical methods for secondary endpoints. Should specify: "
                    "- Methods for each secondary endpoint "
                    "- Multiple comparison adjustments "
                    "Example: 'Secondary continuous endpoints will be analyzed using ANCOVA as for primary. "
                    "Time-to-event endpoints will be analyzed using Kaplan-Meier and Cox regression. "
                    "No multiplicity adjustment for secondary endpoints (exploratory).'"
    )
    
    safety_analyses: SubSection = Field(
        default_factory=lambda: SubSection(title="Safety Analyses"),
        description="Statistical methods for safety data. Should include: "
                    "- How adverse events will be summarized "
                    "- Laboratory data analysis "
                    "- Vital signs analysis "
                    "Example: 'Adverse events will be coded using MedDRA and summarized by system organ class "
                    "and preferred term. Laboratory values will be summarized as continuous values and "
                    "shift tables (normal/abnormal). Vital signs will be summarized using descriptive statistics.'"
    )
    
    baseline_statistics: SubSection = Field(
        default_factory=lambda: SubSection(title="Baseline Descriptive Statistics"),
        description="How baseline characteristics will be summarized. Should specify: "
                    "- Demographic variables "
                    "- Baseline disease characteristics "
                    "- Statistical methods (means, medians, frequencies) "
                    "Example: 'Baseline demographics and disease characteristics will be summarized by "
                    "treatment group using means±SD for continuous variables and frequencies/percentages "
                    "for categorical variables. No statistical testing of baseline comparisons.'"
    )
    
    interim_analyses: SubSection = Field(
        default_factory=lambda: SubSection(title="Planned Interim Analyses"),
        description="Plans for interim analyses, if any. Should specify: "
                    "- Timing of interim analyses "
                    "- Purpose (futility, efficacy, safety) "
                    "- Stopping rules "
                    "- Alpha spending "
                    "Example: 'One interim analysis for futility will be conducted after 50% enrollment. "
                    "Study may be stopped if conditional power <20%. No alpha spending for efficacy. "
                    "DSMB will review safety data quarterly.'"
    )
    
    subgroup_analyses: SubSection = Field(
        default_factory=lambda: SubSection(title="Sub-Group Analyses"),
        description="Planned subgroup analyses. Should specify: "
                    "- Subgroup variables "
                    "- Statistical methods "
                    "- Interaction tests "
                    "Example: 'Subgroup analyses of primary endpoint will be performed for: age (<65, ≥65), "
                    "sex, disease severity (mild, moderate, severe). Treatment-by-subgroup interactions will "
                    "be tested. All subgroup analyses are exploratory.'"
    )
    
    individual_data: SubSection = Field(
        default_factory=lambda: SubSection(title="Tabulation of Individual Participant Data"),
        description="Plans for presenting individual participant data. Should specify: "
                    "- Which data will be presented individually "
                    "- Format of presentation "
                    "Example: 'Individual participant data will be listed for: demographics, adverse events, "
                    "protocol deviations, and participants who discontinued early. Individual response data "
                    "will be presented graphically.'"
    )
    
    exploratory_analyses: SubSection = Field(
        default_factory=lambda: SubSection(title="Exploratory Analyses"),
        description="Any additional exploratory analyses. Should describe: "
                    "- Biomarker analyses "
                    "- Pharmacokinetic analyses "
                    "- Other exploratory endpoints "
                    "Example: 'Exploratory analyses will include: correlation between biomarker levels and "
                    "treatment response, pharmacokinetic/pharmacodynamic relationships, and quality of life "
                    "trajectory analysis.'"
    )
    
    # Optional: Additional subsections
    additional_subsections: List[SubSection] = Field(
        default_factory=list,
        description="Any additional subsections beyond the mandatory ones"
    )
    
    def get_all_subsections(self) -> List[SubSection]:
        """Return all subsections (mandatory + additional) in this section"""
        return [
            self.statistical_hypotheses,
            self.sample_size,
            self.analysis_populations,
            self.statistical_analyses,
            self.general_approach,
            self.primary_analysis,
            self.secondary_analysis,
            self.safety_analyses,
            self.baseline_statistics,
            self.interim_analyses,
            self.subgroup_analyses,
            self.individual_data,
            self.exploratory_analyses,
        ] + self.additional_subsections


# ==================== SIMPLIFIED PROTOCOL TEMPLATE ==

class ClinicalTrialProtocol(BaseModel):
    """
    Clinical Trial Protocol Template (DB-mapped sections only)
    
    Contains the 6 sections currently in database with mandatory subsections
    as explicit fields with detailed descriptions.
    """
    model_config = ConfigDict(extra='forbid')
    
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
    
    # DB-mapped sections with mandatory subsections as fields
    section_objectives_endpoints: Section_ObjectivesEndpoints
    section_study_design: Section_StudyDesign
    section_eligibility_criteria: Section_EligibilityCriteria
    section_study_intervention: Section_StudyIntervention
    section_schedule_activities: Section_ScheduleOfActivities
    section_statistical: Section_StatisticalConsiderations
    
    def get_all_sections(self) -> List[Any]:
        """
        Get a list of all section instances in this protocol.
        Useful for iteration and counting.
        """
        return [
            self.section_objectives_endpoints,
            self.section_study_design,
            self.section_eligibility_criteria,
            self.section_study_intervention,
            self.section_schedule_activities,
            self.section_statistical,
        ]
    
    def get_all_mandatory_subsections(self) -> Dict[str, List[str]]:
        """
        Get a dictionary mapping section names to their mandatory subsection titles.
        Useful for validation and reporting.
        Note: Section and subsection numbers are now dynamic and set by the LLM.
        """
        return {
            "Objectives and Endpoints": [
                "Primary Objectives",
                "Secondary Objectives",
                "Tertiary/Exploratory Objectives",
                "Primary Endpoints",
                "Secondary Endpoints",
                "Tertiary/Exploratory Endpoints",
                "Justification for Endpoints",
            ],
            "Study Design": [
                "Overall Design",
                "Scientific Rationale for Study Design",
                "Justification for Dose",
                "End of Study Definition",
            ],
            "Study Population": [
                "Inclusion Criteria",
                "Exclusion Criteria",
                "Lifestyle Considerations",
                "Screen Failures",
                "Strategies for Recruitment and Retention",
            ],
            "Study Intervention": [
                "Study Intervention(s) Administration",
                "Study Intervention Description",
                "Dosing and Administration",
                "Preparation/Handling/Storage/Accountability",
                "Acquisition and accountability",
                "Formulation, Appearance, Packaging, and Labeling",
                "Product Storage and Stability",
                "Preparation",
                "Measures to Minimize Bias: Randomization and Blinding",
                "Study Intervention Compliance",
                "Concomitant Therapy",
                "Rescue Medicine",
            ],
            "Schedule of Activities": [
                "Schedule of Activities Table",
                "Visit Windows",
            ],
            "Statistical Considerations": [
                "Statistical Hypotheses",
                "Sample Size Determination",
                "Populations for Analyses",
                "Statistical Analyses",
                "General Approach",
                "Analysis of the Primary Efficacy Endpoint(s)",
                "Analysis of the Secondary Endpoint(s)",
                "Safety Analyses",
                "Baseline Descriptive Statistics",
                "Planned Interim Analyses",
                "Sub-Group Analyses",
                "Tabulation of Individual Participant Data",
                "Exploratory Analyses",
            ],
        }
    
    def get_total_subsections(self) -> int:
        """Count total subsections across all sections"""
        total = 0
        for section in self.get_all_sections():
            total += len(section.get_all_subsections())
        return total


    def get_total_paragraphs(self) -> int:
        """Count total paragraphs across all sections"""
        total = 0
        for section in self.get_all_sections():
            for subsection in section.get_all_subsections():
                total += len(subsection.paragraphs)
        return total
    
    def get_total_images(self) -> int:
        """Count total images across all sections"""
        total = 0
        for section in self.get_all_sections():
            for subsection in section.get_all_subsections():
                total += subsection.get_total_images()
        return total
    
    def get_total_tables(self) -> int:
        """Count total tables across all sections"""
        total = 0
        for section in self.get_all_sections():
            for subsection in section.get_all_subsections():
                total += subsection.get_total_tables()
        return total




