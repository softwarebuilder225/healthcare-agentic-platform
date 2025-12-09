from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
import os
from datetime import datetime

print("Creating Complete Clinical Trial Protocol for KIT-188...")
print("="*80)

# Start with a fresh document
doc = Document()

# Set up document properties
core_properties = doc.core_properties
core_properties.title = "Clinical Trial Protocol: KIT-188 in Advanced Solid Tumors"
core_properties.author = "Kitsa Therapeutics, Inc."
core_properties.subject = "Phase 3 Clinical Trial Protocol"

print("✓ Document initialized")

#############################################################################
# COVER PAGE
#############################################################################

def add_cover_page(doc):
    # Logo/Company placeholder
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("KITSA THERAPEUTICS, INC.")
    run.font.size = Pt(16)
    run.font.bold = True
    run.font.color.rgb = RGBColor(0, 51, 102)
    
    doc.add_paragraph()
    doc.add_paragraph()
    
    # Protocol Title
    protocol_title = doc.add_paragraph()
    protocol_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = protocol_title.add_run("CLINICAL TRIAL PROTOCOL")
    run.font.size = Pt(18)
    run.font.bold = True
    
    doc.add_paragraph()
    
    # Study Title
    study_title = doc.add_paragraph()
    study_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = study_title.add_run(
        "A Phase 3, Randomized, Open-Label Study to Evaluate the Efficacy and Safety of "
        "KIT-188 Compared to Standard-of-Care Chemotherapy in Patients with Advanced or "
        "Metastatic Solid Tumors Following Progression on Anti-PD-(L)1 Inhibitor Therapy"
    )
    run.font.size = Pt(14)
    run.font.bold = True
    
    doc.add_paragraph()
    doc.add_paragraph()
    
    # Protocol Information
    info_items = [
        ("Protocol Number:", "KIT002-2025"),
        ("Protocol Version:", "Amendment 1 (Final)"),
        ("Protocol Date:", "July 15, 2023"),
        ("Original Protocol Date:", "January 10, 2023"),
        ("IND Number:", "123456"),
        ("EudraCT Number:", "2023-001234-56"),
        ("Study Phase:", "Phase 3"),
        ("Sponsor:", "Kitsa Therapeutics, Inc."),
        ("", "123 Biotech Drive"),
        ("", "San Francisco, CA 94158"),
        ("", "United States"),
        ("Medical Monitor:", "Dr. [Name], MD, PhD"),
        ("", "Email: medical.monitor@kitsa.com"),
        ("", "Phone: +1-555-123-4567")
    ]
    
    for label, value in info_items:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if label:
            run = p.add_run(label + " ")
            run.font.bold = True
            run.font.size = Pt(11)
        run2 = p.add_run(value)
        run2.font.size = Pt(11)
        p.paragraph_format.space_after = Pt(3)
    
    doc.add_paragraph()
    doc.add_paragraph()
    
    # Confidentiality Statement
    conf = doc.add_paragraph()
    conf.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = conf.add_run("CONFIDENTIAL")
    run.font.size = Pt(14)
    run.font.bold = True
    run.font.color.rgb = RGBColor(255, 0, 0)
    
    doc.add_paragraph()
    
    conf_text = doc.add_paragraph()
    conf_text.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = conf_text.add_run(
        "The information contained in this document is confidential and proprietary to "
        "Kitsa Therapeutics, Inc. It may not be disclosed to others, reproduced, or "
        "used for any purpose without the written consent of Kitsa Therapeutics, Inc."
    )
    run.font.size = Pt(9)
    run.font.italic = True
    
    doc.add_page_break()

add_cover_page(doc)
print("✓ Cover page created")

#############################################################################
# PROTOCOL SIGNATURE PAGE
#############################################################################

doc.add_heading('PROTOCOL SIGNATURE PAGE', 1)

signature_text = """This protocol has been reviewed and approved by the undersigned. The signatures below 
constitute approval of this protocol and provide the necessary assurances that this study will be 
conducted according to all stipulations of the protocol, including all statements regarding 
confidentiality, and according to local legal and regulatory requirements, applicable ICH Good 
Clinical Practice guidelines, and the ethical principles that have their origin in the Declaration 
of Helsinki.

By signing this protocol, the sponsor's responsible medical officer and the principal investigator 
agree that the information provided in this protocol represents a complete and accurate description 
of the study."""

doc.add_paragraph(signature_text)
doc.add_paragraph()

# Signature blocks
signatures = [
    ("Sponsor's Responsible Medical Officer", "Dr. [Name], Chief Medical Officer"),
    ("Principal Investigator", "Dr. [Name], MD"),
    ("Biostatistician", "Dr. [Name], PhD"),
]

for title, name in signatures:
    doc.add_paragraph()
    doc.add_paragraph(f"_" * 50)
    doc.add_paragraph(f"{title}")
    doc.add_paragraph(f"{name}")
    doc.add_paragraph(f"Date: ___________________")
    doc.add_paragraph()

doc.add_page_break()
print("✓ Signature page created")

#############################################################################
# PROTOCOL AMENDMENT HISTORY
#############################################################################

doc.add_heading('PROTOCOL AMENDMENT HISTORY', 1)

# Create table for amendment history
table = doc.add_table(rows=3, cols=4)
table.style = 'Light Grid Accent 1'

# Header row
header_cells = table.rows[0].cells
header_cells[0].text = 'Version'
header_cells[1].text = 'Date'
header_cells[2].text = 'Description of Changes'
header_cells[3].text = 'Reason for Changes'

# Make header bold
for cell in header_cells:
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run.font.bold = True

# Original protocol
row1 = table.rows[1].cells
row1[0].text = 'Original (V1.0)'
row1[1].text = 'January 10, 2023'
row1[2].text = 'Initial protocol'
row1[3].text = 'N/A'

# Amendment 1
row2 = table.rows[2].cells
row2[0].text = 'Amendment 1 (V2.0)'
row2[1].text = 'July 15, 2023'
row2[2].text = '''• Expanded ECOG PS eligibility to include PS 2
- Clarified concurrent chemo+PD-(L)1 eligibility  
- Administrative updates to contact information'''
row2[3].text = '''• Broaden patient eligibility
- Provide clarity on prior therapy
- Update study team contacts'''

doc.add_page_break()
print("✓ Amendment history created")

#############################################################################
# TABLE OF CONTENTS
#############################################################################

doc.add_heading('TABLE OF CONTENTS', 1)

toc_items = [
    "1. PROTOCOL SYNOPSIS",
    "2. INTRODUCTION",
    "  2.1 Study Rationale",
    "  2.2 Background Information",
    "  2.3 Risk-Benefit Assessment",
    "3. STUDY OBJECTIVES AND ENDPOINTS",
    "  3.1 Primary Objectives",
    "  3.2 Secondary Objectives",
    "  3.3 Exploratory Objectives",
    "4. STUDY DESIGN",
    "  4.1 Overall Design",
    "  4.2 Scientific Rationale for Study Design",
    "  4.3 Justification for Dose",
    "  4.4 End of Study Definition",
    "5. STUDY POPULATION",
    "  5.1 Inclusion Criteria",
    "  5.2 Exclusion Criteria",
    "  5.3 Lifestyle Restrictions",
    "  5.4 Screen Failures",
    "6. STUDY INTERVENTION",
    "  6.1 Study Intervention Administration",
    "  6.2 Preparation and Handling",
    "  6.3 Measures to Minimize Bias",
    "  6.4 Study Intervention Compliance",
    "  6.5 Concomitant Therapy",
    "  6.6 Dose Modification",
    "7. STUDY ASSESSMENTS AND PROCEDURES",
    "  7.1 Efficacy Assessments",
    "  7.2 Safety Assessments",
    "  7.3 Pharmacokinetics",
    "  7.4 Pharmacodynamics and Biomarkers",
    "  7.5 Health Economics",
    "8. STATISTICAL CONSIDERATIONS",
    "  8.1 Statistical Hypotheses",
    "  8.2 Sample Size Determination",
    "  8.3 Analysis Populations",
    "  8.4 Statistical Analyses",
    "9. SUPPORTING DOCUMENTATION AND OPERATIONAL CONSIDERATIONS",
    "  9.1 Regulatory and Ethical Considerations",
    "  9.2 Quality Control and Quality Assurance",
    "  9.3 Data Handling and Record Keeping",
    "  9.4 Publication Policy",
    "10. REFERENCES",
    "11. APPENDICES"
]

for item in toc_items:
    doc.add_paragraph(item)

doc.add_page_break()
print("✓ Table of contents created")

#############################################################################
# SECTION 1: PROTOCOL SYNOPSIS
#############################################################################

doc.add_heading('1. PROTOCOL SYNOPSIS', 1)

# Create synopsis table
synopsis_table = doc.add_table(rows=1, cols=2)
synopsis_table.style = 'Light List Accent 1'
synopsis_table.autofit = False
synopsis_table.allow_autofit = False

def add_synopsis_row(table, label, content):
    row = table.add_row()
    row.cells[0].text = label
    row.cells[1].text = content
    # Make label bold
    for paragraph in row.cells[0].paragraphs:
        for run in paragraph.runs:
            run.font.bold = True
    return row

# Fill synopsis table
add_synopsis_row(synopsis_table, "Protocol Title", 
    "A Phase 3, Randomized, Open-Label Study to Evaluate the Efficacy and Safety of KIT-188 "
    "Compared to Standard-of-Care Chemotherapy in Patients with Advanced or Metastatic Solid "
    "Tumors Following Progression on Anti-PD-(L)1 Inhibitor Therapy")

add_synopsis_row(synopsis_table, "Protocol Number", "KIT002-2025")

add_synopsis_row(synopsis_table, "Phase", "Phase 3")

add_synopsis_row(synopsis_table, "Study Design", 
    "This is a Phase 3, randomized, open-label, active-controlled, parallel-group, multicenter study.\n\n"
    "• Randomization: 1:1 ratio stratified by tumor type (NSCLC, GEA, SCCHN) and ECOG PS (0 or 1)\n"
    "• Treatment Groups:\n"
    "  - Experimental: KIT-188 120 μg/kg IV on Days 1, 8, 15 every 3 weeks\n"
    "  - Control: Investigator's choice chemotherapy per institutional guidelines\n"
    "• Treatment Duration: Until disease progression, unacceptable toxicity, or maximum 12 months\n"
    "• Primary Analysis: Event-driven, triggered by 340 PFS events")

add_synopsis_row(synopsis_table, "Study Population", 
    "Patients with histologically confirmed advanced or metastatic solid tumors (NSCLC, GEA, or SCCHN) "
    "who have documented disease progression during or after anti-PD-(L)1 inhibitor therapy")

add_synopsis_row(synopsis_table, "Key Inclusion Criteria",
    "• Histologically confirmed advanced/metastatic NSCLC, GEA, or SCCHN\n"
    "• Documented progression during or within 12 weeks after last dose of PD-(L)1 inhibitor\n"
    "• Measurable disease per RECIST v1.1\n"
    "• 1-3 prior lines of systemic therapy for advanced disease\n"
    "• Age ≥18 years\n"
    "• ECOG Performance Status 0-1\n"
    "• Adequate organ function\n"
    "• Life expectancy ≥12 weeks")

add_synopsis_row(synopsis_table, "Key Exclusion Criteria",
    "• Active or untreated CNS metastases (treated and stable ≥4 weeks permitted)\n"
    "• Prior anti-CCR8 therapy or regulatory T cell-targeting therapy\n"
    "• Prior chemotherapy after most recent PD-(L)1 progression\n"
    "• Systemic immunosuppression >10 mg/day prednisone equivalent within 2 weeks\n"
    "• Active autoimmune disease requiring systemic therapy\n"
    "• Known HIV, active HBV or HCV infection")

add_synopsis_row(synopsis_table, "Study Intervention",
    "KIT-188 Arm:\n"
    "• Dose: 120 μg/kg\n"
    "• Route: Intravenous infusion over 60 minutes\n"
    "• Schedule: Days 1, 8, and 15 of each 21-day cycle\n"
    "• Duration: Until progression, unacceptable toxicity, or 12 months (17 cycles maximum)\n\n"
    "Control Arm (Investigator's Choice):\n"
    "• NSCLC: Docetaxel, paclitaxel, or gemcitabine\n"
    "• GEA: FOLFIRI or paclitaxel\n"
    "• SCCHN: Cetuximab + platinum doublet, or taxane monotherapy\n"
    "• Per institutional guidelines and standard dosing schedules")

add_synopsis_row(synopsis_table, "Primary Objectives",
    "Co-primary objectives (both required for study success):\n\n"
    "1. To evaluate the efficacy of KIT-188 compared to standard-of-care chemotherapy as measured by "
    "Overall Response Rate (ORR), defined as the proportion of patients achieving Complete Response (CR) "
    "or Partial Response (PR) per RECIST Version 1.1 as assessed by blinded independent central review (BICR)\n\n"
    "2. To evaluate the efficacy of KIT-188 compared to standard-of-care chemotherapy as measured by "
    "Progression-Free Survival (PFS), defined as time from randomization to first documented disease "
    "progression per RECIST v1.1 by BICR or death from any cause")

add_synopsis_row(synopsis_table, "Secondary Objectives",
    "• To evaluate Duration of Response (DOR) in patients achieving CR or PR\n"
    "• To evaluate Disease Control Rate (DCR: CR + PR + SD ≥6 weeks)\n"
    "• To evaluate Overall Survival (OS)\n"
    "• To assess safety and tolerability of KIT-188\n"
    "• To assess immunomodulatory effects on tumor immune microenvironment\n"
    "• To characterize pharmacokinetics of KIT-188\n"
    "• To assess immunogenicity (anti-drug antibodies)")

add_synopsis_row(synopsis_table, "Exploratory Objectives",
    "• To explore biomarker relationships with efficacy (CCR8 expression, PD-L1, TMB, immune signatures)\n"
    "• To evaluate exposure-response relationships for efficacy and safety\n"
    "• To explore efficacy in pre-specified subgroups")

add_synopsis_row(synopsis_table, "Primary Endpoints",
    "Co-primary endpoints:\n"
    "1. Overall Response Rate (ORR) per RECIST v1.1 by BICR\n"
    "2. Progression-Free Survival (PFS) per RECIST v1.1 by BICR")

add_synopsis_row(synopsis_table, "Secondary Endpoints",
    "• Duration of Response (DOR)\n"
    "• Disease Control Rate (DCR)\n"
    "• Overall Survival (OS)\n"
    "• Safety: AEs, SAEs, laboratory abnormalities, vital signs\n"
    "• Pharmacodynamics: Changes in tumor immune infiltrate (CCR8+ Tregs, CD8+ T cells)\n"
    "• Pharmacokinetics: KIT-188 serum concentrations\n"
    "• Immunogenicity: Anti-drug antibodies")

add_synopsis_row(synopsis_table, "Sample Size",
    "• Total: 450 patients (225 per arm)\n"
    "• Rationale: 90% power to detect:\n"
    "  - ORR difference: 20% (control) vs 35% (KIT-188)\n"
    "  - PFS HR: 0.67\n"
    "• Requires 340 PFS events for primary analysis\n"
    "• Accounts for 10% dropout")

add_synopsis_row(synopsis_table, "Statistical Methods",
    "Primary Analysis Populations:\n"
    "• Intent-to-Treat (ITT) for efficacy\n"
    "• Safety for safety analyses\n\n"
    "ORR Analysis:\n"
    "• Stratified Cochran-Mantel-Haenszel test\n"
    "• Significance level: α=0.025 (two-sided)\n\n"
    "PFS Analysis:\n"
    "• Stratified log-rank test\n"
    "• Stratified Cox proportional hazards model\n"
    "• Significance level: α=0.025 (two-sided)\n\n"
    "Co-primary Design:\n"
    "• Both endpoints must achieve p<0.025 for full study success\n"
    "• Total α=0.05 split equally between endpoints")

add_synopsis_row(synopsis_table, "Study Duration",
    "• Screening: Up to 28 days\n"
    "• Treatment: Until progression, toxicity, or 12 months\n"
    "• Survival Follow-up: Every 12 weeks until death, withdrawal of consent, or study closure\n"
    "• Estimated Total Duration: Approximately 36 months from first patient enrolled")

add_synopsis_row(synopsis_table, "Study Centers",
    "Approximately 87 investigational sites across North America, Europe, and Asia-Pacific")

doc.add_page_break()
print("✓ Section 1: Protocol Synopsis created")

#############################################################################
# SECTION 2: INTRODUCTION
#############################################################################

doc.add_heading('2. INTRODUCTION', 1)

doc.add_heading('2.1 Study Rationale', 2)

rationale_text = """Advanced or metastatic solid tumors, including non-small cell lung cancer (NSCLC), 
gastroesophageal adenocarcinoma (GEA), and squamous cell carcinoma of the head and neck (SCCHN), represent 
a significant global health burden. Anti-PD-(L)1 immune checkpoint inhibitors have transformed the treatment 
landscape for these malignancies. However, many patients develop resistance to checkpoint inhibitor therapy, 
either demonstrating primary resistance (progression as best response) or developing acquired resistance 
after initial benefit.

Patients who progress on anti-PD-(L)1 therapy have limited effective treatment options. Standard-of-care 
chemotherapy in this setting typically achieves objective response rates of 15-25% with median 
progression-free survival of 3-5 months. Responses are generally of short duration (4-6 months), and 
patients face poor prognosis. This population represents a critical area of unmet medical need.

KIT-188 is a novel anti-CCR8 antibody-drug conjugate designed to selectively deplete CCR8-expressing 
tumor-infiltrating regulatory T cells (Tregs), a key mechanism of immune suppression and resistance to 
checkpoint inhibitor therapy. By targeting this distinct resistance mechanism, KIT-188 has the potential 
to provide meaningful clinical benefit to patients who have exhausted checkpoint inhibitor options.

This Phase 3 study is designed to definitively evaluate whether KIT-188 demonstrates superior efficacy 
compared to standard-of-care chemotherapy in patients with advanced solid tumors following progression 
on anti-PD-(L)1 therapy."""

doc.add_paragraph(rationale_text)

doc.add_heading('2.2 Background Information', 2)

doc.add_heading('2.2.1 Disease Background', 3)

disease_bg = """The three tumor types included in this study—NSCLC, GEA, and SCCHN—were selected based on:
- High unmet medical need in the post-checkpoint inhibitor setting
- Established use of PD-(L)1 inhibitors as standard of care
- Documented high levels of CCR8+ regulatory T cell infiltration in these tumor types

Non-Small Cell Lung Cancer (NSCLC):
Lung cancer is the leading cause of cancer-related mortality worldwide. NSCLC represents approximately 85% 
of lung cancers. Anti-PD-(L)1 therapy has become standard of care for advanced NSCLC, but resistance is 
common, and post-progression options are limited.

Gastroesophageal Adenocarcinoma (GEA):
GEA is an aggressive malignancy with poor prognosis. Checkpoint inhibitors have shown activity in GEA, 
particularly in PD-L1-positive or microsatellite instability-high tumors, but most patients progress on 
these therapies and have limited subsequent treatment options.

Squamous Cell Carcinoma of the Head and Neck (SCCHN):
SCCHN encompasses cancers of the oral cavity, pharynx, and larynx. Anti-PD-1 therapy has become standard 
treatment for recurrent/metastatic SCCHN, but response rates are modest (15-20%), and patients who progress 
have few effective alternatives."""

doc.add_paragraph(disease_bg)

doc.add_heading('2.2.2 Regulatory T Cells and Immune Resistance', 3)

treg_bg = """Tumor-infiltrating regulatory T cells (Tregs) play a central role in limiting anti-tumor immunity 
and resistance to immunotherapy. Tregs suppress effector T cell responses through multiple mechanisms:
- Secretion of immunosuppressive cytokines (IL-10, TGF-β)
- Consumption of IL-2, depriving effector T cells of this growth factor
- Expression of inhibitory receptors (CTLA-4, LAG-3)
- Direct cytolytic activity against effector cells

High levels of Treg infiltration in tumors are associated with:
- Poor prognosis across multiple cancer types
- Reduced response to checkpoint inhibitor therapy
- Shorter duration of response when responses occur

Importantly, Treg-mediated immunosuppression represents a distinct resistance mechanism from PD-1/PD-L1-mediated 
inhibition. Preclinical studies demonstrate that Tregs can limit anti-tumor immune responses even when checkpoint 
blockade removes PD-1/PD-L1 inhibition, suggesting that Treg depletion may overcome checkpoint inhibitor resistance."""

doc.add_paragraph(treg_bg)

doc.add_heading('2.2.3 CCR8 as a Therapeutic Target', 3)

ccr8_bg = """C-C chemokine receptor type 8 (CCR8) is highly and selectively expressed on tumor-infiltrating 
regulatory T cells across multiple cancer types. Key features of CCR8 as a therapeutic target include:

Selective Expression:
- CCR8 is preferentially expressed on tumor-infiltrating Tregs compared to peripheral Tregs
- Minimal expression on effector T cells (CD4+ and CD8+ T cells)
- Limited expression on non-immune cells
- This selectivity allows targeted depletion of tumor Tregs while preserving peripheral immune homeostasis

Functional Role:
- The CCR8 ligand CCL1 creates a chemokine gradient that recruits and retains CCR8+ Tregs within tumors
- CCR8 expression marks a subset of Tregs with highly immunosuppressive characteristics
- CCR8+ Tregs are enriched in tumor tissue compared to adjacent normal tissue

Preclinical Validation:
- Genetic deletion or antibody-mediated depletion of CCR8+ Tregs leads to:
  - Increased CD8+ T cell infiltration into tumors
  - Enhanced anti-tumor immune responses
  - Tumor growth inhibition in mouse models
  - No evidence of systemic autoimmunity
- CCR8-targeting approaches show synergistic activity with PD-1/PD-L1 blockade in preclinical models
- Activity observed across multiple tumor types (lung, gastric, head and neck, colorectal)"""

doc.add_paragraph(ccr8_bg)

doc.add_page_break()

doc.add_heading('2.2.4 KIT-188: Mechanism of Action and Nonclinical Data', 3)

kit188_bg = """KIT-188 is a humanized IgG1 monoclonal antibody-drug conjugate targeting CCR8. The molecule combines:

Antibody Component:
- High-affinity humanized anti-CCR8 antibody (KD = 0.8 nM)
- IgG1 Fc domain capable of mediating ADCC and ADCP
- Selectively binds CCR8 with minimal off-target binding

Cytotoxic Payload:
- Potent cytotoxic agent conjugated via cleavable linker
- Upon CCR8 binding and internalization, payload is released intracellularly
- Induces targeted cell death of CCR8-expressing cells

Dual Mechanism of Treg Depletion:
1. Cytotoxic payload-mediated cell death following internalization
2. Fc-mediated effector functions (ADCC, ADCP) leading to Treg elimination

Nonclinical Efficacy:
- Selectively depletes CCR8+ Tregs in human tumor explants ex vivo
- Demonstrates potent anti-tumor activity in humanized mouse models
- Increases CD8+ T cell infiltration and activation in tumors
- Shows synergistic activity with anti-PD-1 therapy in preclinical models
- Activity observed across multiple tumor types

Nonclinical Safety:
- Toxicology studies conducted in cynomolgus monkeys (relevant species expressing CCR8)
- No target-related toxicities observed at clinically relevant exposures
- Acceptable safety margin between efficacious and toxic doses
- No evidence of systemic autoimmunity or immune-related organ toxicity
- Hematologic findings (neutropenia, thrombocytopenia) were reversible and manageable"""

doc.add_paragraph(kit188_bg)

doc.add_heading('2.2.5 Clinical Experience with KIT-188', 3)

clinical_exp = """Phase 1 Study (KIT001-2022):
A first-in-human Phase 1 dose-escalation and expansion study evaluated KIT-188 in patients with advanced 
solid tumors. Key findings include:

Dose Escalation (40-200 μg/kg):
- No maximum tolerated dose (MTD) was reached
- Dose-limiting toxicities were not observed
- Pharmacokinetic analysis showed dose-proportional exposure
- Pharmacodynamic analysis demonstrated dose-dependent CCR8+ Treg depletion

Recommended Phase 2 Dose (RP2D):
- 120 μg/kg selected based on:
  - Optimal target engagement (>80% CCR8+ Treg depletion)
  - Acceptable safety profile
  - PK/PD modeling predicting maximal efficacy

Efficacy Signals (Expansion Cohort, N=25):
- Objective response rate: 28% (7/25 patients)
- Responses observed across multiple tumor types
- Responses seen in patients with prior checkpoint inhibitor therapy (including primary resistance)
- Median duration of response: 8.3 months

Pharmacodynamics:
- Median 68% reduction in CCR8+ Treg frequency in paired tumor biopsies
- Median 1.8-fold increase in CD8+ T cell frequency
- Greater Treg depletion correlated with clinical response

Safety:
- Most common AEs: fatigue (32%), nausea (24%), dizziness (16%)
- Most AEs were Grade 1-2
- Grade ≥3 AEs in 20% of patients
- Low incidence of immune-related AEs (<5%)
- No treatment-related deaths

These Phase 1 findings support the safety and preliminary efficacy of KIT-188 at 120 μg/kg and provide 
rationale for this Phase 3 study."""

doc.add_paragraph(clinical_exp)

doc.add_page_break()

doc.add_heading('2.3 Risk-Benefit Assessment', 2)

risk_benefit = """The risk-benefit profile of KIT-188 in this patient population is favorable:

Potential Benefits:
- Based on Phase 1 data, KIT-188 has demonstrated:
  - Preliminary anti-tumor activity (ORR 28%) in heavily pretreated patients
  - Activity in checkpoint inhibitor-resistant disease
  - Durable responses (median DOR 8.3 months)
  - Well-tolerated safety profile
- The mechanism of action (CCR8+ Treg depletion) addresses a fundamental resistance mechanism not targeted 
  by existing therapies
- Potential for meaningful clinical benefit in a population with high unmet need and limited options

Potential Risks:
- Adverse events associated with KIT-188 based on Phase 1 experience:
  - Common: fatigue, nausea, dizziness (mostly Grade 1-2)
  - Hematologic: cytopenias (neutropenia, thrombocytopenia) – manageable with dose delays
  - Infusion reactions: <10%, mostly Grade 1-2
  - Immune-related AEs: Low incidence (<5%)
- As an antibody-drug conjugate, theoretical risks include:
  - Myelosuppression from cytotoxic payload
  - Potential for immunogenicity (anti-drug antibodies)
- Theoretical risk of autoimmunity from Treg depletion
  - Not observed in Phase 1 or nonclinical studies
  - Selectivity for tumor Tregs vs. peripheral Tregs likely mitigates this risk

Comparison to Standard of Care:
- Standard-of-care chemotherapy in this setting typically achieves:
  - ORR: 15-25%
  - Median PFS: 3-5 months
  - Known toxicities: myelosuppression, neuropathy, alopecia, fatigue
- KIT-188 offers potential for:
  - Superior efficacy based on novel mechanism
  - Potentially more durable responses
  - Different safety profile (lower neurotoxicity, alopecia)

Overall Assessment:
The potential benefits of KIT-188—including meaningful anti-tumor activity through a novel mechanism in a 
population with high unmet need—outweigh the identified risks, which are manageable and consistent with 
other oncology therapeutics. The study is designed with appropriate safety monitoring and dose modification 
guidelines to minimize risks while evaluating potential benefit."""

doc.add_paragraph(risk_benefit)

doc.add_page_break()
print("✓ Section 2: Introduction created")

#############################################################################
# SECTION 3: STUDY OBJECTIVES AND ENDPOINTS
#############################################################################

doc.add_heading('3. STUDY OBJECTIVES AND ENDPOINTS', 1)

doc.add_heading('3.1 Primary Objectives and Endpoints', 2)

primary_obj = """This study employs a co-primary endpoint design. Both co-primary objectives must achieve 
statistical significance for the study to be considered a full success.

Primary Objective 1: Overall Response Rate
To evaluate the efficacy of KIT-188 compared to standard-of-care chemotherapy as measured by Overall 
Response Rate (ORR).

Primary Endpoint 1:
Overall Response Rate, defined as the proportion of patients achieving Complete Response (CR) or Partial 
Response (PR) per RECIST Version 1.1 as assessed by blinded independent central review (BICR) in the 
Intent-to-Treat (ITT) population.

Primary Objective 2: Progression-Free Survival
To evaluate the efficacy of KIT-188 compared to standard-of-care chemotherapy as measured by 
Progression-Free Survival (PFS).

Primary Endpoint 2:
Progression-Free Survival, defined as the time from randomization to first documented disease progression 
per RECIST Version 1.1 by BICR or death from any cause, whichever occurs first, in the ITT population.

Statistical Considerations for Co-Primary Design:
- Each endpoint will be tested at a significance level of α=0.025 (two-sided)
- Total study-wise α=0.05 is split equally between the two co-primary endpoints
- Both endpoints must achieve statistical significance (p<0.025) for full study success
- This approach controls the family-wise Type I error rate"""

doc.add_paragraph(primary_obj)

doc.add_heading('3.2 Secondary Objectives and Endpoints', 2)

secondary_obj = """Secondary Objective 1: Duration of Response
To evaluate the duration of objective response in patients treated with KIT-188 compared to standard-of-care 
chemotherapy.

Secondary Endpoint 1:
Duration of Response (DOR), defined as the time from first documented objective response (CR or PR) to 
disease progression per RECIST v1.1 by BICR or death from any cause, whichever occurs first, in responders.

Secondary Objective 2: Disease Control Rate
To evaluate the disease control rate in patients treated with KIT-188 compared to standard-of-care chemotherapy.

Secondary Endpoint 2:
Disease Control Rate (DCR), defined as the proportion of patients achieving CR, PR, or Stable Disease (SD) 
lasting ≥6 weeks per RECIST v1.1 by BICR in the ITT population.

Secondary Objective 3: Overall Survival
To evaluate overall survival in patients treated with KIT-188 compared to standard-of-care chemotherapy.

Secondary Endpoint 3:
Overall Survival (OS), defined as the time from randomization to death from any cause in the ITT population.
Note: OS data will be collected through long-term follow-up with planned interim analyses at 12, 18, and 24 
months after the primary efficacy analysis.

Secondary Objective 4: Safety and Tolerability
To assess the safety and tolerability of KIT-188 in this patient population.

Secondary Endpoints 4:
- Incidence and severity of adverse events (AEs) per NCI-CTCAE v5.0
- Incidence of serious adverse events (SAEs)
- Incidence of AEs leading to treatment discontinuation
- Changes in laboratory parameters (hematology, clinical chemistry)
- Changes in vital signs and ECOG performance status
- All assessed in the Safety population

Secondary Objective 5: Immunomodulatory Effects
To assess the effects of KIT-188 on the tumor immune microenvironment.

Secondary Endpoints 5 (Optional Biopsy Substudy):
- Change from baseline in CCR8+ regulatory T cell frequency in tumor tissue
- Change from baseline in total FOXP3+ regulatory T cell frequency
- Change from baseline in CD8+ T cell frequency
- Change from baseline in Treg:CD8 ratio
- Assessed by immunohistochemistry and flow cytometry in paired tumor biopsies

Secondary Objective 6: Pharmacokinetics
To characterize the pharmacokinetics of KIT-188.

Secondary Endpoints 6:
- Serum concentrations of KIT-188 at specified timepoints
- PK parameters: Cmax, Tmax, AUC, Ctrough, accumulation ratio, clearance, volume of distribution, half-life

Secondary Objective 7: Immunogenicity
To assess the immunogenicity of KIT-188.

Secondary Endpoints 7:
- Incidence of anti-drug antibodies (ADAs) to KIT-188
- Incidence of neutralizing antibodies (subset of ADA-positive patients)
- Correlation of ADA status with pharmacokinetics, efficacy, and safety"""

doc.add_paragraph(secondary_obj)

doc.add_heading('3.3 Exploratory Objectives and Endpoints', 2)

exploratory_obj = """Exploratory Objective 1: Biomarker Analyses
To explore relationships between baseline and on-treatment biomarkers and clinical outcomes.

Exploratory Endpoints 1:
- Baseline tumor CCR8 expression and relationship to efficacy
- Baseline PD-L1 expression (CPS) and relationship to efficacy
- Baseline tumor immune infiltration patterns and relationship to efficacy
- Baseline peripheral blood immune cell subsets and relationship to efficacy
- Changes in circulating cytokines/chemokines and relationship to efficacy
- Tumor mutational burden (TMB) and relationship to efficacy
- Immune gene expression signatures and relationship to efficacy

Exploratory Objective 2: Exposure-Response Relationships
To explore relationships between KIT-188 exposure and clinical outcomes.

Exploratory Endpoints 2:
- Relationship between KIT-188 serum concentrations and efficacy (ORR, PFS)
- Relationship between KIT-188 serum concentrations and safety (Grade ≥3 AEs, specific AE types)
- Impact of anti-drug antibodies on KIT-188 pharmacokinetics and efficacy

Exploratory Objective 3: Subgroup Analyses
To explore efficacy of KIT-188 in pre-specified subgroups.

Exploratory Endpoints 3:
Efficacy (ORR, PFS) in subgroups defined by:
- Tumor type (NSCLC, GEA, SCCHN)
- PD-L1 expression (CPS <1, 1-49, ≥50)
- Best response to prior PD-(L)1 therapy (CR/PR, SD, PD)
- Time from last PD-(L)1 dose (<6 weeks, ≥6 weeks)
- Number of prior lines of therapy (1, 2, ≥3)
- ECOG performance status (0, 1)
- Age (<65, ≥65 years)
- Sex (male, female)
- Geographic region
- Baseline tumor burden (below vs. above median sum of target lesion diameters)

Exploratory Objective 4: Quality of Life
To explore the impact of KIT-188 on patient-reported outcomes and quality of life.

Exploratory Endpoints 4:
- Changes in EORTC QLQ-C30 scores
- Changes in tumor-specific quality of life questionnaires (QLQ-LC13 for NSCLC, QLQ-OG25 for GEA, QLQ-H&N35 for SCCHN)
- Time to deterioration in quality of life scores"""

doc.add_paragraph(exploratory_obj)

doc.add_page_break()
print("✓ Section 3: Objectives and Endpoints created")

#############################################################################
# SECTION 4: STUDY DESIGN
#############################################################################

doc.add_heading('4. STUDY DESIGN', 1)

doc.add_heading('4.1 Overall Design', 2)

overall_design = """This is a Phase 3, randomized, open-label, active-controlled, parallel-group, multicenter 
study evaluating the efficacy and safety of KIT-188 compared to investigator's choice standard-of-care 
chemotherapy in patients with advanced or metastatic solid tumors (NSCLC, GEA, or SCCHN) who have progressed 
during or after anti-PD-(L)1 inhibitor therapy.

Study Schema:

[SCREENING PERIOD: Up to 28 days]
↓
[RANDOMIZATION 1:1]
Stratification Factors:
- Tumor type (NSCLC / GEA / SCCHN)
- ECOG PS (0 / 1)
↓                                    ↓
[KIT-188 ARM]                    [CONTROL ARM]
KIT-188 120 μg/kg IV             Investigator's Choice:
Days 1, 8, 15                    • NSCLC: Docetaxel/Paclitaxel/Gemcitabine
Every 21 days                    • GEA: FOLFIRI/Paclitaxel
                                 • SCCHN: Cetuximab+Platinum or Taxane
↓                                    ↓
[TREATMENT PERIOD]
Until:
- Disease progression (per RECIST v1.1)
- Unacceptable toxicity
- Completion of 12 months (17 cycles for KIT-188)
- Withdrawal of consent
- Death

Tumor Assessments:
- Every 6 weeks (±7 days) for first 48 weeks
- Every 9 weeks (±7 days) thereafter
- At End of Treatment

↓
[SURVIVAL FOLLOW-UP PERIOD]
- Every 12 weeks (±14 days)
- Until death, withdrawal of consent, or study closure
- Collect: Survival status, subsequent anti-cancer therapies

Key Design Features:
- Randomization via central Interactive Response Technology (IRT) system
- Open-label treatment administration
- Blinded Independent Central Review (BICR) for all tumor imaging to assess efficacy endpoints
- Optional biopsy substudy (baseline + on-treatment at Cycle 2 Day 10)
- Event-driven primary analysis (triggered by 340 PFS events)
- Planned duration: Enrollment ~18 months, Primary analysis ~18 months after last patient randomized"""

doc.add_paragraph(overall_design)

doc.add_heading('4.2 Scientific Rationale for Study Design', 2)

design_rationale = """Randomized, Controlled Design:
A randomized, controlled design is the gold standard for demonstrating treatment efficacy and is required 
by regulatory authorities for Phase 3 registration studies. Random assignment minimizes selection bias and 
ensures balance of known and unknown prognostic factors between treatment arms.

Choice of Control Arm:
Investigator's choice chemotherapy represents current standard of care for patients progressing on 
anti-PD-(L)1 therapy. This approach:
- Reflects real-world clinical practice where no single chemotherapy regimen is universally used
- Allows treatment selection appropriate to each tumor type
- Is ethically appropriate as all control regimens are established standard-of-care options
- Provides a clinically relevant comparator for regulatory evaluation

Open-Label Design with BICR:
The study is open-label (patients and investigators aware of treatment assignment) because:
- Blinding is impractical given different routes, schedules, and toxicity profiles of treatments
- Blinding would require placebo infusions and chemotherapy, creating unnecessary patient burden
- The primary efficacy endpoints (ORR and PFS) are assessed by Blinded Independent Central Review (BICR), 
  which minimizes potential bias in outcome assessment
- BICR uses masked radiologists who are unaware of treatment assignment, clinical data, or patient outcomes
- This design is accepted by regulatory authorities and commonly used in oncology trials

Stratification Factors:
Randomization is stratified by:
- Tumor type (NSCLC, GEA, SCCHN): These tumor types have different prognoses and response rates to therapy
- ECOG PS (0 vs. 1): Performance status is a strong prognostic factor for survival

Stratification ensures balance of these prognostic factors between treatment arms and is incorporated into 
statistical analyses.

Co-Primary Endpoint Design:
The study uses two co-primary endpoints (ORR and PFS):
- ORR provides direct evidence of anti-tumor activity and is an early indicator of treatment benefit
- PFS provides evidence of sustained disease control and captures both responses and stable disease
- Together, they provide comprehensive evidence of clinical benefit
- Both endpoints are objective, measurable, and assessed by BICR
- Regulatory authorities accept both endpoints for oncology approvals
- Both endpoints must achieve statistical significance for full study success

Event-Driven Analysis:
The primary PFS analysis is event-driven (triggered by 340 PFS events) rather than time-driven because:
- Ensures adequate statistical power regardless of actual event rate
- Is standard practice for time-to-event endpoints
- Allows definitive assessment of treatment effect

Sample Size and Study Duration:
- 450 patients (225 per arm) provides 90% power for both co-primary endpoints
- Enrollment period: ~18 months (based on site activation and enrollment rates)
- Time to 340 PFS events: ~18 months after last patient randomized (based on projected event rate)
- Total study duration: ~36 months from first patient enrolled"""

doc.add_paragraph(design_rationale)

doc.add_heading('4.3 Justification for Dose', 2)

dose_justification = """The KIT-188 dose of 120 μg/kg administered on Days 1, 8, and 15 every 21 days was selected 
based on comprehensive evaluation of Phase 1 data:

Phase 1 Dose-Escalation:
- Doses evaluated: 40, 80, 120, 160, 200 μg/kg
- Schedule: Days 1, 8, 15 every 21 days
- No maximum tolerated dose (MTD) reached
- No dose-limiting toxicities observed

Pharmacokinetic Considerations:
- Dose-proportional PK observed across dose range
- 120 μg/kg achieved target steady-state concentrations based on nonclinical efficacy models
- Adequate drug exposure maintained throughout 21-day cycle

Pharmacodynamic Considerations:
- 120 μg/kg achieved >80% median reduction in CCR8+ tumor-infiltrating Tregs
- This degree of Treg depletion was associated with clinical responses
- Higher doses (160, 200 μg/kg) did not substantially increase Treg depletion
- Optimal target engagement achieved at 120 μg/kg

Efficacy Considerations:
- Preliminary anti-tumor activity observed at 120 μg/kg (ORR 28% in expansion cohort)
- Responses seen across tumor types
- Median duration of response 8.3 months
- PK/PD modeling predicted maximal efficacy at 120 μg/kg

Safety Considerations:
- Well-tolerated at 120 μg/kg
- Most AEs Grade 1-2 (fatigue, nausea, dizziness)
- Grade ≥3 AE rate 20%
- Low incidence of immune-related AEs (<5%)
- Acceptable safety margin above efficacious dose

Days 1, 8, 15 Schedule Rationale:
- Three doses per cycle provide sustained drug exposure
- Allows recovery of potential hematologic toxicity between cycles
- Days 1, 8, 15 every 21 days is a standard ADC dosing schedule
- Well-tolerated in Phase 1 with high treatment compliance

Duration of Treatment:
- Treatment continues until progression, unacceptable toxicity, or 12 months (17 cycles)
- 12-month cap based on:
  - Median PFS expected to be <12 months (most patients will progress before 12 months)
  - Limiting long-term exposure while allowing patients to derive full benefit
  - Precedent from other oncology trials with treatment duration caps

Dose Modifications:
- No dose reductions permitted (would compromise efficacy)
- Dose delays up to 2 weeks allowed for toxicity management
- Provides flexibility to manage toxicities while maintaining efficacious dose"""

doc.add_paragraph(dose_justification)

doc.add_heading('4.4 End of Study Definition', 2)

end_of_study = """The end of study is defined as the date of the last visit of the last patient in the study.

For individual patients:
- Treatment period ends when patient discontinues study treatment (for any reason)
- Survival follow-up period continues until death, withdrawal of consent, or study closure

For the overall study:
- Primary analysis will be conducted when 340 PFS events have occurred
- Survival follow-up will continue after primary analysis for OS assessment
- Planned interim OS analyses at 12, 18, and 24 months after primary analysis
- Final study closure will occur when:
  - Final OS analysis is complete (approximately 330 deaths, representing ~74% maturity), OR
  - Sponsor determines continued follow-up is no longer feasible or meaningful
  
- All patients still in survival follow-up at final study closure will be transitioned to long-term survival 
  follow-up through medical record review or public death registries, with appropriate consent"""

doc.add_paragraph(end_of_study)

doc.add_page_break()
print("✓ Section 4: Study Design created")

#############################################################################
# SECTION 5: STUDY POPULATION
#############################################################################

doc.add_heading('5. STUDY POPULATION', 1)

doc.add_heading('5.1 Inclusion Criteria', 2)

inclusion_text = """Participants are eligible to be included in the study only if all of the following criteria apply:

1. Age ≥18 years at the time of signing the informed consent form

2. Histologically or cytologically confirmed diagnosis of one of the following advanced or metastatic solid tumors:
   a) Non-small cell lung cancer (NSCLC) without actionable genomic alterations (EGFR, ALK, ROS1, BRAF V600E, MET exon 14 skipping, RET, NTRK, KRAS G12C if approved therapies available)
   b) Gastroesophageal adenocarcinoma (GEA), including gastric, gastroesophageal junction, or lower esophageal adenocarcinoma
   c) Squamous cell carcinoma of the head and neck (SCCHN), including oral cavity, oropharynx, hypopharynx, or larynx

3. Documented disease progression during or following treatment with an anti-PD-1 or anti-PD-L1 inhibitor:
   a) Must have received ≥2 cycles (or ≥6 weeks) of anti-PD-(L)1 therapy in the advanced/metastatic setting
   b) Progressive disease documented by radiographic assessment per RECIST v1.1
   c) Anti-PD-(L)1 therapy may have been administered as monotherapy or in combination with chemotherapy
   d) Prior anti-PD-(L)1 therapy in the adjuvant or neoadjuvant setting is allowed if recurrence occurred ≤6 months after completion

4. Measurable disease according to RECIST Version 1.1 as assessed by investigator:
   a) At least one lesion that can be accurately measured in at least one dimension
   b) Longest diameter ≥10 mm by CT scan or MRI (≥15 mm for lymph nodes)
   c) Lesions in previously irradiated areas are considered measurable if progression has been documented following radiation

5. Eastern Cooperative Oncology Group (ECOG) performance status of 0 or 1

6. Life expectancy ≥12 weeks in the opinion of the investigator

7. Adequate organ function as defined by the following laboratory values (obtained ≤14 days prior to randomization):

   Hematologic:
   • Absolute neutrophil count (ANC) ≥1,500/μL
   • Platelet count ≥100,000/μL
   • Hemoglobin ≥9.0 g/dL (transfusion and/or growth factor support allowed)

   Hepatic:
   • Total bilirubin ≤1.5 × upper limit of normal (ULN); OR
   • Direct bilirubin ≤ULN for participants with total bilirubin >1.5 × ULN
   • Aspartate aminotransferase (AST) and alanine aminotransferase (ALT) ≤2.5 × ULN; OR
   • ≤5.0 × ULN for participants with documented liver metastases
   • Albumin ≥2.8 g/dL

   Renal:
   • Creatinine clearance ≥40 mL/min (calculated using Cockcroft-Gault formula or measured by 24-hour urine collection)

   Coagulation:
   • International normalized ratio (INR) or prothrombin time (PT) ≤1.5 × ULN
   • Activated partial thromboplastin time (aPTT) ≤1.5 × ULN
   • Exception: Participants receiving anticoagulant therapy are eligible if PT/INR/aPTT is within therapeutic range of intended use

8. Women of childbearing potential must have a negative serum pregnancy test within 72 hours prior to randomization

9. Women of childbearing potential and male participants with partners of childbearing potential must agree to use highly effective contraception (failure rate <1% per year) from the time of informed consent through 6 months after the last dose of study treatment. Acceptable methods include:
   • Combined (estrogen and progestogen) hormonal contraception (oral, intravaginal, transdermal)
   • Progestogen-only hormonal contraception (oral, injectable, implantable)
   • Intrauterine device (IUD)
   • Intrauterine hormone-releasing system (IUS)
   • Bilateral tubal occlusion
   • Vasectomized partner (with documented azoospermia)
   • Sexual abstinence (if this is the participant's preferred and usual lifestyle)

10. Willing and able to comply with all protocol requirements, including tumor assessments, biopsies (if applicable), blood sample collection, and follow-up visits

11. Capable of giving signed informed consent, which includes compliance with the requirements and restrictions listed in the informed consent form and in this protocol"""

doc.add_paragraph(inclusion_text)

doc.add_heading('5.2 Exclusion Criteria', 2)

exclusion_text = """Participants are excluded from the study if any of the following criteria apply:

Medical History and Concurrent Diseases:

1. Active central nervous system (CNS) metastases or leptomeningeal disease. Participants with previously treated brain metastases are eligible if:
   a) Metastases are radiographically stable for ≥4 weeks after completion of definitive therapy
   b) No requirement for immunosuppressive doses of corticosteroids (>10 mg/day prednisone or equivalent) for ≥2 weeks prior to randomization
   c) No neurological symptoms or signs of CNS disease progression

2. Spinal cord compression unless definitively treated with surgery and/or radiation and patient has been clinically stable for ≥4 weeks prior to randomization

3. History of another malignancy within 3 years prior to randomization, with the following exceptions:
   a) Malignancy treated with curative intent and no known active disease present for ≥3 years before randomization
   b) Adequately treated non-melanoma skin cancer or lentigo maligna without evidence of disease
   c) Adequately treated carcinoma in situ without evidence of disease
   d) Low-risk prostate cancer on active surveillance

4. Active autoimmune disease requiring systemic immunosuppressive therapy within 2 years prior to randomization. Exceptions include:
   a) Type 1 diabetes mellitus on stable insulin regimen
   b) Hypothyroidism on stable hormone replacement
   c) Vitiligo, psoriasis, alopecia, or other skin conditions not requiring systemic therapy
   d) Celiac disease controlled by diet alone

5. History of idiopathic pulmonary fibrosis, organizing pneumonia, drug-induced pneumonitis, idiopathic pneumonitis, or evidence of active pneumonitis on screening chest CT scan

6. History of severe hypersensitivity reactions to monoclonal antibodies (Grade ≥3)

7. Known history of active tuberculosis (TB), hepatitis B virus (HBV), or hepatitis C virus (HCV):
   a) HBV: Positive HBV surface antigen (HBsAg) or detectable HBV DNA
   b) HCV: Positive HCV antibody and detectable HCV RNA (participants with positive HCV antibody but undetectable HCV RNA are eligible)
   c) TB: Active TB or history of incompletely treated TB

8. Known history of human immunodeficiency virus (HIV) infection. Participants with controlled HIV (CD4 count ≥350 cells/μL and undetectable viral load on stable antiretroviral therapy) may be eligible after discussion with medical monitor.

9. Clinically significant cardiovascular disease within 6 months prior to randomization:
   a) Myocardial infarction
   b) Unstable angina
   c) Congestive heart failure (New York Heart Association Class III-IV)
   d) Cerebrovascular accident or transient ischemic attack
   e) Ventricular arrhythmia requiring medication

10. Uncontrolled hypertension (systolic BP >160 mmHg or diastolic BP >100 mmHg despite optimal medical management)

11. Active infection requiring systemic antibacterial, antifungal, or antiviral therapy ≤2 weeks prior to randomization

12. Major surgical procedure ≤4 weeks prior to randomization or anticipation of need for major surgery during study treatment (excluding diagnostic biopsy or vascular access procedures)

Prior/Concomitant Therapy:

13. Received more than 3 prior lines of systemic therapy for advanced or metastatic disease (prior adjuvant/neoadjuvant therapy does not count as a line)

14. Prior treatment with any CCR8-targeted therapy or investigational agent targeting regulatory T cells

15. Systemic anticancer therapy (chemotherapy, targeted therapy, immunotherapy) ≤3 weeks or ≤5 half-lives (whichever is shorter) prior to randomization

16. Radiotherapy ≤2 weeks prior to randomization. Exception: Palliative radiotherapy to bone lesions is allowed if completed ≥1 week prior to randomization and did not involve target lesions used for RECIST assessment.

17. Live vaccine ≤4 weeks prior to randomization

18. Systemic immunosuppressive medications (including but not limited to prednisone, cyclophosphamide, azathioprine, methotrexate, thalidomide, anti-TNF agents) ≤2 weeks prior to randomization. Exceptions:
    a) Intranasal, inhaled, topical, or local steroid injections
    b) Systemic corticosteroids at physiologic doses ≤10 mg/day prednisone or equivalent
    c) Steroids as premedication for hypersensitivity reactions

19. Use of herbal supplements or medications with immune-stimulating properties ≤2 weeks prior to randomization

Prior/Concurrent Clinical Study Experience:

20. Treatment with any investigational agent ≤4 weeks or ≤5 half-lives (whichever is shorter) prior to randomization

21. Concurrent enrollment in another therapeutic clinical trial

Other Exclusions:

22. Pregnant or breastfeeding women, or planning to become pregnant or father a child within 6 months after the last dose of study treatment

23. Known hypersensitivity to any component of KIT-188 or standard-of-care chemotherapy agents

24. Any condition (medical, social, psychological) that, in the opinion of the investigator, would compromise the participant's ability to participate in the study or confound the interpretation of study results

25. Legal incapacity or limited legal capacity

26. Prisoners or participants who are involuntarily incarcerated

27. Participants who are compulsorily detained for treatment of either a psychiatric or physical illness"""

doc.add_paragraph(exclusion_text)

doc.add_heading('5.3 Lifestyle Considerations', 2)

lifestyle_text = """Participants must adhere to the following lifestyle considerations from the time of signing informed consent through 6 months after the last dose of study treatment:

Contraception Requirements:

Women of childbearing potential (WOCBP) are defined as premenopausal females capable of becoming pregnant. This does not include females who meet any of the following conditions:
• Post-menopausal (≥12 months of spontaneous amenorrhea with FSH level in postmenopausal range)
• Surgically sterile (bilateral oophorectomy, bilateral tubal ligation, or hysterectomy)

WOCBP must have a negative serum pregnancy test at screening and must agree to use highly effective contraception (failure rate <1% per year when used consistently and correctly) from screening through 6 months after the last dose of study treatment.

Male participants with female partners of childbearing potential must agree to use a barrier method of contraception (male condom) from randomization through 6 months after the last dose of study treatment. Male participants should refrain from donating sperm during this period.

Alcohol and Substance Use:

Participants should limit alcohol consumption and avoid excessive use during the study. Specifically:
• No alcohol consumption within 24 hours before and after study drug administration
• Alcohol consumption should not exceed 2 standard drinks per day for men or 1 standard drink per day for women

Use of illicit drugs is prohibited during the study.

Dietary Restrictions:

No specific dietary restrictions are required unless medically indicated for management of treatment-related adverse events or underlying medical conditions.

Vaccination:

Live vaccines should be avoided from 4 weeks prior to randomization through 6 months after the last dose of study treatment.

Inactivated vaccines (e.g., influenza, pneumococcal) may be administered per local recommendations, preferably >2 weeks before or after study drug administration when feasible.

Sun Exposure:

Participants should limit sun exposure and use appropriate sun protection (SPF ≥30 sunscreen, protective clothing) due to potential photosensitivity associated with study treatment.

Travel:

No travel restrictions, but participants must be able to attend all required study visits. Investigator approval is required before international travel to ensure adequate medical support is available.

Blood and Tissue Donation:

Participants should not donate blood during the study and for 6 months after the last dose of study treatment.

Participants should not donate organs or tissues for transplantation during the study and for 6 months after the last dose of study treatment."""

doc.add_paragraph(lifestyle_text)

doc.add_heading('5.4 Screen Failures', 2)

screen_failure_text = """Screen failures are defined as participants who consent to participate in the clinical study but are not subsequently randomly assigned to study treatment.

A minimal amount of screening data will be collected for screen failures to allow for the evaluation of screening processes and feasibility of eligibility criteria. The following data will be collected:
• Date of informed consent
• Demographics (age, sex, race, ethnicity)
• Primary reason for screen failure
• Relevant laboratory values or medical history that led to screen failure

Screen failures may be re-screened once if the reason for initial screen failure is resolved and if approved by the medical monitor. Examples include:
• Laboratory values outside acceptable range that normalize with appropriate management
• Active infection that resolves with treatment
• Concurrent medication that can be discontinued

Participants who are re-screened will sign a new informed consent form and be assigned a new screening number.

Screen failure data will be maintained in the clinical trial database and may be included in aggregate summaries but will not be included in efficacy or safety analyses.

All screen failures will be followed for serious adverse events (SAEs) that occur after informed consent is signed and before the participant is officially determined to be a screen failure. Such SAEs must be reported according to Section 7.4."""

doc.add_paragraph(screen_failure_text)

doc.add_page_break()

#############################################################################
# SECTION 6: STUDY INTERVENTION
#############################################################################

doc.add_heading('6. STUDY INTERVENTION', 1)

doc.add_heading('6.1 Study Intervention(s) Administration', 2)

doc.add_heading('6.1.1 KIT-188 Administration', 3)

kit188_admin = """Investigational Product: KIT-188

Description:
KIT-188 is an antibody-drug conjugate (ADC) consisting of a humanized IgG1 monoclonal antibody directed against CCR8 conjugated to a cytotoxic payload via a protease-cleavable linker. The drug product is supplied as a sterile, preservative-free, lyophilized powder in single-use vials for intravenous administration.

Dosage and Administration:
• Dose: 120 μg/kg body weight
• Route: Intravenous infusion
• Schedule: Days 1, 8, and 15 of each 21-day cycle
• Duration: Until disease progression, unacceptable toxicity, withdrawal of consent, or completion of 12 months (17 cycles), whichever occurs first

Preparation:
1. Calculate the required dose based on the participant's body weight measured within 72 hours of infusion
2. Determine the number of vials needed:
   - Each vial contains 50 mg of KIT-188
   - Total dose (mg) = body weight (kg) × 0.120 mg/kg
3. Reconstitute each vial with 10 mL Sterile Water for Injection, USP
   - Gently swirl vial to dissolve powder (do not shake)
   - Allow up to 5 minutes for complete dissolution
   - Reconstituted solution contains 5 mg/mL KIT-188
4. Visually inspect reconstituted solution:
   - Should be clear to slightly opalescent, colorless to pale yellow
   - Discard if solution contains visible particles or is discolored
5. Withdraw required volume from vial(s) and dilute in 250 mL 0.9% Sodium Chloride Injection, USP in a polyvinyl chloride (PVC) or polyolefin infusion bag
6. Gently invert bag to mix (do not shake)
7. Use within 8 hours of reconstitution when stored at room temperature (15-25°C) or within 24 hours when refrigerated (2-8°C)

Administration:
1. Use a dedicated IV line with an in-line or add-on 0.2 or 0.22-micron filter
2. First infusion (Cycle 1, Day 1):
   - Administer over 90 minutes (±10 minutes)
   - Monitor participant for infusion reactions during infusion and for 1 hour post-infusion
3. Subsequent infusions (if no infusion reactions with prior dose):
   - May be shortened to 60 minutes (±10 minutes)
   - Monitor participant for 30 minutes post-infusion
4. Flush line with 0.9% Sodium Chloride Injection, USP after infusion completion
5. Do not administer as an IV push or bolus
6. Do not mix with other medications

Premedication:
Not routinely required. However, premedication may be administered at investigator discretion for participants who experience infusion reactions:
• Acetaminophen 500-1000 mg PO 30-60 minutes before infusion
• Diphenhydramine 25-50 mg PO/IV 30-60 minutes before infusion
• Dexamethasone 8 mg PO/IV (for Grade ≥2 infusion reactions on prior infusion)

Management of Infusion Reactions:
See Section 7.3.3 for detailed guidance on management of infusion-related reactions.

Dosing Considerations:
• Body weight should be measured at baseline and on Day 1 of each cycle
• If body weight changes by ≥10% from baseline, adjust the dose accordingly
• If a dose is missed, administer as soon as possible if within 3 days of scheduled dose
• If >3 days past scheduled dose, skip the missed dose and resume with next scheduled dose
• Do not administer two doses to make up for a missed dose

Storage and Handling:
• Store unopened vials refrigerated at 2-8°C in original carton to protect from light
• Do not freeze
• Refer to Pharmacy Manual for complete handling, storage, and accountability requirements"""

doc.add_paragraph(kit188_admin)

doc.add_heading('6.1.2 Standard-of-Care Chemotherapy Administration', 3)

control_admin = """Control Arm: Investigator's Choice Standard-of-Care Chemotherapy

Participants randomized to the control arm will receive investigator's choice of standard-of-care chemotherapy appropriate for their tumor type. The choice of regimen must be specified prior to randomization and documented in the eCRF.

Acceptable Regimens by Tumor Type:

Non-Small Cell Lung Cancer (NSCLC):
• Docetaxel 75 mg/m² IV on Day 1 every 21 days
• Paclitaxel 200 mg/m² IV on Day 1 every 21 days
• Gemcitabine 1000-1250 mg/m² IV on Days 1 and 8 every 21 days
• Pemetrexed 500 mg/m² IV on Day 1 every 21 days (non-squamous only)

Gastroesophageal Adenocarcinoma (GEA):
• FOLFIRI: Irinotecan 180 mg/m² IV + leucovorin 400 mg/m² IV + 5-FU 400 mg/m² IV bolus + 5-FU 2400 mg/m² IV continuous infusion over 46 hours on Day 1 every 14 days
• Paclitaxel 80 mg/m² IV weekly (Days 1, 8, 15 every 28 days)
• Ramucirumab 8 mg/kg IV + paclitaxel 80 mg/m² IV on Days 1 and 15 every 28 days (if not previously received)

Squamous Cell Carcinoma of the Head and Neck (SCCHN):
• Cetuximab 400 mg/m² IV loading dose, then 250 mg/m² IV weekly + Cisplatin 75-100 mg/m² IV or Carboplatin AUC 5 IV on Day 1 every 21 days
• Cetuximab (as above) + Docetaxel 75 mg/m² IV on Day 1 every 21 days
• Paclitaxel 175 mg/m² IV on Day 1 every 21 days
• Methotrexate 40 mg/m² IV weekly

Administration Guidelines:
• All chemotherapy regimens should be administered according to institutional standards and FDA-approved labeling
• Dose modifications for toxicity should follow institutional guidelines or package insert recommendations
• Standard premedications and supportive care (antiemetics, growth factors, hydration) should be administered per institutional practice
• Treatment continues until disease progression, unacceptable toxicity, withdrawal of consent, or completion of 12 months
• After 12 months, participants may continue standard-of-care chemotherapy at investigator discretion off-study

Restrictions:
• No concurrent immunotherapy (anti-PD-1, anti-PD-L1, anti-CTLA-4) is permitted
• No concurrent investigational agents are permitted
• Participants should not switch between chemotherapy regimens unless medically necessary (e.g., intolerance, hypersensitivity)
• Any changes to chemotherapy regimen must be documented with rationale in eCRF and discussed with medical monitor

Documentation:
• For each cycle, record in eCRF:
  - Specific regimen and dose administered
  - Date and time of administration
  - Any dose modifications and rationale
  - Premedications and supportive care administered
  - Concomitant medications

Refer to Pharmacy Manual for detailed preparation, administration, and handling procedures for specific chemotherapy agents."""

doc.add_paragraph(control_admin)

doc.add_heading('6.2 Preparation/Handling/Storage/Accountability', 2)

handling_text = """Investigational Product Accountability:

The investigator or designee is responsible for ensuring that all study interventions are properly received, stored, dispensed, and accounted for throughout the study.

Receipt and Storage:
• Upon receipt of study drug shipment, verify contents against packing slip
• Inspect for damage or temperature excursions during shipping
• Record receipt in drug accountability log
• Store KIT-188 vials at 2-8°C in a secure, limited-access location
• Store in original carton to protect from light
• Do not freeze
• Maintain temperature logs with daily recordings

Dispensing:
• Study drug should only be dispensed to participants enrolled in the study
• Prior to dispensing, verify:
  - Participant eligibility
  - Randomization assignment
  - Appropriate dose calculation
• Document dispensing in drug accountability log and participant-specific records
• Provide dosing instructions to nursing staff

Accountability:
• Maintain complete drug accountability records including:
  - Receipt records (date, quantity, lot number, expiry date)
  - Dispensing records (participant ID, date, quantity, lot number)
  - Return records (date, quantity, lot number, reason for return)
  - Destruction records (date, quantity, lot number, witness)
• Reconcile inventory monthly
• Report discrepancies immediately to sponsor

Returns and Destruction:
• Unused, expired, or partially used study drug should be returned to sponsor or destroyed per sponsor instructions
• Document all returns and destructions in accountability log
• Do not discard study drug with regular waste
• Destruction must be witnessed by two individuals (one must be investigator or pharmacist)

Pharmacy Manual:
A detailed Pharmacy Manual will be provided to each site pharmacy containing:
• Complete preparation and administration procedures
• Stability and storage requirements
• Compatibility information
• Drug accountability forms
• Standard operating procedures
• Contact information for drug supply and technical questions

Study Drug Compliance:
• For KIT-188, compliance is monitored through IV administration records
• For standard-of-care chemotherapy, compliance is monitored through pharmacy dispensing records
• Document any missed doses, dose delays, or dose modifications in eCRF with reason

Temperature Excursions:
• If temperature excursion occurs (outside 2-8°C), document details:
  - Duration of excursion
  - Temperature range during excursion
  - Affected vials (lot numbers)
• Contact sponsor immediately for disposition instructions
• Do not use affected vials until sponsor approval received

Resupply Procedures:
• Monitor inventory levels and request resupply when needed
• Allow adequate lead time for shipping (minimum 2 weeks)
• Coordinate resupply with site monitor
• Emergency resupply available through sponsor medical monitor"""

doc.add_paragraph(handling_text)

doc.add_heading('6.3 Measures to Minimize Bias: Randomization and Blinding', 2)

randomization_text = """Randomization:

Eligible participants will be randomly assigned in a 1:1 ratio to receive either:
• KIT-188, or
• Investigator's choice standard-of-care chemotherapy

Randomization will be performed centrally using an Interactive Response Technology (IRT) system.

Stratification Factors:
Randomization will be stratified by the following factors to ensure balance between treatment arms:
1. Tumor type:
   • Non-small cell lung cancer (NSCLC)
   • Gastroesophageal adenocarcinoma (GEA)
   • Squamous cell carcinoma of the head and neck (SCCHN)

2. ECOG Performance Status:
   • 0
   • 1

Randomization Procedures:
1. After confirming participant eligibility and obtaining informed consent, site staff will access the IRT system
2. Enter required participant information and stratification factors
3. Select planned standard-of-care chemotherapy regimen (for participants who may be assigned to control arm)
4. IRT system will provide randomization assignment and unique participant identification number
5. Randomization assignment must be documented in participant's source records and eCRF
6. Once randomized, treatment assignment cannot be changed

Randomization Schedule:
• The randomization schedule will be computer-generated by an independent biostatistician not involved in study conduct
• The schedule will use permuted blocks to maintain balance between arms
• Block sizes will not be disclosed to maintain allocation concealment
• Only the independent statistician and IRT system administrators will have access to the randomization schedule

Blinding:

This is an open-label study; therefore, participants, investigators, and study staff will be aware of treatment assignment. The open-label design is necessary because:
• Different routes of administration (IV infusion for KIT-188 vs. various chemotherapy regimens)
• Different administration schedules and toxicity profiles
• Blinding would require placebo infusions of both treatments, creating unnecessary participant burden
• The primary efficacy endpoints will be assessed by Blinded Independent Central Review (BICR) to minimize bias

Blinded Independent Central Review (BICR):

To minimize potential bias in efficacy assessments, all radiographic images will be evaluated by BICR:

Structure:
• Central imaging vendor will be contracted to perform BICR
• Panel of independent, board-certified radiologists masked to:
  - Treatment assignment
  - Clinical data
  - Patient outcomes
  - Investigator assessments
• Radiologists will have expertise in oncologic imaging and RECIST v1.1

Procedures:
• All imaging (CT or MRI scans) will be uploaded to central imaging vendor's secure portal within 72 hours of acquisition
• Images will be de-identified and randomized for review
• Two independent radiologists will review each scan and provide RECIST v1.1 assessments
• Discrepant reads will be adjudicated by a third radiologist
• BICR assessments will be used for all primary and secondary efficacy analyses

Quality Control:
• Imaging vendor will provide image quality review and reject inadequate scans
• Sites will be notified of protocol deviations in imaging acquisition
• Regular training and calibration meetings for BICR radiologists

Unblinding Provisions:
Since this is an open-label study, no formal unblinding procedures are required. However:
• The randomization schedule remains blinded to all study personnel except authorized biostatistician
• BICR radiologists remain blinded throughout the study
• In case of medical emergency requiring knowledge of treatment assignment, the randomization code may be accessed through IRT system with appropriate justification and documentation"""

doc.add_paragraph(randomization_text)

doc.add_heading('6.4 Study Intervention Compliance', 2)

compliance_text = """Participant compliance with study intervention will be monitored throughout the study to ensure adherence to the protocol and maximize data quality.

Assessment of Compliance:

For KIT-188:
• Compliance is assessed through IV administration records
• All infusions must be documented in the medical record and eCRF, including:
  - Date and time of infusion
  - Actual dose administered (mg/kg)
  - Total volume infused
  - Infusion duration
  - Any dose delays, interruptions, or premature discontinuations
  - Reason for any deviation from planned dose/schedule

For Standard-of-Care Chemotherapy:
• Compliance is assessed through pharmacy dispensing records and IV administration records
• Document in eCRF:
  - Date and time of administration
  - Specific regimen and doses administered
  - Route of administration
  - Any dose modifications and rationale
  - Any missed or delayed doses and reason

Compliance Expectations:
• Participants should receive ≥80% of planned doses to be considered compliant
• Acceptable reasons for dose delays or modifications include:
  - Treatment-related toxicity (see Section 6.5 for dose modification guidelines)
  - Intercurrent illness
  - Scheduling conflicts for medical reasons
  - Laboratory abnormalities requiring dose hold

• Unacceptable reasons for non-compliance include:
  - Participant preference without medical reason
  - Site scheduling convenience
  - Administrative errors

Management of Non-Compliance:
• Site staff should make every effort to ensure participants receive study treatment as scheduled
• For planned absences, attempt to reschedule within protocol-allowed windows
• Document all instances of non-compliance in source documents and eCRF with explanation
• Discuss patterns of non-compliance with medical monitor
• Participants with persistent non-compliance may be discontinued from study treatment
• All participants will be followed for efficacy and safety regardless of compliance (intent-to-treat principle)

Monitoring:
• Study monitors will review compliance during site visits
• Sites with compliance rates <80% will receive additional oversight and training
• Compliance data will be reviewed regularly by sponsor and Data Safety Monitoring Board
• Protocol deviations related to dosing will be tracked and reported

Concomitant Medication Compliance:
• Participants must adhere to protocol restrictions on concomitant medications (see Section 6.6)
• Prohibited medications include:
  - Concurrent immunotherapy
  - Other investigational agents
  - Systemic immunosuppressive doses of corticosteroids (>10 mg/day prednisone equivalent) except for management of study treatment toxicity
• Document all concomitant medications in eCRF
• Site staff should review medication lists at each visit and counsel participants on prohibited medications"""

doc.add_paragraph(compliance_text)

doc.add_heading('6.5 Concomitant Therapy', 2)

doc.add_heading('6.5.1 Permitted Concomitant Therapy', 3)

permitted_meds = """The following concomitant therapies are permitted during the study:

Supportive Care Medications:
• Antiemetics (e.g., 5-HT3 antagonists, NK-1 antagonists, metoclopramide, prochlorperazine)
• Antidiarrheals (e.g., loperamide, diphenoxylate-atropine)
• Anti-constipation medications (e.g., docusate, senna, polyethylene glycol)
• Analgesics (opioid and non-opioid)
• Antipyretics (acetaminophen, NSAIDs)
• Appetite stimulants (e.g., megestrol acetate, dronabinol)

Hematopoietic Growth Factors:
• Erythropoiesis-stimulating agents (e.g., epoetin alfa, darbepoetin)
• Granulocyte colony-stimulating factors (G-CSF: filgrastim, pegfilgrastim)
• Granulocyte-macrophage colony-stimulating factors (GM-CSF: sargramostim)
• Use should follow ASCO/NCCN guidelines
• Prophylactic use of G-CSF is permitted per institutional practice

Corticosteroids:
• Physiologic replacement doses (≤10 mg/day prednisone or equivalent)
• Topical, inhaled, intra-articular, or intranasal corticosteroids
• Systemic corticosteroids for management of study treatment-related toxicity (see Section 7.3)
• Short courses (<7 days) for non-immunosuppressive indications (e.g., COPD exacerbation, asthma)
• Premedication for chemotherapy per standard practice

Cardiovascular Medications:
• Antihypertensives
• Antianginal medications
• Diuretics
• Rate/rhythm control medications
• Anticoagulants and antiplatelet agents (at stable doses)

Endocrine Medications:
• Thyroid hormone replacement
• Insulin and oral hypoglycemic agents
• Other hormone replacement therapy

Gastrointestinal Medications:
• Proton pump inhibitors
• H2-receptor antagonists
• Antacids

Antimicrobial Agents:
• Antibacterials, antifungals, antivirals for treatment of active infections
• Antimicrobial prophylaxis per institutional guidelines (e.g., PCP prophylaxis, antifungal prophylaxis)
• Prophylactic antiviral therapy (e.g., acyclovir, valacyclovir)

Bisphosphonates and Denosumab:
• For treatment of bone metastases or skeletal-related events
• Must be on stable dose ≥4 weeks prior to randomization if used

Palliative Radiotherapy:
• Palliative radiation to non-target lesions is permitted for:
  - Bone pain
  - CNS metastases (after discussion with medical monitor)
  - Bronchial obstruction
  - Other urgent palliative indications
• Must not involve target lesions used for RECIST assessment
• Document all radiotherapy in eCRF

Inactivated Vaccines:
• Influenza vaccine (inactivated)
• Pneumococcal vaccine
• COVID-19 vaccines
• Preferably administered >2 weeks before or after study drug administration when feasible

Other Medications:
• Chronic medications for comorbid conditions may be continued
• Over-the-counter medications and supplements for non-immunologic purposes
• Anxiolytics and antidepressants
• Sleep aids

Documentation:
All concomitant medications must be documented in the eCRF, including:
• Medication name (generic preferred)
• Indication
• Dose, route, frequency
• Start and stop dates (or ongoing)
• Whether medication was started before or during study"""

doc.add_paragraph(permitted_meds)

doc.add_heading('6.5.2 Prohibited Concomitant Therapy', 3)

prohibited_meds = """The following therapies are prohibited during study treatment and must be discontinued prior to randomization:

Immunotherapy:
• Anti-PD-1 antibodies (e.g., pembrolizumab, nivolumab, cemiplimab)
• Anti-PD-L1 antibodies (e.g., atezolizumab, durvalumab, avelumab)
• Anti-CTLA-4 antibodies (ipilimumab, tremelimumab)
• Other immune checkpoint inhibitors
• Cancer vaccines
• Adoptive cell therapy (e.g., CAR-T, TIL therapy)
• Other immunomodulatory agents (e.g., interferons, interleukins)
• Prohibited from ≥3 weeks (or 5 half-lives, whichever is shorter) prior to randomization throughout study treatment

Systemic Anticancer Therapy:
• Other chemotherapy regimens beyond assigned study treatment
• Targeted therapy (e.g., EGFR inhibitors, ALK inhibitors, HER2-targeted agents)
• Hormonal therapy for cancer treatment
• Prohibited from ≥3 weeks (or 5 half-lives, whichever is shorter) prior to randomization throughout study treatment

Investigational Agents:
• Any investigational drug or device
• Prohibited from ≥4 weeks (or 5 half-lives, whichever is shorter) prior to randomization throughout study treatment

Immunosuppressive Medications:
• Systemic corticosteroids at doses >10 mg/day prednisone or equivalent (except for management of study treatment-related toxicity)
• Methotrexate (except low-dose for rheumatologic conditions with medical monitor approval)
• Azathioprine
• Cyclophosphamide
• Mycophenolate
• Tacrolimus, cyclosporine, sirolimus
• Anti-TNF agents (etanercept, infliximab, adalimumab, golimumab, certolizumab)
• Other biologics for autoimmune disease (rituximab, abatacept, tocilizumab, ustekinumab, vedolizumab)
• Prohibited from ≥2 weeks prior to randomization throughout study treatment

Live Vaccines:
• Live attenuated influenza vaccine (LAIV)
• MMR (measles, mumps, rubella)
• Varicella/zoster vaccine (live)
• Yellow fever vaccine
• Rotavirus vaccine
• Typhoid oral vaccine
• BCG vaccine
• Prohibited from ≥4 weeks prior to randomization through 6 months after last dose

Herbal Supplements with Immunomodulatory Properties:
• Echinacea
• Astragalus
• Cat's claw
• Mistletoe
• Other herbal immune stimulants
• Prohibited from ≥2 weeks prior to randomization throughout study treatment

Other Prohibited Therapies:
• Concurrent enrollment in another interventional clinical trial
• Systemic radiotherapy (e.g., Strontium-89, Samarium-153)
• Major surgery during study treatment (except for emergency indications)

Washout Periods:
Prior therapies must be discontinued with appropriate washout periods before randomization:
• Systemic anticancer therapy: ≥3 weeks or 5 half-lives (whichever is shorter)
• Radiotherapy: ≥2 weeks (≥1 week for palliative radiotherapy to bone lesions)
• Investigational agents: ≥4 weeks or 5 half-lives (whichever is shorter)
• Immunosuppressive medications: ≥2 weeks
• Live vaccines: ≥4 weeks

Toxicities from prior therapy must have recovered to Grade ≤1 or baseline (except for alopecia, neuropathy, and other specified exceptions in inclusion criteria).

Use of Prohibited Medications:
• Use of prohibited medications must be reported as a protocol deviation
• Depending on timing and duration, may result in:
  - Study treatment discontinuation
  - Exclusion from per-protocol population
  - Required safety follow-up
• Discuss with medical monitor immediately if participant requires prohibited medication for medical necessity"""

doc.add_paragraph(prohibited_meds)

doc.add_heading('6.6 Dose Modification', 2)

doc.add_heading('6.6.1 KIT-188 Dose Modifications', 3)

kit188_dose_mod = """General Principles:
• No dose reductions of KIT-188 are permitted
• Dose delays up to 2 weeks are allowed for toxicity management
• If toxicity persists beyond 2-week dose delay, participant should be discontinued from study treatment
• Participants who discontinue study treatment should continue protocol-specified assessments

Dose Delay Criteria:

Hematologic Toxicity:
Delay dose if any of the following on planned day of dosing:
• ANC <1,000/μL
• Platelet count <75,000/μL
• Hemoglobin <8.0 g/dL

Management:
- Delay dose until recovery to ANC ≥1,000/μL, platelets ≥75,000/μL, hemoglobin ≥8.0 g/dL
- Consider G-CSF support per ASCO guidelines
- Consider transfusion support (RBC, platelets) as clinically indicated
- If recovery within 2 weeks, resume at full dose
- If no recovery within 2 weeks, discontinue study treatment

Non-Hematologic Toxicity:
Delay dose if any of the following on planned day of dosing:
• Grade ≥2 diarrhea, nausea, vomiting despite optimal medical management
• Grade ≥2 fatigue interfering with activities of daily living
• Grade ≥2 infusion-related reaction on prior infusion (see Section 7.3.3)
• ALT or AST >3 × ULN (>5 × ULN if liver metastases present)
• Total bilirubin >1.5 × ULN
• Creatinine clearance <40 mL/min
• Any other Grade ≥3 non-hematologic toxicity considered related to study drug

Management:
- Delay dose until resolution to Grade ≤1 or baseline
- Implement supportive care measures
- If recovery within 2 weeks, resume at full dose
- If no recovery within 2 weeks, discuss with medical monitor regarding study treatment continuation

Permanent Discontinuation Criteria:

Participants must permanently discontinue KIT-188 for:

Hematologic:
• Grade 4 neutropenia lasting >7 days
• Febrile neutropenia (ANC <1,000/μL with fever ≥38.3°C)
• Grade 4 thrombocytopenia
• Grade 3 thrombocytopenia with clinically significant bleeding

Non-Hematologic:
• Any Grade 4 non-hematologic toxicity related to study drug
• Grade 3 non-hematologic toxicity that does not resolve to Grade ≤1 within 2 weeks of dose hold
• Grade ≥3 infusion-related reaction
• Grade ≥2 pneumonitis
• Any Grade immune-related adverse event requiring systemic immunosuppression >10 mg/day prednisone (or equivalent) for >2 weeks
• ALT or AST >8 × ULN
• ALT or AST >3 × ULN with concurrent total bilirubin >2 × ULN (drug-induced liver injury)
• Any toxicity that, in the opinion of the investigator, poses unacceptable risk to participant

Re-challenge:
• After recovery from certain toxicities, re-challenge may be considered with medical monitor approval
• Re-challenge not permitted for:
  - Grade ≥3 infusion-related reaction
  - Grade ≥2 pneumonitis
  - Drug-induced liver injury (Hy's Law)
  - Grade 4 hematologic toxicity

Dose Adjustments for Body Weight Changes:
• If participant's body weight changes by ≥10% from baseline, adjust dose accordingly
• Recalculate dose based on current body weight at each cycle

Missed Doses:
• If a scheduled dose is missed:
  - Administer if within 3 days of scheduled date
  - Skip dose if >3 days past scheduled date
• Resume with next scheduled dose
• Do not administer two doses within 7 days to make up for missed dose

Inter-Dose Interval:
• Maintain minimum 6-day interval between doses
• Maximum 8-day interval between doses within a cycle is acceptable
• If >8 days between doses, consider a missed dose and proceed to next scheduled dose"""

doc.add_paragraph(kit188_dose_mod)

doc.add_heading('6.6.2 Standard-of-Care Chemotherapy Dose Modifications', 3)

chemo_dose_mod = """For participants receiving standard-of-care chemotherapy in the control arm, dose modifications should follow:
1. FDA-approved prescribing information
2. Institutional standard practice
3. Published guidelines (NCCN, ASCO, ESMO)

General Principles:
• Dose reductions and dose delays are permitted per standard practice
• Typical dose reduction is 20-25% for most agents
• Maximum of 2 dose reductions generally recommended
• Growth factor support should be used per ASCO/NCCN guidelines

Common Dose Modification Scenarios:

Hematologic Toxicity:
• Hold dose for ANC <1,500/μL or platelets <100,000/μL (specific thresholds may vary by agent)
• Reduce dose by 20-25% for recurrent Grade 3-4 neutropenia or thrombocytopenia
• Consider G-CSF support before dose reduction
• Discontinue if Grade 3-4 hematologic toxicity persists despite 2 dose reductions

Gastrointestinal Toxicity:
• Hold dose for Grade ≥2 diarrhea, nausea, vomiting despite optimal management
• Reduce dose by 20-25% for recurrent Grade 3 GI toxicity
• Ensure maximal supportive care (aggressive antiemetics, antidiarrheals, hydration)

Neurotoxicity:
• Hold dose for Grade ≥2 peripheral neuropathy
• Reduce dose by 25-50% for Grade 2 neurotoxicity that interferes with function
• Discontinue for Grade 3-4 neurotoxicity (taxanes, platinum agents)

Hepatotoxicity:
• Hold dose for ALT/AST >3 × ULN (>5 × ULN if liver metastases)
• Reduce dose by 20-25% if hepatotoxicity recurs
• Discontinue if ALT/AST >20 × ULN or if drug-induced liver injury criteria met

Nephrotoxicity:
• Adjust or hold dose based on creatinine clearance per agent-specific guidelines
• Ensure adequate hydration for nephrotoxic agents (cisplatin, methotrexate)

Infusion Reactions:
• Manage per institutional protocols
• Generally, premedicate and slow infusion rate for Grade 1-2 reactions
• Discontinue for Grade ≥3 hypersensitivity reactions

Agent-Specific Modifications:

Docetaxel/Paclitaxel:
• Reduce dose by 25% for Grade 3-4 neutropenia or thrombocytopenia
• Discontinue for Grade 3-4 neurotoxicity
• Manage hypersensitivity reactions with premedication

Gemcitabine:
• Hold dose for ANC <1,000/μL or platelets <75,000/μL
• Reduce dose by 25% for Grade 3-4 hematologic toxicity
• Hold for Grade ≥2 non-hematologic toxicity

Pemetrexed:
• Require folic acid and vitamin B12 supplementation
• Hold dose for ANC <1,500/μL, platelets <100,000/μL, or CrCl <45 mL/min
• Reduce dose by 25% for Grade 3-4 hematologic toxicity

Platinum Agents (Cisplatin/Carboplatin):
• Adjust dose based on renal function
• Reduce dose by 25% for Grade 3-4 hematologic toxicity or nephrotoxicity
• Discontinue for Grade 3-4 neurotoxicity or ototoxicity

Irinotecan/FOLFIRI:
• Reduce irinotecan dose by 20-25% for Grade 3-4 diarrhea or neutropenia
• Hold dose for Grade ≥2 diarrhea despite loperamide
• Consider UGT1A1 genotype for severe toxicity

Cetuximab:
• Reduce infusion rate by 50% for Grade 1-2 infusion reactions
• Discontinue for Grade 3-4 infusion reactions
• Dose modifications for acneiform rash not typically required

Documentation:
All dose modifications must be documented in the eCRF including:
• Reason for modification
• New dose
• Duration of dose hold (if applicable)
• Whether modification was per protocol guidance or clinical judgment

Consult specific agent prescribing information and institutional policies for complete dose modification guidelines."""

doc.add_paragraph(chemo_dose_mod)

doc.add_page_break()

#############################################################################
# SECTION 7: STUDY ASSESSMENTS AND PROCEDURES
#############################################################################

doc.add_heading('7. STUDY ASSESSMENTS AND PROCEDURES', 1)

doc.add_heading('7.1 Schedule of Activities', 2)

soa_intro = """The Schedule of Activities (Tables 2-4) provides an overview of all study procedures and assessments. The schedule is divided into:
• Table 2: Screening and Baseline Assessments
• Table 3: Treatment Period Assessments
• Table 4: Safety Follow-Up and Survival Follow-Up Assessments

General Instructions:
• All assessments should be performed according to the protocol-specified schedule
• Visit windows are provided for flexibility in scheduling (noted in table footnotes)
• If a visit falls outside the protocol window, document as a protocol deviation
• Assessments may be performed more frequently if clinically indicated
• For participants who discontinue study treatment early, perform End of Treatment assessments
• All participants should be followed for survival regardless of treatment discontinuation

Missed Visits:
• Make every effort to complete missed visits
• If a visit cannot be completed, document reason in eCRF
• Critical assessments (e.g., tumor assessments) should be rescheduled as soon as possible
• Participants who miss multiple consecutive visits should be contacted to assess willingness to continue"""

doc.add_paragraph(soa_intro)

# Create Schedule of Activities tables
doc.add_heading('Table 2: Screening and Baseline Assessments', 3)

table2 = doc.add_table(rows=21, cols=3)
table2.style = 'Light Grid Accent 1'

# Header row
header_cells = table2.rows[0].cells
header_cells[0].text = 'Assessment'
header_cells[1].text = 'Screening\n(Days -28 to -1)'
header_cells[2].text = 'Baseline\n(Day 1, pre-infusion)'

# Make header bold
for cell in header_cells:
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run.font.bold = True

# Fill in table rows
assessments = [
    ('Informed consent', 'X', ''),
    ('Inclusion/exclusion criteria', 'X', 'X'),
    ('Demographics', 'X', ''),
    ('Medical history', 'X', ''),
    ('Prior/concomitant medications', 'X', 'X'),
    ('Physical examination', 'X', 'X'),
    ('Vital signs', 'X', 'X'),
    ('Height/Weight', 'X', 'X'),
    ('ECOG performance status', 'X', 'X'),
    ('12-lead ECG', 'X', ''),
    ('Hematology', 'X¹', 'X²'),
    ('Clinical chemistry', 'X¹', 'X²'),
    ('Coagulation (PT/INR, aPTT)', 'X¹', ''),
    ('Urinalysis', 'X', ''),
    ('Pregnancy test (serum, WOCBP)', 'X', ''),
    ('Hepatitis B/C, HIV serology', 'X', ''),
    ('Tumor assessment (CT/MRI)', 'X³', ''),
    ('Tumor tissue (archival or fresh)', 'X⁴', ''),
    ('PK sample', '', 'X⁵'),
    ('Biomarker samples', '', 'X⁶')
]

for idx, (assessment, screening, baseline) in enumerate(assessments, start=1):
    row = table2.rows[idx].cells
    row[0].text = assessment
    row[1].text = screening
    row[2].text = baseline

doc.add_paragraph()
footnotes2 = """Footnotes for Table 2:
¹ Must be performed ≤14 days prior to randomization
² Must be performed on Day 1 prior to first dose; may use screening values if obtained ≤72 hours prior to first dose
³ Must be performed ≤28 days prior to randomization; baseline imaging will be used as reference for response assessment
⁴ Archival tissue preferred (from metastatic site if available); fresh biopsy required if archival tissue unavailable or inadequate
⁵ Pre-dose PK sample for KIT-188 arm only
⁶ Optional: For participants consenting to biomarker substudy"""

doc.add_paragraph(footnotes2)

doc.add_heading('Table 3: Treatment Period Assessments', 3)

table3 = doc.add_table(rows=24, cols=7)
table3.style = 'Light Grid Accent 1'

# Header row
header_cells3 = table3.rows[0].cells
header_cells3[0].text = 'Assessment'
header_cells3[1].text = 'Cycle 1\nDays 1, 8, 15'
header_cells3[2].text = 'Cycles 2-4\nDays 1, 8, 15'
header_cells3[3].text = 'Cycles 5+\nDays 1, 8, 15'
header_cells3[4].text = 'Tumor\nAssessments'
header_cells3[5].text = 'Biopsy\n(Optional)'
header_cells3[6].text = 'End of\nTreatment'

for cell in header_cells3:
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run.font.bold = True

assessments3 = [
    ('Physical examination', 'Day 1', 'Day 1', 'Day 1', '', '', 'X'),
    ('Vital signs', 'X', 'X', 'X', '', '', 'X'),
    ('Weight', 'Day 1', 'Day 1', 'Day 1', '', '', 'X'),
    ('ECOG performance status', 'Day 1', 'Day 1', 'Day 1', '', '', 'X'),
    ('Adverse event assessment', 'X', 'X', 'X', '', '', 'X'),
    ('Concomitant medications', 'X', 'X', 'X', '', '', 'X'),
    ('Hematology', 'Day 1¹', 'Day 1¹', 'Day 1¹', '', '', 'X'),
    ('Clinical chemistry', 'Day 1¹', 'Day 1¹', 'Day 1¹', '', '', 'X'),
    ('Pregnancy test (urine, WOCBP)', 'Day 1', 'Day 1', 'Day 1', '', '', 'X'),
    ('12-lead ECG', 'Day 1²', '', '', '', '', 'X'),
    ('Tumor assessment (CT/MRI)', '', '', '', 'X³', '', 'X'),
    ('PK samples', 'X⁴', 'X⁴', 'X⁵', '', '', ''),
    ('ADA samples', 'Day 1⁶', 'Day 1⁶', 'Day 1⁷', '', '', 'X'),
    ('Biomarker samples (blood)', 'Day 1⁸', 'Day 1⁸', '', '', '', ''),
    ('Tumor biopsy', '', '', '', '', 'X⁹', ''),
    ('Study drug administration', 'X', 'X', 'X', '', '', ''),
    ('Infusion monitoring', 'X¹⁰', 'X¹⁰', 'X¹⁰', '', '', ''),
    ('Disease progression assessment', '', '', '', 'X', '', ''),
    ('Subsequent therapy', '', '', '', '', '', 'X'),
    ('Survival status', '', '', '', '', '', 'X'),
    ('Quality of life (EQ-5D-5L)', 'Day 1', 'Day 1', 'Day 1¹¹', 'X¹²', '', 'X'),
    ('Tissue collection for banking', '', '', '', '', 'X¹³', '')
]

for idx, row_data in enumerate(assessments3, start=1):
    row = table3.rows[idx].cells
    for col_idx, value in enumerate(row_data):
        row[col_idx].text = value

doc.add_paragraph()
footnotes3 = """Footnotes for Table 3:
¹ Pre-dose on Day 1; may also be obtained on Days 8, 15 at investigator discretion
² Cycle 1 Day 1 only; repeat at EOT or if clinically indicated
³ Every 6 weeks (±7 days) for first 48 weeks; every 9 weeks (±7 days) thereafter; at EOT if not performed within prior 6 weeks
⁴ Cycles 1-4: Pre-dose and end of infusion (EOI) on Days 1, 8, 15 (KIT-188 arm only)
⁵ Cycles 5, 7, 9: Pre-dose on Day 1 only (KIT-188 arm only)
⁶ Pre-dose on Day 1 of Cycles 1, 2, 3, 4 (KIT-188 arm only)
⁷ Pre-dose on Day 1 of Cycles 5, 7, 9 (KIT-188 arm only)
⁸ Cycles 1, 2, 3 Day 1 only (optional biomarker substudy)
⁹ Baseline biopsy (pre-dose) and Cycle 2 Day 10 (±2 days) for participants in optional biopsy substudy
¹⁰ Monitor during infusion and for 1 hour post-infusion (Cycle 1 Day 1); 30 minutes post-infusion (subsequent doses) for KIT-188
¹¹ Cycles 5, 7, 9, 11, 13, 15, 17
¹² At time of disease progression
¹³ Optional tissue banking for future research (requires separate consent)

Cycle length: 21 days
EOT = End of Treatment
WOCBP = Women of childbearing potential"""

doc.add_paragraph(footnotes3)

doc.add_heading('Table 4: Safety Follow-Up and Survival Follow-Up', 3)

table4 = doc.add_table(rows=10, cols=3)
table4.style = 'Light Grid Accent 1'

header_cells4 = table4.rows[0].cells
header_cells4[0].text = 'Assessment'
header_cells4[1].text = 'Safety Follow-Up¹'
header_cells4[2].text = 'Survival Follow-Up²'

for cell in header_cells4:
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run.font.bold = True

assessments4 = [
    ('Physical examination', 'X', ''),
    ('Vital signs', 'X', ''),
    ('ECOG performance status', 'X', ''),
    ('Adverse event assessment', 'X³', ''),
    ('Concomitant medications', 'X', ''),
    ('Hematology', 'X', ''),
    ('Clinical chemistry', 'X', ''),
    ('Survival status', '', 'X'),
    ('Subsequent anticancer therapy', 'X', 'X')
]

for idx, (assessment, safety, survival) in enumerate(assessments4, start=1):
    row = table4.rows[idx].cells
    row[0].text = assessment
    row[1].text = safety
    row[2].text = survival

doc.add_paragraph()
footnotes4 = """Footnotes for Table 4:
¹ Safety Follow-Up: 30 days (±7 days) and 90 days (±14 days) after last dose of study treatment
² Survival Follow-Up: Every 12 weeks (±14 days) after Safety Follow-Up until death, withdrawal of consent, loss to follow-up, or study closure
³ AEs will be collected for 90 days after last dose; SAEs related to study treatment will be collected indefinitely

Assessments in Survival Follow-Up may be performed via telephone contact or medical record review."""

doc.add_paragraph(footnotes4)

doc.add_page_break()

doc.add_heading('7.2 Screening and Baseline Assessments', 2)

doc.add_heading('7.2.1 Informed Consent', 3)

informed_consent_text = """Informed consent must be obtained before any study-specific procedures are performed. The informed consent process must comply with:
• FDA regulations (21 CFR Part 50)
• ICH GCP guidelines (E6[R2])
• Local regulatory requirements
• Institutional IRB/IEC requirements

The investigator or qualified designee will:
1. Provide the participant with adequate time to review the informed consent form (ICF)
2. Explain the study purpose, procedures, risks, and benefits
3. Answer all participant questions
4. Ensure the participant understands:
   - Study participation is voluntary
   - Participant may withdraw at any time without penalty
   - Study treatment is investigational
   - Alternative treatments are available
   - Confidentiality will be maintained per applicable laws
   - Study results may be published without identifying participants

5. Obtain voluntary, written informed consent before any study procedures
6. Provide a copy of the signed ICF to the participant
7. Document consent in source records and eCRF

Special Consent Considerations:
• Optional biopsy substudy requires separate informed consent
• Optional tissue banking requires separate informed consent
• Consent for use of archival tissue
• Consent for genetic testing (if applicable)

Re-consent:
• Participants must be re-consented for any protocol amendments affecting:
  - Study procedures
  - Risks or benefits
  - Participant rights
• Document re-consent in source records and eCRF"""

doc.add_paragraph(informed_consent_text)

doc.add_heading('7.2.2 Inclusion/Exclusion Criteria', 3)

criteria_text = """At screening and prior to randomization, the investigator must verify that the participant meets all inclusion criteria and none of the exclusion criteria (see Section 5).

A checklist of inclusion/exclusion criteria should be completed and signed by the investigator or qualified designee. The checklist must be filed in the source documents and eligibility documented in the eCRF.

Any uncertainties regarding eligibility should be discussed with the medical monitor before randomization."""

doc.add_paragraph(criteria_text)

doc.add_heading('7.2.3 Demographics and Medical History', 3)

demographics_text = """Demographics:
Record the following demographic information at screening:
• Date of birth (or age if DOB not available per local regulations)
• Sex assigned at birth
• Race (per NIH categories)
• Ethnicity (Hispanic/Latino or Not Hispanic/Latino)
• Geographic region/country

Medical History:
Record comprehensive medical history including:
• Cancer diagnosis details:
  - Tumor type and subtype
  - Stage at initial diagnosis
  - Date of initial diagnosis
  - Date of advanced/metastatic disease diagnosis
  - Sites of metastatic disease
  - Histology/cytology report
  - Molecular/genomic testing results (NSCLC: EGFR, ALK, ROS1, BRAF, etc.)
  - PD-L1 expression status (if available)

• Prior cancer treatments:
  - Surgery (dates, procedures)
  - Radiotherapy (dates, sites, total dose)
  - Systemic therapy (agents, regimens, dates, best response, reason for discontinuation)
  - Document all prior anti-PD-(L)1 therapy (agent, dates, number of cycles, best response, reason for discontinuation, progression date)

• Significant medical history:
  - Cardiovascular disease
  - Pulmonary disease
  - Hepatic disease
  - Renal disease
  - Neurological disorders
  - Autoimmune disease
  - Psychiatric disorders
  - Infectious diseases (HIV, HBV, HCV, TB)
  - Other malignancies

• Surgical history (other than cancer-related)
• Allergies and hypersensitivity reactions
• Tobacco use history (current, former, never; pack-years)
• Alcohol use history"""

doc.add_paragraph(demographics_text)

doc.add_heading('7.2.4 Physical Examination', 3)

physical_exam_text = """A complete physical examination must be performed at screening and baseline. Abbreviated physical examinations (focused on systems relevant to study treatment and AEs) will be performed at subsequent visits.

Complete Physical Examination includes assessment of:
• General appearance
• Skin
• Head, eyes, ears, nose, throat (HEENT)
• Neck (including lymph nodes, thyroid)
• Cardiovascular system
• Respiratory system
• Abdomen
• Musculoskeletal system
• Neurological system
• Lymph nodes (cervical, axillary, inguinal)

Document any clinically significant findings in source records and eCRF. New or worsening findings should be assessed as potential adverse events."""

doc.add_paragraph(physical_exam_text)

doc.add_heading('7.2.5 Vital Signs', 3)

vital_signs_text = """Vital signs must be measured at screening, baseline, prior to each study drug administration, and at protocol-specified visits.

Vital signs include:
• Blood pressure (systolic and diastolic, mmHg)
• Heart rate (beats per minute)
• Respiratory rate (breaths per minute)
• Temperature (°C or °F)
• Oxygen saturation (pulse oximetry, %)

Procedure:
• Participant should be seated and rested for ≥5 minutes before measurement
• Use appropriately sized blood pressure cuff
• Measure blood pressure in same arm at each visit when possible
• Record measurements in source records and eCRF
• Repeat measurement if values are outside normal range or significantly changed from baseline
• Clinically significant abnormalities should be assessed as potential AEs"""

doc.add_paragraph(vital_signs_text)

doc.add_heading('7.2.6 Height and Weight', 3)

height_weight_text = """Height:
• Measured at screening only
• Record in centimeters or inches
• Used to calculate body surface area for chemotherapy dosing

Weight:
• Measured at screening, baseline (Day 1 of each cycle), and protocol-specified visits
• Record in kilograms or pounds
• Used to calculate KIT-188 dose (μg/kg)
• If weight changes ≥10% from baseline, adjust KIT-188 dose accordingly
• Measured using calibrated scale in light clothing without shoes
• Use same scale throughout study when possible"""

doc.add_paragraph(height_weight_text)

doc.add_heading('7.2.7 ECOG Performance Status', 3)

ecog_text = """ECOG Performance Status must be assessed at screening, baseline, Day 1 of each cycle, and protocol-specified visits.

ECOG Performance Status Scale:
0 = Fully active, able to carry on all pre-disease performance without restriction
1 = Restricted in physically strenuous activity but ambulatory and able to carry out work of a light or sedentary nature
2 = Ambulatory and capable of all selfcare but unable to carry out any work activities; up and about >50% of waking hours
3 = Capable of only limited selfcare; confined to bed or chair >50% of waking hours
4 = Completely disabled; cannot carry on any selfcare; totally confined to bed or chair
5 = Dead

Document ECOG PS in source records and eCRF. Worsening of ECOG PS by ≥2 grades should be investigated for potential disease progression or adverse events."""

doc.add_paragraph(ecog_text)

doc.add_heading('7.2.8 Electrocardiogram (ECG)', 3)

ecg_text = """A 12-lead ECG must be obtained at screening and at Cycle 1 Day 1. Additional ECGs should be performed at End of Treatment or if clinically indicated.

Procedure:
• Participant should be supine and rested for ≥5 minutes before ECG
• Record standard 12-lead ECG at paper speed of 25 mm/sec
• Obtain in triplicate if QTc interval will be assessed
• Record date and time on ECG
• ECG interpretation should include:
  - Heart rate
  - Rhythm
  - PR interval
  - QRS duration
  - QT interval
  - QTc interval (Fridericia or Bazett correction)
  - Overall interpretation (normal, abnormal not clinically significant, abnormal clinically significant)

Clinically significant abnormalities must be documented as medical history (if pre-existing) or adverse events (if new or worsening).

ECG tracings should be filed in source documents or transmitted to central ECG core laboratory if specified in protocol."""

doc.add_paragraph(ecg_text)

doc.add_heading('7.3 Safety Assessments', 2)

doc.add_heading('7.3.1 Laboratory Assessments', 3)

lab_assessments = """Laboratory assessments will be performed at local or central laboratories as specified in the Laboratory Manual.

Hematology Panel:
• Complete blood count (CBC) with differential:
  - White blood cell (WBC) count
  - Absolute neutrophil count (ANC)
  - Lymphocyte count
  - Monocyte count
  - Eosinophil count
  - Basophil count
  - Red blood cell (RBC) count
  - Hemoglobin
  - Hematocrit
  - Platelet count
• Reticulocyte count (if clinically indicated)

Clinical Chemistry Panel:
• Electrolytes:
  - Sodium
  - Potassium
  - Chloride
  - Bicarbonate/CO₂
  - Calcium
  - Magnesium
  - Phosphate
• Renal function:
  - Blood urea nitrogen (BUN)
  - Creatinine
  - Creatinine clearance (calculated using Cockcroft-Gault formula)
• Hepatic function:
  - Aspartate aminotransferase (AST/SGOT)
  - Alanine aminotransferase (ALT/SGPT)
  - Alkaline phosphatase
  - Total bilirubin
  - Direct bilirubin
  - Albumin
  - Total protein
• Metabolic:
  - Glucose (fasting preferred but not required)
  - Lactate dehydrogenase (LDH)

Coagulation Panel (Screening only):
• Prothrombin time (PT)
• International normalized ratio (INR)
• Activated partial thromboplastin time (aPTT)

Urinalysis (Screening only):
• Specific gravity
• pH
• Protein
• Glucose
• Ketones
• Blood
• Leukocyte esterase
• Microscopic examination if dipstick abnormal

Serology (Screening only):
• Hepatitis B surface antigen (HBsAg)
• Hepatitis B core antibody (anti-HBc) - if HBsAg negative
• HBV DNA - if HBsAg positive or anti-HBc positive
• Hepatitis C antibody (anti-HCV)
• HCV RNA - if anti-HCV positive
• HIV antibody/antigen test
• Tuberculosis testing (QuantiFERON-TB Gold or T-SPOT.TB) - if clinically indicated

Pregnancy Testing:
• Serum β-hCG at screening (for WOCBP)
• Urine pregnancy test on Day 1 of each cycle (for WOCBP)

Sample Collection and Handling:
• Samples should be collected prior to study drug administration
• Fasting not required except where specified
• Follow Laboratory Manual for collection, processing, storage, and shipping procedures
• Label all samples with protocol number, site number, participant ID, visit, and date/time
• Ship samples to central laboratory per specified timelines
• Maintain laboratory normal ranges in study files

Laboratory Abnormalities:
• All Grade ≥3 laboratory abnormalities should be repeated for confirmation
• Clinically significant abnormalities must be reported as adverse events
• Follow Section 6.6 for dose modification based on laboratory values
• Investigator should assess clinical significance and implement appropriate management"""

doc.add_paragraph(lab_assessments)

doc.add_heading('7.3.2 Adverse Events', 3)

ae_section = """Definition of Adverse Event:
An adverse event (AE) is any untoward medical occurrence in a participant administered a study intervention, which does not necessarily have a causal relationship with this treatment. An AE can therefore be any unfavorable and unintended sign (including an abnormal laboratory finding), symptom, or disease temporally associated with the use of a study intervention, whether or not considered related to the study intervention.

This includes:
• Any new illness, symptom, or clinically significant laboratory abnormality
• Worsening of a pre-existing condition or abnormality
• Complications of underlying disease that increase in severity or frequency
• Events related to protocol-mandated procedures
• Lack of efficacy or treatment failure (progression of cancer)

AE Collection Period:
• AEs will be collected from the time of informed consent through 90 days after the last dose of study treatment
• Serious adverse events (SAEs) related to study treatment will be collected indefinitely
• After 90 days, only SAEs related to study treatment or protocol-mandated procedures should be reported

AE Assessment and Documentation:
For each AE, record the following in source documents and eCRF:
• Description of event (using medical terminology, not abbreviations)
• Start and stop dates (or ongoing)
• Severity/Grade (see grading scale below)
• Relationship to study drug (see causality assessment below)
• Seriousness criteria (see SAE definition below)
• Action taken with study drug (none, dose reduced, dose delayed, drug discontinued)
• Treatment required for AE (medication, procedure, hospitalization)
• Outcome (recovered/resolved, recovering/resolving, not recovered/not resolved, recovered with sequelae, fatal, unknown)

AE Severity Grading:
AEs will be graded according to the National Cancer Institute Common Terminology Criteria for Adverse Events (NCI CTCAE) Version 5.0:
• Grade 1: Mild; asymptomatic or mild symptoms; clinical or diagnostic observations only; intervention not indicated
• Grade 2: Moderate; minimal, local, or noninvasive intervention indicated; limiting age-appropriate instrumental activities of daily living (ADL)
• Grade 3: Severe or medically significant but not immediately life-threatening; hospitalization or prolongation of hospitalization indicated; disabling; limiting self-care ADL
• Grade 4: Life-threatening consequences; urgent intervention indicated
• Grade 5: Death related to AE

For AEs without specific CTCAE grades, use the following general guideline:
• Grade 1 (Mild): Transient or mild discomfort; no limitation in activity; no medical intervention/therapy required
• Grade 2 (Moderate): Mild to moderate limitation in activity; some assistance may be needed; no or minimal medical intervention/therapy required
• Grade 3 (Severe): Marked limitation in activity; usually requires medical intervention/therapy; hospitalizations possible
• Grade 4 (Life-threatening): Extreme limitation in activity; significant assistance required; significant medical intervention/therapy required; hospitalization or hospice care probable

Causality Assessment:
The investigator must assess the relationship of each AE to study drug using the following definitions:

Related: There is a reasonable possibility that the AE may have been caused by the study drug, considering:
• Temporal relationship between study drug administration and event
• Biological plausibility
• Absence of other more likely causes
• Response to dechallenge (if applicable)
• Response to rechallenge (if applicable)
• Similar events in clinical or nonclinical experience

Not Related: There is no reasonable possibility that the AE was caused by the study drug (e.g., clearly due to underlying disease, concomitant medication, or other factors).

When in doubt, the AE should be assessed as related.

For participants receiving combination therapy (e.g., standard-of-care chemotherapy in control arm), assess relationship to each component separately if possible.

Pre-existing Conditions:
• Document all pre-existing conditions and abnormalities at baseline
• Report as AE only if condition worsens in severity or frequency during study
• Document baseline severity for comparison

Special Situations:
• Disease progression: Report as outcome measure, not as AE unless associated with new symptoms requiring intervention
• Laboratory abnormalities: Report as AE if Grade ≥3, requires intervention, or is clinically significant
• Expected chemotherapy-related AEs in control arm: Still report all AEs regardless of expectedness
• Infusion reactions: Follow specific management algorithm (Section 7.3.3)

AE Follow-up:
• All AEs should be followed until:
  - Resolution
  - Stabilization
  - Return to baseline
  - Event is clearly due to disease progression or intercurrent illness
  - Participant withdraws consent
  - Participant is lost to follow-up
  - Participant death

• Grade ≥3 AEs and all SAEs should be followed to resolution or for 90 days after last dose, whichever is longer
• SAEs assessed as related to study drug should be followed indefinitely"""

doc.add_paragraph(ae_section)

doc.add_heading('7.3.3 Serious Adverse Events', 3)

sae_section = """Definition of Serious Adverse Event (SAE):
A serious adverse event (SAE) is any untoward medical occurrence that:
• Results in death
• Is life-threatening (places the participant at immediate risk of death at the time of the event)
• Requires inpatient hospitalization or prolongation of existing hospitalization
• Results in persistent or significant disability/incapacity
• Is a congenital anomaly/birth defect
• Is an important medical event that may jeopardize the participant or may require medical or surgical intervention to prevent one of the outcomes listed above

The following do not typically qualify as SAEs unless they meet one of the above criteria:
• Hospitalizations for:
  - Pre-planned elective procedures unrelated to study drug
  - Social reasons (e.g., lack of transportation, homelessness)
  - Protocol-specified procedures (e.g., biopsy, tumor assessment)
• Emergency room or observation unit visits <24 hours not leading to admission
• Disease progression (unless associated with new symptoms requiring hospitalization)

SAE Reporting Requirements:

Reporting Timeline:
• All SAEs must be reported to the sponsor within 24 hours of the investigator becoming aware of the event
• Initial notification may be by telephone, fax, or email, followed by complete SAE report form
• SAE report form must be submitted within 5 calendar days of initial notification
• Follow-up information must be submitted within 5 calendar days of receipt of new information
• Final SAE report required when event resolves or outcome is determined

Regulatory Reporting:
The sponsor will report SAEs to regulatory authorities and IRBs/IECs per applicable regulations:
• FDA: IND safety reports per 21 CFR 312.32
• IRBs/IECs: Per local requirements and FDA regulations (21 CFR 56.108(b))
• Investigators: Forward regulatory safety reports to IRB/IEC per local requirements

Information to Collect for SAEs:
• Participant identification (ID number, initials, date of birth)
• Description of event (diagnosis preferred over signs/symptoms)
• Start and stop dates/times
• Seriousness criteria (check all that apply)
• Severity grade (CTCAE)
• Outcome
• Causality assessment (related/not related to study drug)
• Action taken with study drug
• Treatment provided
• Relevant medical history and concomitant medications
• Relevant laboratory values and diagnostic test results
• Narrative description of event, including timeline
• Reporter information and contact details

Special Reporting Situations:

Suspected Unexpected Serious Adverse Reactions (SUSARs):
• SAE that is related to study drug AND unexpected (not listed in Investigator's Brochure)
• Will be reported to regulatory authorities on an expedited basis per local requirements

Events of Special Interest:
The following events are of special interest and must be reported as SAEs even if they do not meet SAE criteria:
• Infusion-related reactions Grade ≥3
• Immune-related adverse events requiring systemic immunosuppression
• Pneumonitis (any grade)
• Hepatotoxicity meeting Hy's Law criteria (ALT or AST >3 × ULN with concurrent total bilirubin >2 × ULN)
• Secondary malignancies
• Pregnancy

Pregnancy Reporting:
• Pregnancy in participant or partner of male participant must be reported within 24 hours
• Follow participant/partner to outcome of pregnancy
• Report any pregnancy complications or abnormal outcomes as SAEs
• Pregnancy outcomes will be reported to pregnancy exposure registry

Death Reporting:
• All deaths occurring from informed consent through 90 days after last dose must be reported as SAEs
• Collect information on cause of death, contributory factors, relationship to study drug
• Obtain autopsy results if available
• Deaths occurring >90 days after last dose should be reported if assessed as related to study drug

SAE Follow-up:
• All SAEs should be followed to resolution, stabilization, or determination of outcome
• Provide follow-up reports to sponsor as new information becomes available
• Final report required documenting outcome"""

doc.add_paragraph(sae_section)

doc.add_heading('7.3.4 Management of Specific Adverse Events', 3)

ae_management = """Infusion-Related Reactions:

Infusion-related reactions may occur during or shortly after KIT-188 administration. Reactions typically manifest as:
• Fever, chills, rigors
• Nausea, vomiting
• Headache
• Rash, pruritus
• Dyspnea, bronchospasm
• Hypotension, hypertension
• Chest discomfort
• Flushing

Management by Grade:

Grade 1 (Mild):
• Slow infusion rate by 50%
• Monitor closely
• If symptoms resolve, may resume infusion at slower rate
• Administer symptomatic treatment as needed (acetaminophen, diphenhydramine)
• Complete infusion if tolerated

Grade 2 (Moderate):
• Interrupt infusion immediately
• Administer:
  - Acetaminophen 650-1000 mg PO/IV
  - Diphenhydramine 25-50 mg PO/IV
  - Dexamethasone 10 mg IV (optional)
• Monitor until symptoms resolve
• May resume infusion at 50% of rate if symptoms resolve within 30 minutes
• If symptoms recur, discontinue infusion for that day
• Premedicate subsequent infusions with acetaminophen and diphenhydramine

Grade 3 (Severe):
• Discontinue infusion immediately
• Administer:
  - Diphenhydramine 50 mg IV
  - Dexamethasone 10-20 mg IV
  - Bronchodilators (if bronchospasm)
  - Oxygen (if hypoxemia)
  - Epinephrine (if anaphylaxis)
• Monitor vital signs every 15 minutes until stable
• Consider hospitalization if symptoms do not rapidly resolve
• Permanently discontinue KIT-188
• Report as SAE

Grade 4 (Life-threatening):
• Discontinue infusion immediately
• Initiate emergency resuscitation protocols
• Transfer to intensive care if indicated
• Permanently discontinue KIT-188
• Report as SAE

Immune-Related Adverse Events (irAEs):

KIT-188 may cause immune-related adverse events due to modulation of T cell activity. Monitor for:
• Immune-related colitis/diarrhea
• Immune-related hepatitis
• Immune-related pneumonitis
• Immune-related endocrinopathies (thyroiditis, hypophysitis, adrenal insufficiency)
• Immune-related dermatologic toxicity
• Immune-related nephritis

General Management Principles for irAEs:
• Hold study drug for Grade ≥2 irAEs (except endocrinopathies and dermatologic toxicities)
• Initiate corticosteroids for Grade ≥2 irAEs:
  - Grade 2: Prednisone 0.5-1 mg/kg/day PO or equivalent
  - Grade 3-4: Methylprednisolone 1-2 mg/kg/day IV or equivalent
• Taper corticosteroids slowly over ≥4 weeks after improvement to Grade ≤1
• Add additional immunosuppression if no improvement after 3-5 days of corticosteroids:
  - Infliximab 5 mg/kg IV (for colitis, not for hepatitis)
  - Mycophenolate mofetil 500-1000 mg PO BID
  - Consider other agents per specialist recommendation
• Permanently discontinue for Grade 4 irAEs or Grade 3 irAEs not improving with treatment
• Consult appropriate specialists (gastroenterology, hepatology, pulmonology, endocrinology)

Hematologic Toxicity:

Neutropenia:
• Grade 3-4 neutropenia: Hold dose until recovery to ANC ≥1,000/μL
• Consider G-CSF support per ASCO guidelines
• Febrile neutropenia: Hospitalize, initiate broad-spectrum antibiotics, permanently discontinue study drug

Thrombocytopenia:
• Grade 3-4: Hold dose until recovery to platelets ≥75,000/μL
• Platelet transfusion per institutional guidelines
• Grade 3 with bleeding or Grade 4: Permanently discontinue

Anemia:
• Transfuse for symptomatic anemia or hemoglobin <8 g/dL
• Consider erythropoiesis-stimulating agents per ASCO/NCCN guidelines
• Dose hold for hemoglobin <8 g/dL; resume when ≥8 g/dL

Hepatotoxicity:

• Grade 2 (ALT/AST 3-5 × ULN): Hold dose, monitor LFTs weekly, resume when Grade ≤1
• Grade 3 (ALT/AST 5-20 × ULN): Hold dose, obtain hepatology consult, consider liver biopsy
  - If improves to Grade ≤1 within 2 weeks: May resume treatment with close monitoring
  - If no improvement: Permanently discontinue
• Grade 4 (ALT/AST >20 × ULN): Permanently discontinue
• Drug-Induced Liver Injury (ALT/AST >3 × ULN with concurrent bilirubin >2 × ULN): Permanently discontinue
• For immune-related hepatitis, initiate corticosteroids (methylprednisolone 1-2 mg/kg/day)

Gastrointestinal Toxicity:

Diarrhea:
• Grade 1: Loperamide 4 mg initially, then 2 mg after each loose stool (max 16 mg/day)
• Grade 2: Continue loperamide, hold dose until Grade ≤1, consider evaluation for infectious causes
• Grade 3-4: Hold dose, hospitalize if indicated, IV fluids, rule out C. difficile and other infections
  - If infectious cause: Treat appropriately, may resume study drug when resolved
  - If immune-related: Initiate prednisone 1 mg/kg/day, permanently discontinue if Grade 4

Nausea/Vomiting:
• Prophylaxis: Use NCCN-guideline based antiemetics appropriate for emetogenicity of regimen
• Grade 1-2: Optimize antiemetic regimen
• Grade 3: Hold dose until Grade ≤1, optimize antiemetics, consider IV fluids
• Grade 4: Permanently discontinue if not responsive to treatment

Dermatologic Toxicity:

Rash:
• Grade 1-2: Topical corticosteroids, oral antihistamines, continue study drug
• Grade 3: Hold dose, systemic corticosteroids (prednisone 0.5 mg/kg/day), dermatology consult, resume when Grade ≤1
• Grade 4 or Stevens-Johnson syndrome/TEN: Permanently discontinue, hospitalize, supportive care

Pruritus:
• Oral antihistamines, topical emollients, continue study drug unless Grade 3-4

Guidelines for Other Chemotherapy-Specific Toxicities:

For participants receiving standard-of-care chemotherapy, refer to:
• Agent-specific prescribing information
• NCCN Guidelines for Management of Chemotherapy-Induced adverse events
• ASCO Guidelines for Hematopoietic Growth Factors, Antiemetics
• Institutional policies and procedures

Document all AE management in source records and eCRF including:
• Medications administered (drug, dose, route, dates)
• Procedures performed
• Consultations obtained
• Outcomes"""

doc.add_paragraph(ae_management)

doc.add_page_break()

print("✓ Sections 5-7 created successfully")


#############################################################################
# SECTION 8: EFFICACY ASSESSMENTS
#############################################################################

doc.add_heading('8. EFFICACY ASSESSMENTS', 1)

doc.add_heading('8.1 Tumor Assessments', 2)

tumor_assessment_text = """Tumor assessments will be performed using computed tomography (CT) or magnetic resonance imaging (MRI) according to Response Evaluation Criteria in Solid Tumors (RECIST) Version 1.1.

Timing of Tumor Assessments:
• Baseline: Within 28 days prior to randomization
• During Treatment:
  - Every 6 weeks (±7 days) from randomization for the first 48 weeks
  - Every 9 weeks (±7 days) thereafter until disease progression or start of new anticancer therapy
• End of Treatment: If not performed within prior 6 weeks
• Post-Treatment: Continue every 9 weeks until disease progression or start of new anticancer therapy

Imaging Modality:
• Same imaging modality (CT or MRI) should be used throughout the study for consistency
• CT preferred for chest, abdomen, pelvis
• MRI may be used if CT contraindicated (contrast allergy, pregnancy)
• Brain MRI required only if clinical suspicion of CNS metastases
• Bone scans or PET/CT not routinely required but may be used to confirm equivocal lesions

Anatomical Coverage:
• Chest (including neck if SCCHN)
• Abdomen and pelvis
• Other sites of known metastatic disease
• Brain MRI at screening if clinically indicated; during treatment if new neurologic symptoms develop

Imaging Acquisition:
• Contrast-enhanced imaging required unless contraindicated
• Slice thickness: ≤5 mm for target lesions, ≤10 mm for non-target lesions
• Upload all images to central imaging vendor within 72 hours of acquisition
• Follow Imaging Charter for detailed acquisition parameters

Tumor Assessment by RECIST v1.1:

Target Lesions (up to 5 total, maximum 2 per organ):
• Select measurable lesions representative of disease burden
• Select lesions suitable for reproducible measurement
• Longest diameter must be ≥10 mm by CT (≥15 mm for lymph nodes)
• Avoid lesions in previously irradiated areas unless progression documented
• Record longest diameter and perpendicular diameter
• Same target lesions should be followed throughout study

Non-Target Lesions:
• All other sites of disease including:
  - Small lesions (longest diameter <10 mm or lymph nodes <15 mm)
  - Bone lesions
  - Leptomeningeal disease
  - Ascites, pleural/pericardial effusions
  - Lymphangitic disease
• Evaluate as present, absent, or unequivocal progression

New Lesions:
• Any new malignant lesion constitutes disease progression
• New lesion must be unequivocal and not due to differences in scanning technique, tumor flare, or inflammation
• If doubt about new lesion, continue treatment and confirm on next assessment

Response Criteria per RECIST v1.1:

Complete Response (CR):
• Disappearance of all target and non-target lesions
• All pathological lymph nodes must have short axis <10 mm
• No new lesions
• Requires confirmation ≥4 weeks later

Partial Response (PR):
• ≥30% decrease in sum of longest diameters of target lesions
• No unequivocal progression of non-target lesions
• No new lesions
• Requires confirmation ≥4 weeks later

Stable Disease (SD):
• Neither sufficient shrinkage to qualify for PR nor sufficient increase to qualify for PD
• No new lesions
• No unequivocal progression of non-target lesions

Progressive Disease (PD):
• ≥20% increase AND ≥5 mm absolute increase in sum of longest diameters of target lesions, OR
• Unequivocal progression of non-target lesions, OR
• Appearance of one or more new lesions

Not Evaluable (NE):
• Inadequate image quality
• Missing images
• Participant withdrew before first assessment

Best Overall Response:
• Best response recorded from start of treatment until disease progression or start of new therapy
• For PR or CR: Requires confirmation by repeat assessment ≥4 weeks later
• SD must be achieved at ≥6 weeks from randomization to be considered best response

Confirmation of Response:
• CR and PR must be confirmed by repeat imaging ≥4 weeks after initial documentation
• Confirmed response used for ORR analysis
• Unconfirmed responses will be analyzed as sensitivity analysis

Blinded Independent Central Review (BICR):
• All imaging will be evaluated by BICR radiologists in addition to investigator assessment
• Two independent radiologists will review each scan
• Discordant reads will be adjudicated by third radiologist
• BICR assessments will be used for primary efficacy analyses
• BICR radiologists will be blinded to:
  - Treatment assignment
  - Clinical data
  - Investigator assessments
  - Patient outcomes

Clinical Progression:
• If clinical evidence of disease progression occurs between scheduled assessments (e.g., new symptom, declining performance status), perform imaging to confirm
• Clinical progression alone without imaging confirmation does not constitute PD for efficacy analyses
• Participants may discontinue treatment for clinical progression at investigator discretion

Pseudoprogression:
• Initial increase in tumor burden or appearance of new lesions followed by subsequent decrease
• Rare with this mechanism but possible
• If clinical status is stable/improving despite imaging evidence of PD, may continue treatment with repeat imaging in 4-6 weeks to confirm true progression
• Discuss with medical monitor before continuing treatment past imaging progression"""

doc.add_paragraph(tumor_assessment_text)

doc.add_heading('8.2 Response Definitions', 2)

response_defs = """Primary Efficacy Endpoints:

Overall Response Rate (ORR):
• Definition: Proportion of participants who achieve Complete Response (CR) or Partial Response (PR) as assessed by BICR per RECIST v1.1
• Numerator: Number of participants with confirmed CR or PR
• Denominator: Number of randomized participants (intent-to-treat population)
• Response must be confirmed by repeat imaging ≥4 weeks after initial documentation
• Participants without post-baseline assessment will be classified as non-responders
• Time Frame: From randomization until disease progression or start of new therapy (up to 24 months)

Progression-Free Survival (PFS):
• Definition: Time from randomization to first documented disease progression per BICR using RECIST v1.1 or death from any cause, whichever occurs first
• Censoring rules:
  - Participants without documented progression or death will be censored at date of last adequate tumor assessment
  - Participants starting new anticancer therapy before documented progression will be censored at last tumor assessment prior to new therapy
  - Participants with no post-baseline tumor assessment will be censored at randomization date
• Time Frame: From randomization to progression or death (up to 36 months)

Secondary Efficacy Endpoints:

Overall Survival (OS):
• Definition: Time from randomization to death from any cause
• Participants alive at time of analysis will be censored at last known alive date
• Participants lost to follow-up will be censored at last contact date
• Time Frame: From randomization to death (up to 48 months)

Duration of Response (DOR):
• Definition: Time from first documented confirmed response (CR or PR) to first documented disease progression or death from any cause
• Applies only to participants who achieve confirmed CR or PR
• Censoring: Participants without progression or death will be censored at last adequate tumor assessment
• Time Frame: From first response to progression or death (up to 24 months)

Disease Control Rate (DCR):
• Definition: Proportion of participants who achieve CR, PR, or Stable Disease (SD) lasting ≥6 weeks
• Numerator: Number of participants with confirmed CR, PR, or SD ≥6 weeks
• Denominator: Number of randomized participants
• Time Frame: From randomization to disease progression (up to 24 months)

Time to Response (TTR):
• Definition: Time from randomization to first documented confirmed response (CR or PR)
• Applies only to responders
• Time Frame: From randomization to first response (up to 24 months)

Clinical Benefit Rate (CBR):
• Definition: Proportion of participants who achieve CR, PR, or durable SD (SD lasting ≥24 weeks)
• Exploratory endpoint
• Time Frame: From randomization to disease progression (up to 24 months)

Landmark PFS Rates:
• Proportion of participants alive and progression-free at 6, 12, 18, and 24 months
• Calculated using Kaplan-Meier method
• Time Frame: 6, 12, 18, 24 months from randomization

Landmark OS Rates:
• Proportion of participants alive at 12, 24, 36, and 48 months
• Calculated using Kaplan-Meier method
• Time Frame: 12, 24, 36, 48 months from randomization"""

doc.add_paragraph(response_defs)

doc.add_heading('8.3 Health-Related Quality of Life', 2)

qol_text = """Health-related quality of life (HRQoL) will be assessed using the EQ-5D-5L (EuroQol 5-Dimension 5-Level) questionnaire.

EQ-5D-5L Instrument:
The EQ-5D-5L consists of:
• Descriptive System: 5 dimensions with 5 levels each
  - Mobility
  - Self-care
  - Usual activities
  - Pain/discomfort
  - Anxiety/depression
• Visual Analogue Scale (VAS): 0-100 scale for self-rated health status

Administration Schedule:
• Baseline (Day 1 prior to first dose)
• Day 1 of Cycles 1, 2, 3, 5, 7, 9, 11, 13, 15, 17
• At time of disease progression
• End of Treatment

Administration Instructions:
• Participant should complete questionnaire before any study procedures
• Provide questionnaire in participant's native language
• Participant completes independently without assistance from site staff or family
• Site staff should check for completeness before participant leaves
• If questionnaire not completed at visit, may be completed at home and returned by mail within 3 days

Analysis:
• Calculate EQ-5D-5L index score based on country-specific value sets
• Assess VAS score
• Compare changes from baseline between treatment arms
• Assess time to deterioration in HRQoL
• Proportion of participants with clinically meaningful improvement (≥7-point increase in VAS)

Missing Data:
• Make every effort to collect HRQoL at scheduled visits
• Participants who discontinue treatment should continue HRQoL assessments
• Missing items will be handled according to EQ-5D-5L scoring guidelines"""

doc.add_paragraph(qol_text)

doc.add_page_break()

#############################################################################
# SECTION 9: BIOMARKER ASSESSMENTS
#############################################################################

doc.add_heading('9. BIOMARKER ASSESSMENTS', 1)

doc.add_heading('9.1 Pharmacokinetic Assessments', 2)

pk_text = """Blood samples for pharmacokinetic (PK) analysis of KIT-188 will be collected from participants in the KIT-188 arm only.

PK Sampling Schedule:
Intensive PK Sampling (Cycles 1-4):
• Day 1, 8, 15: Pre-dose and end of infusion (EOI)
• Collect within 5 minutes before start of infusion and within 10 minutes after end of infusion

Sparse PK Sampling (Cycles 5, 7, 9):
• Day 1: Pre-dose only

End of Treatment:
• Pre-dose if study drug administered; otherwise collect at EOT visit

Sample Collection Procedure:
• Collect 4 mL blood in serum separator tube (SST)
• Allow to clot at room temperature for 30 minutes
• Centrifuge at 1500 × g for 10 minutes at 4°C
• Transfer serum to cryovial
• Store frozen at -70°C or colder until shipment
• Ship to central laboratory on dry ice per Laboratory Manual

Documentation:
For each PK sample, record:
• Date and time of sample collection
• Date and time of study drug infusion (start and end)
• Relationship to study drug administration (pre-dose, EOI)
• Any deviations from planned PK sampling

PK Parameters:
The following PK parameters will be calculated using non-compartmental analysis:
• Cmax: Maximum observed serum concentration
• Tmax: Time to maximum concentration
• AUC0-last: Area under the concentration-time curve from time 0 to last measurable concentration
• AUC0-inf: Area under the concentration-time curve from time 0 extrapolated to infinity
• t½: Terminal elimination half-life
• CL: Systemic clearance
• Vss: Volume of distribution at steady state
• Accumulation ratio: Ratio of AUC at steady state to AUC after first dose

PK Analysis:
• Descriptive statistics (mean, SD, CV%, median, range) for PK parameters
• Dose proportionality assessment
• Comparison to Phase 1 PK data
• Assessment of accumulation
• PK/PD relationship analysis (PK exposure vs. efficacy and safety)
• Population PK modeling to evaluate effect of covariates (body weight, renal function, hepatic function, age, sex)

Special Populations PK:
• Subgroup analyses by:
  - Renal function (CrCl categories)
  - Hepatic function (bilirubin/ALT categories)
  - Age (<65 vs. ≥65 years)
  - Sex
  - Body weight tertiles"""

doc.add_paragraph(pk_text)

doc.add_heading('9.2 Immunogenicity Assessments', 2)

ada_text = """Blood samples for assessment of anti-drug antibodies (ADA) to KIT-188 will be collected from participants in the KIT-188 arm only.

ADA Sampling Schedule:
• Pre-dose on Day 1 of Cycles 1, 2, 3, 4, 5, 7, 9
• End of Treatment
• Safety Follow-Up (30 days and 90 days post-treatment)

Sample Collection Procedure:
• Collect 4 mL blood in serum separator tube (SST)
• Collect pre-dose sample before PK sample if both collected same day
• Process and store as per PK sample procedure
• Store frozen at -70°C or colder until shipment
• Ship to central laboratory on dry ice per Laboratory Manual

ADA Analysis:
Samples will be analyzed using a validated tiered approach:
1. Screening Assay: Detect presence of anti-KIT-188 antibodies
2. Confirmatory Assay: Confirm specificity of positive samples
3. Titer Assay: Determine antibody titer for confirmed positive samples
4. Neutralizing Antibody Assay: Assess neutralizing capacity of antibodies

ADA Classifications:
• ADA Negative: Negative in screening assay or not confirmed in confirmatory assay
• ADA Positive: Confirmed positive for anti-KIT-188 antibodies
  - Treatment-Emergent ADA: Baseline negative, post-baseline positive
  - Treatment-Boosted ADA: Baseline positive with ≥4-fold increase in titer
  - Pre-existing ADA: Baseline positive without significant titer increase
• Neutralizing ADA Positive: Confirmed ADA with neutralizing activity

Outcomes Assessment:
• Incidence and prevalence of ADA at each time point
• Incidence of treatment-emergent ADA
• Incidence of neutralizing antibodies
• Relationship between ADA status and:
  - PK parameters (clearance, Cmax, AUC)
  - Efficacy endpoints (ORR, PFS, OS)
  - Safety outcomes (infusion reactions, hypersensitivity, loss of efficacy)
• Time course of ADA development
• Persistence of ADA after treatment discontinuation

Clinical Impact Assessment:
For participants who develop ADA:
• Compare PK parameters before and after ADA development
• Assess impact on efficacy (best overall response, PFS)
• Assess impact on safety (incidence of infusion reactions, hypersensitivity events)
• Descriptive analysis only; no formal hypothesis testing"""

doc.add_paragraph(ada_text)

doc.add_heading('9.3 Tumor Tissue Biomarkers', 2)

tissue_biomarkers = """Tumor tissue samples will be collected to assess CCR8 expression, regulatory T cell infiltration, and other biomarkers of response.

Tissue Collection Requirements:

Archival Tissue (Mandatory):
• Formalin-fixed paraffin-embedded (FFPE) tumor tissue from prior biopsy or surgery
• Preference for tissue from metastatic site
• Minimum 15 unstained slides (4-5 μm thickness) or tissue block
• Tissue should be <3 years old
• If archival tissue unavailable or inadequate, fresh pre-treatment biopsy required

Fresh Biopsy (Optional Substudy):
Participants may consent to optional tumor biopsies:
• Baseline biopsy (before first dose)
• On-treatment biopsy (Cycle 2 Day 10 ±2 days)

Biopsy Guidelines:
• Core needle biopsies (minimum 3 cores, 18-gauge or larger)
• Excisional or incisional biopsies acceptable
• Image-guided biopsy for deep lesions
• Avoid biopsying target lesions used for RECIST assessment
• One core for immediate FFPE processing
• Optional: Additional cores for fresh tissue analysis if local lab capabilities available

Safety Considerations for Biopsy:
• Obtain informed consent specific to biopsy substudy
• Screen for bleeding disorders, anticoagulation
• Hold antiplatelet agents per institutional guidelines
• Adequate platelet count (≥75,000/μL) and coagulation parameters (INR ≤1.5)
• Monitor post-biopsy per institutional standards
• Report any biopsy-related complications as AEs

Biomarker Assessments:

Primary Biomarkers:
• CCR8 expression on tumor-infiltrating lymphocytes:
  - Immunohistochemistry (IHC) for CCR8
  - Quantify % CCR8+ cells in tumor microenvironment
  - H-score (intensity × percentage)
  
• Regulatory T cell (Treg) infiltration:
  - IHC for FOXP3 (pan-Treg marker)
  - IHC for CD4, CD25
  - Quantify Treg density (cells/mm²)
  - Ratio of CCR8+ Tregs to total Tregs

• Effector T cell infiltration:
  - IHC for CD8
  - Quantify CD8+ T cell density
  - Ratio of CD8+ T cells to FOXP3+ Tregs (CD8:Treg ratio)

Secondary Biomarkers:
• PD-L1 expression (22C3 or SP263 assay)
  - Tumor Proportion Score (TPS)
  - Combined Positive Score (CPS)
  
• Tumor mutational burden (TMB) by whole exome sequencing
  - Mutations per megabase
  - High (≥10 mut/Mb) vs. low (<10 mut/Mb)

• Mismatch repair (MMR) status / microsatellite instability (MSI)
  - IHC for MLH1, MSH2, MSH6, PMS2
  - MSI testing by PCR

• Gene expression profiling:
  - RNA extraction from FFPE tissue
  - NanoString or RNA sequencing
  - Immune gene signatures (T cell-inflamed, immunosuppressive)
  - Predictive signature development

Exploratory Biomarkers:
• Additional immune cell populations (CD4+, NK cells, macrophages, MDSCs)
• Immune checkpoint molecules (PD-1, CTLA-4, LAG-3, TIM-3)
• Cytokines and chemokines
• Angiogenesis markers
• Tumor genomic alterations

On-Treatment Changes (Biopsy Substudy):
• Changes in Treg infiltration (baseline vs. on-treatment)
• Changes in CD8+ T cell infiltration
• Changes in CCR8 expression
• Changes in activation markers
• Changes in proliferation markers (Ki-67)

Biomarker Analyses:

Descriptive Analyses:
• Baseline biomarker prevalence
• Correlation between biomarkers
• Association with clinical characteristics

Predictive Analyses:
• Biomarker levels vs. ORR, PFS, OS
• Define biomarker cut-points using optimal methods
• Subgroup analyses by biomarker status (high vs. low)
• Treatment-by-biomarker interaction tests

Pharmacodynamic Analyses:
• Baseline to on-treatment changes in Treg infiltration
• Correlation between PK exposure and biomarker changes
• Correlation between biomarker changes and clinical outcomes

Sample Size for Biomarker Analyses:
• Archival tissue expected from ~90% of participants (~405 samples)
• Fresh biopsy substudy: Target 60 participants (30 per arm)
• Adequate power for exploratory predictive biomarker analyses

Tissue Handling and Shipment:
• Follow Tissue Collection Manual for detailed procedures
• Ship FFPE tissue to central laboratory at ambient temperature
• Include pathology report with each tissue shipment
• Central laboratory will perform sectioning, staining, scanning
• Digital pathology images will be analyzed by board-certified pathologists"""

doc.add_paragraph(tissue_biomarkers)

doc.add_heading('9.4 Blood-Based Biomarkers', 2)

blood_biomarkers = """Blood samples for exploratory biomarker analyses will be collected from participants who consent to the optional biomarker substudy.

Sample Collection Schedule:
• Baseline (Day 1 pre-dose)
• Cycle 1 Day 1 (pre-dose)
• Cycle 2 Day 1 (pre-dose)
• Cycle 3 Day 1 (pre-dose)

Sample Collection Procedure:

Serum:
• Collect 10 mL blood in serum separator tube (SST)
• Process within 2 hours of collection
• Centrifuge, aliquot serum into cryovials
• Store at -70°C or colder

Plasma:
• Collect 10 mL blood in EDTA tube
• Process within 2 hours of collection
• Centrifuge, aliquot plasma into cryovials
• Store at -70°C or colder

Peripheral Blood Mononuclear Cells (PBMC):
• Collect 20 mL blood in sodium heparin CPT tubes
• Process within 4 hours of collection
• Isolate PBMC by density gradient centrifugation
• Cryopreserve in freezing medium
• Store in liquid nitrogen vapor phase

Whole Blood:
• Collect 2.5 mL in PAXgene RNA tube for gene expression
• Mix immediately by inversion
• Store at -20°C or -70°C

Biomarker Assessments:

Immune Cell Populations (Flow Cytometry on PBMC):
• T cell subsets:
  - CD4+ T cells, CD8+ T cells
  - Regulatory T cells (CD4+CD25+FOXP3+)
  - CCR8+ Tregs
  - Activated T cells (CD69+, CD137+)
  - Memory/effector phenotypes (CD45RA, CCR7)
  - Exhaustion markers (PD-1, LAG-3, TIM-3)

• B cells and NK cells:
  - Total B cells (CD19+)
  - NK cells (CD56+CD3-)

• Myeloid cells:
  - Monocytes (CD14+, CD16+)
  - Myeloid-derived suppressor cells (MDSCs)

Soluble Factors (Serum/Plasma):
• Cytokines:
  - IL-2, IL-6, IL-10, IL-12, IL-17
  - IFN-γ, TNF-α
  - TGF-β

• Chemokines:
  - CCL1, CCL17, CCL22 (CCR8 ligands)
  - CXCL9, CXCL10, CXCL11
  - Other inflammatory chemokines

• Soluble immune checkpoints:
  - Soluble PD-1, PD-L1
  - Soluble CTLA-4

• Growth factors and angiogenic factors:
  - VEGF, bFGF, PlGF

• Acute phase reactants:
  - C-reactive protein (CRP)
  - Serum amyloid A (SAA)

Gene Expression (PAXgene Blood RNA):
• Global gene expression profiling by RNA sequencing
• Immune gene signatures
• Pathway analysis
• Predictive signature development

Circulating Tumor DNA (ctDNA):
• Cell-free DNA extraction from plasma
• Targeted sequencing for tumor-specific mutations
• Assessment of molecular response
• Detection of resistance mechanisms

Exploratory Proteomics:
• Mass spectrometry-based proteomics on serum
• Identify novel biomarkers of response or resistance
• Validate candidate biomarkers by ELISA

Biomarker Analysis Plans:

Pharmacodynamic Analyses:
• Changes from baseline in Treg populations
• Changes in CD8+ T cell populations
• Changes in activation markers
• Correlation with KIT-188 PK exposure
• Time course of pharmacodynamic effects

Predictive Analyses:
• Baseline biomarker levels vs. clinical outcomes (ORR, PFS, OS)
• On-treatment changes vs. clinical outcomes
• Identify biomarker signatures predictive of response
• Machine learning approaches for signature development

Mechanistic Analyses:
• Relationship between tissue and blood biomarkers
• Correlation between biomarker changes and tumor shrinkage
• Mechanisms of resistance
• Comparison of responders vs. non-responders

Sample Size:
• Target enrollment: 90 participants (60% of total, ~45 per arm)
• Will provide adequate precision for exploratory biomarker analyses
• Subgroup analyses by biomarker status will have limited power

Statistical Considerations:
• Analyses will be exploratory and hypothesis-generating
• No formal statistical testing; confidence intervals will be presented
• Multiple testing adjustments not planned
• Findings will require validation in future studies"""

doc.add_paragraph(blood_biomarkers)

doc.add_page_break()

#############################################################################
# SECTION 10: STATISTICAL CONSIDERATIONS
#############################################################################

doc.add_heading('10. STATISTICAL CONSIDERATIONS', 1)

doc.add_heading('10.1 Statistical Hypotheses', 2)

hypotheses_text = """This study is designed to demonstrate the superiority of KIT-188 compared to standard-of-care chemotherapy for both co-primary endpoints: Overall Response Rate (ORR) and Progression-Free Survival (PFS).

Co-Primary Endpoints:

Overall Response Rate (ORR):
• Null Hypothesis (H0): ORR_KIT-188 = ORR_SOC
• Alternative Hypothesis (H1): ORR_KIT-188 > ORR_SOC

Where:
• ORR_KIT-188 = Overall response rate in KIT-188 arm
• ORR_SOC = Overall response rate in standard-of-care arm

Progression-Free Survival (PFS):
• Null Hypothesis (H0): HR = 1
• Alternative Hypothesis (H1): HR < 1

Where:
• HR = Hazard ratio for disease progression or death (KIT-188 vs. SOC)

Success Criteria:
The study will be considered successful if BOTH co-primary endpoints achieve statistical significance at the two-sided α = 0.05 level:
• ORR: p-value < 0.05 (two-sided test)
• PFS: p-value < 0.05 (two-sided test, stratified log-rank test)

If only one co-primary endpoint achieves significance, the study will not meet its primary objective. Both endpoints must demonstrate statistically significant benefit for regulatory approval.

Hierarchical Testing Strategy:
To control Type I error, the two co-primary endpoints will be tested using a hierarchical approach:
1. Test PFS first at α = 0.05 (two-sided)
2. If PFS is significant, test ORR at α = 0.05 (two-sided)
3. If PFS is not significant, ORR will still be tested but considered exploratory

This hierarchy is based on regulatory guidance that PFS is generally preferred over ORR as a primary endpoint for approval in the oncology setting.

Secondary Endpoints:
• Overall Survival (OS)
• Duration of Response (DOR)
• Disease Control Rate (DCR)
• Safety endpoints

Secondary endpoints will be analyzed descriptively without formal hypothesis testing for the primary analysis. OS will be formally tested at interim and final analyses with appropriate alpha spending.

Multiplicity Adjustments:
• No multiplicity adjustment for co-primary endpoints as both must be significant
• Planned stratified subgroup analyses for tumor type (NSCLC, GEA, SCCHN) will be exploratory
• No multiplicity adjustment for secondary endpoints in primary analysis
• OS will be tested using a group sequential design with alpha spending at interim analyses"""

doc.add_paragraph(hypotheses_text)

doc.add_heading('10.2 Sample Size Determination', 2)

sample_size_text = """The sample size for this study is based on providing adequate power for both co-primary endpoints: ORR and PFS.

Sample Size Assumptions:

Overall Response Rate (ORR):
• Standard-of-care ORR: 15%
• KIT-188 ORR: 30% (improvement of 15 percentage points)
• Two-sided α = 0.05
• Power = 90%
• Sample size per arm: 167 participants
• Total sample size: 334 participants

The ORR assumptions are based on:
• Historical data showing 10-20% ORR for second-line chemotherapy in these tumor types
• Phase 1 expansion data showing 28% ORR for KIT-188
• Clinically meaningful improvement of 15 percentage points

Progression-Free Survival (PFS):
• Control arm median PFS: 3.5 months
• Hazard ratio: 0.65 (KIT-188 vs. SOC)
• KIT-188 median PFS: 5.4 months (improvement of 1.9 months)
• Two-sided α = 0.05
• Power = 90%
• Target PFS events: 340 events
• Sample size per arm: 225 participants
• Total sample size: 450 participants

The PFS assumptions are based on:
• Historical median PFS of 3-4 months for second-line chemotherapy
• Phase 1 data suggesting median PFS of 5.0-5.8 months
• Hazard ratio of 0.65 represents clinically meaningful improvement
• Assumes 18-month accrual period
• Assumes minimum 12-month follow-up after last patient randomized

Final Sample Size:
• The study will randomize 450 participants (225 per arm) to meet PFS sample size requirements
• This sample size also provides >90% power for ORR (exceeds the 334 required)
• Accounts for approximately 5% unevaluability rate

Stratification:
Randomization will be stratified by:
• Tumor type: NSCLC, GEA, SCCHN
• ECOG PS: 0 vs. 1

Enrollment Targets by Tumor Type:
• NSCLC: ~270 participants (60%)
• GEA: ~90 participants (20%)
• SCCHN: ~90 participants (20%)

Event Projections:
• Expected PFS events at 12 months after last patient randomized: 320 (71%)
• Expected PFS events at 18 months after last patient randomized: 360 (80%)
• Primary analysis triggered by 340 PFS events (approximately 15-18 months after last patient randomized)

Lost to Follow-Up Assumptions:
• Assumed 2% annual lost-to-follow-up rate
• All randomized participants will be included in ITT analyses regardless of follow-up"""

doc.add_paragraph(sample_size_text)

doc.add_heading('10.3 Analysis Populations', 2)

populations_text = """The following analysis populations will be defined for this study:

Intent-to-Treat (ITT) Population:
• Definition: All randomized participants
• Primary population for efficacy analyses
• Participants will be analyzed according to randomized treatment assignment regardless of:
  - Treatment actually received
  - Protocol deviations
  - Withdrawal from study
• Participants will not be excluded from ITT population for any reason

Per-Protocol (PP) Population:
• Definition: Subset of ITT population without major protocol deviations
• Major protocol deviations include:
  - Did not meet eligibility criteria
  - Did not receive any study treatment
  - Received <2 cycles of study treatment due to non-compliance (not due to AE or progression)
  - Missing baseline tumor assessment
  - Missing all post-baseline tumor assessments
  - Used prohibited concomitant medication that could affect efficacy (e.g., other immunotherapy)
  - Other major deviations affecting efficacy assessment
• Secondary population for efficacy analyses (sensitivity analyses)
• Participants will be analyzed according to randomized treatment assignment

Safety Population:
• Definition: All participants who received at least one dose (complete or partial) of study treatment
• Primary population for safety analyses
• Participants will be analyzed according to treatment actually received
• If participant receives both KIT-188 and SOC chemotherapy, they will be analyzed in KIT-188 arm for safety

Pharmacokinetic Population:
• Definition: All participants in KIT-188 arm who received at least one dose and have at least one evaluable PK sample
• Participants with major PK sampling deviations may be excluded from specific PK analyses

Biomarker-Evaluable Population:
• Definition: Depends on specific biomarker
• Tumor tissue biomarkers: Participants with adequate baseline tissue sample for biomarker assessment
• Blood biomarkers: Participants with baseline and at least one post-baseline biomarker sample
• Participants with inadequate or missing samples will be excluded from specific biomarker analyses

Subpopulations:
The following subpopulations will be analyzed:
• By tumor type: NSCLC, GEA, SCCHN
• By ECOG PS: 0, 1
• By PD-L1 status: High (CPS ≥10 or TPS ≥50%), low (<10 or <50%), unknown
• By prior lines of therapy: 1 line, 2 lines, 3 lines
• By best response to prior anti-PD-(L)1: CR/PR, SD, PD
• By CCR8 expression: High, low (if data available)

Population Determination:
• Final determination of analysis populations will be made prior to database lock
• Protocol deviations will be reviewed by a blinded Protocol Deviation Review Committee
• Committee will classify deviations as minor or major
• Major deviations will result in exclusion from PP population
• Documentation of population assignment will be maintained"""

doc.add_paragraph(populations_text)

doc.add_heading('10.4 Statistical Analyses', 2)

doc.add_heading('10.4.1 Primary Efficacy Analyses', 3)

primary_analyses = """The primary efficacy analyses will be performed on the Intent-to-Treat (ITT) population.

Overall Response Rate (ORR):

Statistical Method:
• ORR will be compared between treatment arms using the Cochran-Mantel-Haenszel (CMH) test stratified by randomization stratification factors (tumor type, ECOG PS)
• Two-sided significance level: α = 0.05

Point Estimates and Confidence Intervals:
• ORR and exact 95% CI (Clopper-Pearson method) will be calculated for each arm
• Treatment difference (KIT-188 - SOC) and 95% CI will be calculated using stratified Miettinen and Nurminen method
• Relative risk (KIT-188 / SOC) and 95% CI will be calculated

Handling of Missing Data:
• Participants without post-baseline tumor assessment will be classified as non-responders
• Participants who start new anticancer therapy before response assessment will be classified as non-responders
• Participants who die before response assessment will be classified as non-responders

Sensitivity Analyses:
• ORR in PP population
• ORR using investigator assessments instead of BICR
• ORR excluding participants with <1 post-baseline assessment
• Logistic regression adjusting for stratification factors and other baseline covariates
• Tipping point analysis to assess robustness to missing data assumptions

Supportive Analyses:
• ORR by tumor type subgroup
• ORR by PD-L1 expression subgroup
• ORR by other baseline characteristics
• Best overall response distribution (CR, PR, SD, PD, NE)

Progression-Free Survival (PFS):

Statistical Method:
• PFS will be compared between treatment arms using stratified log-rank test stratified by randomization stratification factors (tumor type, ECOG PS)
• Two-sided significance level: α = 0.05

Point Estimates and Confidence Intervals:
• Kaplan-Meier method will be used to estimate median PFS and PFS rates at 6, 12, and 18 months
• 95% CI for median PFS will be calculated using Brookmeyer-Crowley method
• Hazard ratio (KIT-188 vs. SOC) and 95% CI will be estimated using stratified Cox proportional hazards model
• Stratified Cox model will include stratification factors as strata

Censoring Rules:
• Participants without documented progression or death will be censored at date of last adequate tumor assessment
• Participants who start new anticancer therapy before documented progression will be censored at last tumor assessment prior to new therapy
• Participants with only baseline assessment will be censored at randomization date
• Participants with missing assessments followed by progression will be censored at last adequate assessment before missing data

Handling of Missing Data:
• Primary analysis uses above censoring rules
• Sensitivity analyses will explore alternative censoring rules

Proportional Hazards Assumption:
• Assumption will be assessed graphically (log-log plots, Schoenfeld residuals)
• If assumption violated, additional analyses using alternative methods (e.g., restricted mean survival time, weighted log-rank test)

Sensitivity Analyses:
• PFS in PP population
• PFS using investigator assessments instead of BICR
• PFS censoring participants at start of new therapy (regardless of progression status)
• PFS treating start of new therapy as progression event
• Unstratified analyses
• Adjusted Cox model including baseline covariates
• Alternative PFS definitions (e.g., investigator-assessed PFS, PFS without CNS progression)

Subgroup Analyses:
Forest plot showing hazard ratios and 95% CIs for predefined subgroups:
• Tumor type (NSCLC, GEA, SCCHN)
• ECOG PS (0, 1)
• Age (<65, ≥65 years)
• Sex (male, female)
• Region (North America, Europe, Asia-Pacific)
• Prior lines of therapy (1, 2, 3)
• PD-L1 expression (high, low)
• Best response to prior anti-PD-(L)1 (CR/PR, SD, PD)

Treatment-by-subgroup interaction tests will be performed but are exploratory and not powered for definitive conclusions."""

doc.add_paragraph(primary_analyses)

doc.add_heading('10.4.2 Secondary Efficacy Analyses', 3)

secondary_analyses = """Overall Survival (OS):

Statistical Method:
• OS will be compared using stratified log-rank test and stratified Cox proportional hazards model
• Two-sided significance level with alpha spending per interim analysis plan
• Final OS analysis at approximately 330 deaths (~74% maturity)

Analysis:
• Kaplan-Meier curves for each treatment arm
• Median OS and 95% CI
• OS rates at 12, 24, 36, and 48 months
• Hazard ratio and 95% CI from stratified Cox model
• Subgroup analyses similar to PFS

Censoring:
• Participants alive will be censored at last known alive date
• Participants lost to follow-up will be censored at last contact date
• No censoring at start of subsequent therapy

Interim Analyses:
• Planned interim OS analyses at 12, 18, and 24 months after primary analysis
• Group sequential design with O'Brien-Fleming spending function
• IDMC will review interim OS data

Duration of Response (DOR):

Analysis Population:
• All randomized participants who achieve confirmed CR or PR (ITT population)

Statistical Method:
• Kaplan-Meier method to estimate median DOR and DOR rates
• 95% CI using Brookmeyer-Crowley method
• Comparison between arms using unstratified log-rank test (exploratory)

Censoring:
• Responders without progression or death censored at last adequate tumor assessment
• Responders starting new therapy censored at last assessment before new therapy

Presentation:
• Median DOR and 95% CI by treatment arm
• Kaplan-Meier curves
• DOR rates at 6 and 12 months
• Distribution of DOR (quartiles, range)

Disease Control Rate (DCR):

Definition:
• Proportion of participants achieving CR, PR, or SD ≥6 weeks

Statistical Method:
• DCR compared between arms using stratified CMH test
• Point estimates, 95% CI, treatment difference similar to ORR analysis
• Sensitivity and subgroup analyses similar to ORR

Time to Response (TTR):

Analysis Population:
• Participants who achieve confirmed CR or PR

Statistical Method:
• Descriptive statistics (median, quartiles, range)
• Kaplan-Meier estimates treating non-responders as censored observations
• No formal comparison between arms

Clinical Benefit Rate (CBR):

Definition:
• CR + PR + durable SD (SD ≥24 weeks)

Statistical Method:
• Descriptive analysis similar to DCR
• Exploratory comparison between arms

Landmark PFS and OS Rates:

Method:
• Kaplan-Meier method to estimate rates at pre-specified time points
• 95% CI calculated using Greenwood formula
• Presented in tables and on Kaplan-Meier curves
• No formal statistical testing

Health-Related Quality of Life (HRQoL):

Analysis Method:
• Mixed model repeated measures (MMRM) to assess change from baseline in EQ-5D-5L VAS score
• Model includes treatment, visit, treatment-by-visit interaction, stratification factors, baseline VAS score
• Between-group comparison at each visit
• Time to deterioration (≥7-point decrease in VAS) analyzed using log-rank test

Missing Data:
• MMRM uses all available data without imputation
• Sensitivity analysis using pattern mixture model to assess impact of missing data

Presentation:
• Mean change from baseline by visit and treatment arm
• LS mean difference between arms at each visit with 95% CI
• Kaplan-Meier curves for time to deterioration
• Responder analysis (proportion with ≥7-point improvement)"""

doc.add_paragraph(secondary_analyses)

doc.add_heading('10.4.3 Safety Analyses', 3)

safety_analyses = """Safety analyses will be performed on the Safety Population (all participants who received at least one dose of study treatment).

Adverse Events:

Summary Tables:
• Overview table of participants with:
  - Any AE
  - Any treatment-related AE
  - Any Grade ≥3 AE
  - Any serious AE (SAE)
  - Any AE leading to dose delay
  - Any AE leading to treatment discontinuation
  - Any fatal AE (Grade 5)

Detailed AE Tables:
• AEs by system organ class (SOC) and preferred term (PT) per MedDRA
• Treatment-emergent AEs (TEAEs): AEs starting or worsening after first dose
• Incidence, percentages for each treatment arm
• By maximum severity grade (Grade 1, 2, 3, 4, 5)
• By relationship to study drug (related, not related)

AEs of Special Interest:
Separate analyses for:
• Infusion-related reactions
• Immune-related AEs (by SOC)
• Hematologic toxicities
• Hepatotoxicity
• Gastrointestinal toxicities
• Infections

Laboratory Assessments:

Presentation:
• Descriptive statistics (mean, SD, median, range) by visit and treatment arm
• Shift tables: Baseline grade to worst post-baseline grade
• Flagging of values outside normal range or meeting protocol-defined criteria
• Potentially clinically significant abnormalities identified and tabulated

Parameters:
• Hematology: WBC, ANC, hemoglobin, platelets, lymphocytes
• Chemistry: Creatinine, ALT, AST, bilirubin, albumin, electrolytes, glucose
• Listing of Grade ≥3 laboratory abnormalities

Vital Signs and Physical Examinations:

Presentation:
• Descriptive statistics by visit and treatment arm
• Change from baseline
• Flagging of potentially clinically significant values
• New or worsening physical examination findings tabulated

ECG Data:

Presentation:
• Descriptive statistics for ECG parameters by visit
• Change from baseline in QTcF
• Categorical analysis of QTcF (≥450 ms, ≥480 ms, ≥500 ms)
• New ECG abnormalities

Exposure and Compliance:

Presentation:
• Duration of treatment (days)
• Number of cycles received
• Relative dose intensity = (actual dose / planned dose) × 100%
• Dose delays, reductions, holds
• Reasons for treatment discontinuation
• Concomitant medications by ATC classification

Statistical Comparisons:

General Approach:
• Safety data generally presented descriptively without formal hypothesis testing
• Confidence intervals (95% CI) for incidence rates may be provided
• Between-arm comparisons of AE incidence using Fisher's exact test or CMH test (stratified)
• Comparison of exposure-adjusted incidence rates (events per patient-year) if exposure differs substantially

Special Analyses:
• Time to first occurrence of AEs of interest (Kaplan-Meier method)
• Repeated events analysis for recurrent AEs (Andersen-Gill model)
• Relationship between dose intensity and AE incidence

Listings:

Detailed listings for:
• All AEs (participants, SOC, PT, grade, relationship, action, outcome)
• All SAEs
• Deaths
• AEs leading to discontinuation
• Laboratory values outside normal range
• Concomitant medications
• Protocol deviations"""

doc.add_paragraph(safety_analyses)

doc.add_heading('10.4.4 Interim Analyses', 3)

interim_analyses = """Interim Efficacy Analysis:

An interim efficacy analysis for PFS and ORR will be conducted when approximately 255 PFS events (75% of target 340 events) have occurred. This interim analysis is for informational purposes only and will not be used for early stopping for efficacy.

Objectives:
• Assess treatment effect size and confirm assumptions
• Inform planning for final analysis
• Provide data for secondary endpoints

IDMC Review:
• Independent Data Monitoring Committee (IDMC) will review interim data
• IDMC charter will define scope of review and decision rules
• IDMC may recommend:
  - Continue as planned
  - Modify sample size or event target
  - Early termination for futility or overwhelming efficacy
  - Other protocol modifications

Alpha Spending:
• No alpha spending at interim efficacy analysis
• Full alpha reserved for primary analysis

Interim Safety Analyses:

Ongoing Safety Monitoring:
• Continuous monitoring of SAEs by sponsor and IDMC
• Regular safety data reviews at protocol-specified intervals
• IDMC will review cumulative safety data every 6 months
• Safety stopping rules per IDMC charter

Formal Interim Safety Analyses:
• When 50%, 75% of participants complete 3 months of treatment
• Summary of AEs, SAEs, deaths
• Laboratory and vital sign summaries
• Assessment of benefit-risk profile

Interim OS Analyses:

Planned interim OS analyses:
• 12 months after primary PFS/ORR analysis (~150 deaths expected)
• 18 months after primary PFS/ORR analysis (~220 deaths expected)
• 24 months after primary PFS/ORR analysis (~280 deaths expected)
• Final OS analysis (~330 deaths, approximately 74% maturity)

Group Sequential Design:
• Group sequential design with O'Brien-Fleming alpha spending function
• Cumulative two-sided alpha spending:
  - Analysis 1 (12 mo): 0.0001
  - Analysis 2 (18 mo): 0.0034
  - Analysis 3 (24 mo): 0.0175
  - Analysis 4 (final): 0.0500

OS Stopping Boundaries:
• Calculated using Lan-DeMets alpha spending function
• Nominal p-values for each analysis provided in Statistical Analysis Plan
• If OS achieves significance at interim analysis, may form basis for regulatory submission
• If PFS not significant, OS interim analyses considered exploratory

IDMC Recommendations:
• IDMC may recommend early termination for:
  - Overwhelming OS benefit in KIT-188 arm
  - Futility (unlikely to demonstrate benefit)
  - Safety concerns
  - External data making study unethical or unnecessary
• Sponsor makes final decision on IDMC recommendations

Confidentiality:
• All interim analysis results remain confidential
• Only IDMC and designated sponsor personnel have access
• Study team, investigators, participants remain blinded to interim results
• IDMC recommendations communicated to sponsor without revealing results"""

doc.add_paragraph(interim_analyses)

doc.add_heading('10.5 Handling of Missing Data', 2)

missing_data = """General Principles:
• Every effort will be made to minimize missing data through careful study conduct and follow-up
• Missing data will be documented and reasons recorded
• Impact of missing data will be assessed through sensitivity analyses

Efficacy Endpoints:

ORR:
• Primary analysis: Participants without post-baseline tumor assessment classified as non-responders
• Sensitivity analyses:
  - Exclude participants without post-baseline assessment
  - Multiple imputation accounting for reason for missingness
  - Tipping point analysis

PFS:
• Primary analysis: Censoring at last adequate tumor assessment
• Alternative censoring rules explored in sensitivity analyses:
  - Censor at last contact (regardless of assessment adequacy)
  - Treat as events if missing due to clinical deterioration
  - Multiple imputation for missing progression dates

OS:
• Primary analysis: Censoring at last known alive date
• Minimal missing data expected as vital status can be verified through registries
• Sensitivity analyses if substantial loss to follow-up

HRQoL:
• MMRM analysis uses all available data without imputation
• Pattern mixture models to assess impact of non-random missingness
• Controlled imputation sensitivity analyses

Safety Endpoints:
• Safety analyses based on observed data only
• No imputation for missing safety data
• Missing data rates reported
• Participants with missing safety assessments included in denominator

Baseline Covariates:
• Missing baseline covariates handled by:
  - Multiple imputation for continuous variables
  - Missing indicator method for categorical variables
  - Sensitivity analyses excluding participants with missing covariates

Documentation:
• All missing data will be documented in eCRF with reason
• Reasons for missingness summarized by treatment arm
• Differential rates of missing data between arms investigated
• Potential bias due to missing data assessed and reported"""

doc.add_paragraph(missing_data)

doc.add_heading('10.6 Pharmacokinetic and Biomarker Analyses', 2)

pk_biomarker_stats = """Pharmacokinetic Analyses:

Population:
• PK Population (KIT-188 arm participants with evaluable PK samples)

Statistical Methods:
• Non-compartmental analysis using validated software (e.g., Phoenix WinNonlin)
• Descriptive statistics (geometric mean, CV%, median, range) for PK parameters
• Dose proportionality assessment using power model
• Accumulation ratios calculated comparing steady-state to Cycle 1
• Population PK modeling using non-linear mixed effects (NONMEM)

Covariates for Population PK:
• Demographics: Age, sex, race, body weight, BSA
• Disease characteristics: Tumor type, disease burden, baseline ECOG PS
• Organ function: Creatinine clearance, bilirubin, ALT/AST, albumin
• Concomitant medications: Potential drug-drug interactions

PK/PD Relationships:
• Exposure-response analysis for efficacy (ORR, PFS)
• Exposure-safety analysis for key toxicities
• Logistic regression for binary endpoints
• Cox regression for time-to-event endpoints
• Visualization using quartile analysis and continuous plots

Immunogenicity Analyses:

Population:
• All participants in KIT-188 arm with ≥1 ADA sample

Statistical Methods:
• Incidence and prevalence of ADA at each time point
• 95% exact confidence intervals (Clopper-Pearson method)
• Incidence of treatment-emergent ADA
• Incidence of neutralizing antibodies among ADA-positive participants
• Time course of ADA development

Impact of ADA:
• Compare PK parameters between ADA-positive and ADA-negative participants
• Compare efficacy outcomes (ORR, PFS) by ADA status
• Compare safety outcomes by ADA status
• Subgroup analyses by ADA titer (low, medium, high)
• Analyses descriptive; formal statistical testing not planned

Tumor Tissue Biomarker Analyses:

Population:
• Biomarker-evaluable population (participants with adequate tissue)

Statistical Methods:
• Descriptive statistics for biomarker expression levels
• Distribution of biomarkers by tumor type
• Correlation analyses between biomarkers (Spearman correlation)

Predictive Biomarker Analyses:
• ORR by biomarker status (high vs. low) using CMH test
• PFS by biomarker status using log-rank test and Cox model
• Treatment-by-biomarker interaction tests
• ROC curve analysis to determine optimal cut-points
• Multivariate models including multiple biomarkers

Pharmacodynamic Biomarker Analyses (Biopsy Substudy):
• Paired analysis comparing baseline to on-treatment samples
• Wilcoxon signed-rank test for paired comparisons
• Mixed effects models for repeated measures
• Correlation between biomarker changes and clinical outcomes

Sample Size Considerations:
• ~90% tissue availability expected (~405 samples)
• Provides 80% power to detect interaction OR ≥2.5 for predictive biomarkers
• Biopsy substudy (n=60) provides 80% power to detect 50% change in Treg infiltration

Blood Biomarker Analyses:

Population:
• Participants consenting to optional biomarker substudy (target n=90)

Statistical Methods:
• Descriptive statistics at each time point
• Longitudinal analysis using mixed effects models
• Comparison of baseline to on-treatment using paired tests
• Comparison between treatment arms using unpaired tests

Correlation Analyses:
• Spearman correlation between blood and tissue biomarkers
• Correlation between biomarker changes and tumor shrinkage
• Correlation with PK exposure

Predictive and Prognostic Analyses:
• Logistic regression for ORR
• Cox regression for PFS and OS
• Machine learning approaches for signature development:
  - Random forest
  - Elastic net regression
  - Support vector machines
• Cross-validation to assess predictive performance
• External validation in independent cohort if available

Multiplicity:
• All biomarker analyses are exploratory
• No adjustment for multiple comparisons
• Results should be interpreted with appropriate caution
• Findings require validation in independent studies"""

doc.add_paragraph(pk_biomarker_stats)

doc.add_page_break()

#############################################################################
# SECTION 11: SUPPORTING DOCUMENTATION AND OPERATIONAL CONSIDERATIONS
#############################################################################

doc.add_heading('11. SUPPORTING DOCUMENTATION AND OPERATIONAL CONSIDERATIONS', 1)

doc.add_heading('11.1 Regulatory, Ethical, and Study Oversight Considerations', 2)

doc.add_heading('11.1.1 Informed Consent Process', 3)

consent_process = """The informed consent process will be conducted in accordance with the ethical principles in the Declaration of Helsinki, ICH GCP guidelines (E6[R2]), and applicable regulatory requirements (21 CFR Part 50, 45 CFR Part 46).

Consent Documentation:
• Written informed consent must be obtained before any study-specific procedures
• Informed consent form (ICF) must be reviewed and approved by IRB/IEC before use
• ICF must be in language understandable to the participant
• Participant will be given adequate time to review ICF and ask questions
• Investigator or qualified designee will explain:
  - Purpose and procedures of the study
  - Experimental nature of treatment
  - Potential risks and benefits
  - Alternative treatments available
  - Voluntary nature of participation
  - Right to withdraw at any time without penalty
  - Confidentiality protections
  - Compensation for injury (where applicable)
  - How study results will be used

• Participant must sign and date ICF before any study procedures
• Person obtaining consent must sign and date ICF
• Participant receives copy of signed ICF
• Original ICF filed in site regulatory files

Re-consent Requirements:
Participants must be re-consented for substantial protocol amendments that:
• Change study procedures or assessments
• Affect risks or benefits
• Alter participant rights or welfare
• Add optional procedures

Special Consents:
Separate informed consent required for:
• Optional tumor biopsy substudy
• Optional blood biomarker substudy
• Optional tissue banking for future research
• Genetic testing (if applicable)

Consent for Participants with Impaired Decision-Making:
• Participants must have capacity to provide informed consent
• If capacity is questionable, assessment by qualified healthcare provider required
• Legally authorized representatives may provide consent per local regulations
• Participant assent obtained when appropriate"""

doc.add_paragraph(consent_process)

doc.add_heading('11.1.2 Study Approval and Regulatory Compliance', 3)

approvals_text = """Institutional Review Board / Ethics Committee:
• Protocol, ICF, recruitment materials must be approved by IRB/IEC before study initiation
• IRB/IEC must be constituted and operate per ICH GCP and local regulations
• Continuing review and approval per IRB/IEC requirements
• Annual review or more frequently per local requirements

Regulatory Approvals:
• Study conducted under IND (FDA) and/or Clinical Trial Authorization (EMA)
• Protocol submitted to regulatory authorities per local requirements
• Study may not begin until regulatory approval/acknowledgment received

Protocol Amendments:
• Substantial amendments require IRB/IEC approval before implementation
• Administrative amendments may be implemented without IRB/IEC approval
• Investigator must not deviate from protocol without amendment (except emergency)
• Emergency deviations must be documented and reported to IRB/IEC promptly
• All amendments documented with amendment number, date, description of changes, rationale

Site Initiation:
• Sites may not enroll participants until:
  - Protocol and ICF approved by IRB/IEC
  - Regulatory approvals in place
  - Clinical trial agreement executed
  - Site staff trained
  - Study drug and materials received
  - Site initiation visit completed

Compliance with Regulations:
• Study will be conducted per ICH GCP E6(R2)
• 21 CFR Parts 50, 56, 312 (if FDA-regulated)
• 45 CFR Part 46 (if federally funded)
• Applicable local regulations
• Declaration of Helsinki principles

Financial Disclosure:
• Investigators will provide financial disclosure per 21 CFR Part 54
• Any significant financial interests will be disclosed to FDA
• Measures taken to minimize potential bias"""

doc.add_paragraph(approvals_text)

doc.add_heading('11.1.3 Data Safety Monitoring Board', 3)

idmc_text = """An Independent Data Monitoring Committee (IDMC) will provide oversight of study conduct, participant safety, and efficacy data.

IDMC Composition:
• 5-7 independent experts with no conflicts of interest
• Expertise in oncology, biostatistics, clinical trial methodology, ethics
• Independent voting members: physicians (3), biostatistician (1), patient advocate (1)
• Non-voting members: sponsor representatives, study statistician

IDMC Responsibilities:
• Review and approve IDMC Charter
• Review ongoing safety data at regular intervals (every 6 months)
• Review interim efficacy data at planned interim analyses
• Assess benefit-risk profile throughout study
• Make recommendations regarding study continuation, modification, or termination
• Maintain confidentiality of interim results

IDMC Meetings:
• Closed sessions: IDMC members only, review unblinded data
• Open sessions: Sponsor representatives may attend, review blinded aggregated data
• Ad hoc meetings as needed for safety concerns
• Minutes documented and filed

IDMC Recommendations:
May recommend to sponsor:
• Continue study as designed
• Modify study design, sample size, or procedures
• Terminate study early for:
  - Safety concerns
  - Overwhelming efficacy
  - Futility
  - External data making study unnecessary
• Implement additional safety monitoring
• Modify informed consent form

IDMC Charter:
Detailed charter defines:
• IDMC membership and responsibilities
• Meeting schedule and procedures
• Data review plans
• Statistical monitoring plans
• Stopping guidelines
• Communication procedures
• Confidentiality requirements

Sponsor Responsibilities:
• Provide IDMC with requested data in timely manner
• Consider IDMC recommendations and implement or provide justification
• Maintain confidentiality of unblinded interim data
• Report IDMC recommendations to FDA and IRBs as required"""

doc.add_paragraph(idmc_text)

doc.add_heading('11.2 Data Recording and Record Keeping', 2)

data_management = """Source Documentation:
• All study data must be recorded in source documents
• Source documents include:
  - Medical records
  - Laboratory reports
  - Imaging reports
  - Hospital records
  - Pharmacy records
  - Informed consent forms
  - Case report forms (if considered source)
• Source documents must be legible, accurate, contemporaneous, original, attributable
• Corrections made with single line through error, initialed, dated, reason documented
• No use of correction fluid or erasures

Electronic Case Report Forms (eCRF):
• Study data entered into electronic data capture (EDC) system
• eCRF designed to capture all protocol-required data
• Data entered by site staff with appropriate training and permissions
• Electronic signatures used to authenticate data
• Audit trail maintains record of all data entries, changes, queries

Data Entry and Query Resolution:
• Site staff enter data into eCRF in timely manner (within 5 business days of visit)
• EDC system performs automated validation checks
• Data managers review data and issue queries for discrepancies or missing data
• Sites respond to queries by resolving, providing explanation, or updating data
• Queries must be resolved before database lock

Data Quality Control:
• EDC system validation prior to study start
• Edit checks programmed into EDC
• Manual data review by data managers
• Monitoring visits to verify eCRF data against source documents
• Risk-based monitoring approach focusing on critical data
• Central monitoring of data trends, protocol deviations, safety signals

Essential Documents:
Per ICH GCP, the following essential documents must be maintained:
• Before study starts: IRB/IEC approvals, regulatory approvals, protocol, ICF, investigator CVs, lab certifications, study drug shipment records
• During study: Updated documents, informed consents, monitoring visit reports, SAE reports, amendments, correspondence
• After study: Final report, documentation of data retention

Record Retention:
• Study records retained per ICH GCP guidelines and local regulations
• Minimum 2 years after last approval of marketing application
• Or minimum 2 years after formal discontinuation of clinical development
• Or per local requirements (whichever is longer)
• Sponsor notifies investigator of required retention period
• Investigator obtains sponsor approval before destroying study records
• If investigator relocates, retires, or becomes unable to maintain records, sponsor must be notified

Confidentiality and Data Protection:
• All study data treated as confidential
• Participant privacy protected per local regulations (HIPAA, GDPR, etc.)
• Access to study data limited to authorized personnel
• Participants identified by unique study ID, not by name
• Personal identifying information stored separately from study data
• EDC system secured with user authentication, encryption, access controls
• Data transfer uses secure methods
• Sponsor may provide anonymized study data to regulatory authorities, collaborators, publications per consent and regulations

Electronic Systems Validation:
• EDC system validated per 21 CFR Part 11 requirements
• Validation documentation maintained
• System access controlled with unique user IDs and passwords
• Audit trail captures all system activity
• Data backup and disaster recovery procedures in place"""

doc.add_paragraph(data_management)

doc.add_heading('11.3 Study Monitoring', 2)

monitoring_text = """Monitoring Plan:
Study monitoring will be conducted using a risk-based approach focusing on critical data and processes.

On-Site Monitoring:
• Site initiation visit before enrollment begins
• Regular monitoring visits during enrollment and treatment
• Visit frequency based on enrollment rate, data quality, and risk assessment
• Close-out visit after last participant completes study

Monitoring Visit Activities:
• Verify informed consent process and documentation
• Review source documents and verify data in eCRF
• Assess protocol compliance
• Review investigational product accountability
• Assess AE reporting and SAE documentation
• Verify regulatory document maintenance
• Review laboratory certifications and quality control
• Assess data quality and completeness
• Provide training and guidance to site staff

Critical Data Verification:
100% source data verification (SDV) for:
• Informed consent
• Eligibility criteria
• Randomization
• Primary efficacy endpoints (tumor responses per BICR)
• Serious adverse events
• AEs leading to discontinuation
• Deaths

Sample SDV (20-50%) for:
• Demographics and medical history
• Non-serious adverse events
• Laboratory values
• Vital signs
• Concomitant medications

Remote Monitoring:
• Central data review between on-site visits
• Review of eCRF data for completeness, consistency, outliers
• Query generation and resolution
• Protocol deviation tracking
• Enrollment tracking
• Safety signal detection

Risk-Based Monitoring:
• Risk assessment performed at study and site level
• High-risk sites receive more frequent monitoring
• Critical processes receive more intensive oversight
• Monitoring plan may be adapted based on ongoing risk assessment

Protocol Deviations:
• Sites must document all protocol deviations
• Report to sponsor within 5 business days
• Protocol deviation log maintained at site
• Sponsor assesses significance and impact
• Significant deviations reported to IRB/IEC and FDA as required
• Repeated deviations trigger corrective and preventive actions (CAPA)

Site Performance Metrics:
• Enrollment rate
• Data quality (query rate, outstanding queries)
• Protocol compliance
• AE reporting timeliness
• Regulatory document maintenance
• Response to monitoring findings

Quality Assurance Audits:
• Sponsor may conduct audits of selected sites
• Audits independent of monitoring function
• Audit findings documented and shared with site
• Corrective actions implemented and verified"""

doc.add_paragraph(monitoring_text)

doc.add_heading('11.4 Reporting, Publication, and Data Sharing', 2)

reporting_text = """Study Reporting:

ClinicalTrials.gov Registration:
• Study registered at ClinicalTrials.gov before enrollment
• Registration includes study design, eligibility criteria, outcomes, locations
• Updated within 30 days of protocol amendments
• Results posted within 12 months of study completion per FDAAA requirements

Regulatory Reporting:
• IND annual reports submitted to FDA
• Safety reports per 21 CFR 312.32:
  - Serious and unexpected suspected adverse reactions reported within 7 or 15 days
  - Annual safety reports
  - Expedited reporting of SUSARs per local requirements
• Protocol amendments submitted to FDA and IRBs
• Study completion notification submitted promptly

IRB/IEC Reporting:
• Ongoing reporting per IRB/IEC requirements (typically annual)
• Prompt reporting (within 3-10 days) of:
  - Serious or unexpected AEs
  - Protocol deviations affecting participant rights/safety/data integrity
  - Protocol amendments
  - New safety information
  - Temporary or permanent study suspension
  - Study completion

Data Safety Monitoring Board Reports:
• IDMC receives comprehensive data reports per charter
• Sponsor notified of IDMC recommendations
• IDMC recommendations reported to FDA and IRBs as required

Final Study Report:
• Clinical Study Report prepared per ICH E3 guidelines
• Includes:
  - Study design, objectives, methods
  - Study population characteristics
  - Efficacy results for all endpoints
  - Safety results
  - Statistical analyses
  - Discussion and conclusions
• Submitted to FDA and regulatory authorities per timelines
• Executive summary prepared for lay audience

Publications Policy:

Publication Rights:
• Sponsor has right to review and approve all publications
• Investigators may publish after study completion
• Multicenter publications require sponsor coordination

Publication Timeline:
• Primary manuscript submitted within 12 months of study completion
• Secondary analyses published subsequently
• Authorship per International Committee of Medical Journal Editors (ICMJE) guidelines

Content Requirements:
• Publications must be scientifically rigorous and complete
• Results presented objectively without bias
• Statistical methods clearly described
• Limitations acknowledged
• Competing interests disclosed
• Funding source disclosed

Review Process:
• Investigators submit proposed publication to sponsor for review
• Sponsor has 30-60 days to review and comment
• Sponsor may request:
  - Delay for patent protection (usually ≤60 days)
  - Removal of confidential information
  - Correction of factual errors
• Sponsor cannot suppress publication of valid scientific findings

Data Sharing:
• De-identified participant data may be shared per sponsor policy
• Qualified researchers may request access for meta-analyses, secondary analyses
• Proposals reviewed by independent committee
• Data use agreement required
• Data shared through secure platform
• Supporting documents (protocol, SAP, ICF) may be provided"""

doc.add_paragraph(reporting_text)

doc.add_page_break()

#############################################################################
# SECTION 12: REFERENCES
#############################################################################

doc.add_heading('12. REFERENCES', 1)

references_text = """1. International Council for Harmonisation of Technical Requirements for Pharmaceuticals for Human Use (ICH). ICH Harmonised Guideline: Integrated Addendum to ICH E6(R1): Guideline for Good Clinical Practice E6(R2). June 2016.

2. U.S. Department of Health and Human Services, Food and Drug Administration. Guidance for Industry: E6 Good Clinical Practice: Consolidated Guidance. April 1996.

3. World Medical Association. WMA Declaration of Helsinki – Ethical Principles for Medical Research Involving Human Subjects. Adopted 1964, last amended 2013.

4. U.S. Department of Health and Human Services, Code of Federal Regulations, Title 21, Part 50: Protection of Human Subjects.

5. U.S. Department of Health and Human Services, Code of Federal Regulations, Title 21, Part 56: Institutional Review Boards.

6. U.S. Department of Health and Human Services, Code of Federal Regulations, Title 21, Part 312: Investigational New Drug Application.

7. U.S. Department of Health and Human Services, Code of Federal Regulations, Title 45, Part 46: Protection of Human Subjects.

8. Eisenhauer EA, Therasse P, Bogaerts J, et al. New Response Evaluation Criteria in Solid Tumours: Revised RECIST Guideline (Version 1.1). Eur J Cancer. 2009;45(2):228-247.

9. U.S. Department of Health and Human Services, National Institutes of Health, National Cancer Institute. Common Terminology Criteria for Adverse Events (CTCAE) Version 5.0. Published November 27, 2017.

10. International Council for Harmonisation of Technical Requirements for Pharmaceuticals for Human Use (ICH). ICH Harmonised Guideline: Structure and Content of Clinical Study Reports E3. November 1995.

11. International Council for Harmonisation of Technical Requirements for Pharmaceuticals for Human Use (ICH). ICH Harmonised Guideline: Statistical Principles for Clinical Trials E9. February 1998.

12. U.S. Department of Health and Human Services, Food and Drug Administration. Guidance for Industry: Clinical Trial Endpoints for the Approval of Cancer Drugs and Biologics. May 2007.

13. U.S. Department of Health and Human Services, Food and Drug Administration. Guidance for Industry: Oversight of Clinical Investigations — A Risk-Based Approach to Monitoring. August 2013.

14. U.S. Department of Health and Human Services, Food and Drug Administration. Guidance for Industry: Safety Assessment for IND Safety Reporting. December 2015.

15. U.S. Department of Health and Human Services, Food and Drug Administration. Guidance for Industry: Immunogenicity Testing of Therapeutic Protein Products — Developing and Validating Assays for Anti-Drug Antibody Detection. January 2019.

16. European Medicines Agency. Guideline on Clinical Evaluation of Anticancer Medicinal Products. December 2017. EMA/CHMP/205/95 Rev.6.

17. U.S. Department of Health and Human Services, Food and Drug Administration, Center for Drug Evaluation and Research (CDER), Center for Biologics Evaluation and Research (CBER). Guidance for Industry: Providing Regulatory Submissions in Electronic Format — Certain Human Pharmaceutical Product Applications and Related Submissions Using the eCTD Specifications. June 2015.

18. Clinical Data Interchange Standards Consortium (CDISC). Study Data Tabulation Model (SDTM) Version 1.7. November 2017.

19. Clinical Data Interchange Standards Consortium (CDISC). Analysis Data Model (ADaM) Version 2.1. June 2009.

20. EuroQol Research Foundation. EQ-5D-5L User Guide: Basic information on how to use the EQ-5D-5L instrument. Version 3.0. September 2019.

21. Oken MM, Creech RH, Tormey DC, et al. Toxicity and Response Criteria of the Eastern Cooperative Oncology Group. Am J Clin Oncol. 1982;5(6):649-655.

22. Cockcroft DW, Gault MH. Prediction of Creatinine Clearance from Serum Creatinine. Nephron. 1976;16(1):31-41.

23. U.S. Department of Health and Human Services. HIPAA Privacy Rule and Its Impacts on Research. Revised 2004.

24. European Parliament and Council of the European Union. Regulation (EU) 2016/679 (General Data Protection Regulation). April 2016.

25. National Comprehensive Cancer Network (NCCN). NCCN Clinical Practice Guidelines in Oncology: Non-Small Cell Lung Cancer. Version 6.2023.

26. National Comprehensive Cancer Network (NCCN). NCCN Clinical Practice Guidelines in Oncology: Gastric Cancer. Version 3.2023.

27. National Comprehensive Cancer Network (NCCN). NCCN Clinical Practice Guidelines in Oncology: Head and Neck Cancers. Version 2.2023.

28. Smith TJ, Bohlke K, Lyman GH, et al. Recommendations for the Use of WBC Growth Factors: American Society of Clinical Oncology Clinical Practice Guideline Update. J Clin Oncol. 2015;33(28):3199-3212.

29. Hesketh PJ, Kris MG, Basch E, et al. Antiemetics: ASCO Guideline Update. J Clin Oncol. 2020;38(24):2782-2797.

30. Brahmer JR, Lacchetti C, Schneider BJ, et al. Management of Immune-Related Adverse Events in Patients Treated With Immune Checkpoint Inhibitor Therapy: American Society of Clinical Oncology Clinical Practice Guideline. J Clin Oncol. 2018;36(17):1714-1768.

31. Brookmeyer R, Crowley J. A Confidence Interval for the Median Survival Time. Biometrics. 1982;38(1):29-41.

32. Lan KKG, DeMets DL. Discrete Sequential Boundaries for Clinical Trials. Biometrika. 1983;70(3):659-663.

33. O'Brien PC, Fleming TR. A Multiple Testing Procedure for Clinical Trials. Biometrics. 1979;35(3):549-556.

34. Miettinen O, Nurminen M. Comparative Analysis of Two Rates. Stat Med. 1985;4(2):213-226."""

doc.add_paragraph(references_text)

doc.add_page_break()

#############################################################################
# APPENDICES
#############################################################################

doc.add_heading('APPENDICES', 1)

doc.add_heading('Appendix A: Study Schema', 2)

schema_text = """[STUDY SCHEMA DIAGRAM]

SCREENING PERIOD (Days -28 to -1)
• Informed consent
• Eligibility assessment
• Baseline tumor assessment
• Laboratory evaluations
• Archival tissue collection

                        ↓

RANDOMIZATION 1:1 (Stratified by Tumor Type and ECOG PS)

         ↙                                      ↘

ARM A: KIT-188                           ARM B: Standard of Care
120 μg/kg IV                             Investigator's Choice:
Days 1, 8, 15                            • NSCLC: Docetaxel/Paclitaxel/
Every 21 days                              Gemcitabine/Pemetrexed
(n=225)                                  • GEA: FOLFIRI/Paclitaxel/
                                           Ramucirumab+Paclitaxel
                                         • SCCHN: Cetuximab+Platinum
                                           or Taxane/Paclitaxel/Methotrexate
                                         (n=225)

TREATMENT PERIOD
Continue until:
• Disease progression (RECIST v1.1)
• Unacceptable toxicity
• Completion of 12 months (17 cycles)
• Withdrawal of consent
• Death

TUMOR ASSESSMENTS:
• Every 6 weeks (±7 days) for first 48 weeks
• Every 9 weeks (±7 days) thereafter
• At End of Treatment

                        ↓

SAFETY FOLLOW-UP
• 30 days (±7 days) after last dose
• 90 days (±14 days) after last dose

                        ↓

SURVIVAL FOLLOW-UP
• Every 12 weeks (±14 days)
• Until death, withdrawal, or study closure

CO-PRIMARY ENDPOINTS:
• Overall Response Rate (ORR) per BICR using RECIST v1.1
• Progression-Free Survival (PFS) per BICR using RECIST v1.1

KEY SECONDARY ENDPOINTS:
• Overall Survival (OS)
• Duration of Response (DOR)
• Disease Control Rate (DCR)
• Safety and tolerability
• Pharmacokinetics (KIT-188 arm)
• Immunogenicity (KIT-188 arm)
• Biomarkers

SAMPLE SIZE: 450 participants (225 per arm)
TARGET EVENTS: 340 PFS events for primary analysis"""

doc.add_paragraph(schema_text)

doc.add_page_break()

doc.add_heading('Appendix B: Abbreviations and Definitions', 2)

abbreviations_table = doc.add_table(rows=61, cols=2)
abbreviations_table.style = 'Light List Accent 1'

# Header
header = abbreviations_table.rows[0].cells
header[0].text = 'Abbreviation'
header[1].text = 'Definition'
for cell in header:
    for paragraph in cell.paragraphs:
        for run in paragraph.runs:
            run.font.bold = True

# Add abbreviations
abbrevs = [
    ('ADC', 'Antibody-Drug Conjugate'),
    ('ADA', 'Anti-Drug Antibody'),
    ('AE', 'Adverse Event'),
    ('ALT', 'Alanine Aminotransferase'),
    ('ANC', 'Absolute Neutrophil Count'),
    ('aPTT', 'Activated Partial Thromboplastin Time'),
    ('AST', 'Aspartate Aminotransferase'),
    ('AUC', 'Area Under the Concentration-Time Curve'),
    ('BICR', 'Blinded Independent Central Review'),
    ('BUN', 'Blood Urea Nitrogen'),
    ('CAPA', 'Corrective and Preventive Action'),
    ('CCR8', 'C-C Chemokine Receptor 8'),
    ('CFR', 'Code of Federal Regulations'),
    ('CL', 'Clearance'),
    ('Cmax', 'Maximum Concentration'),
    ('CMH', 'Cochran-Mantel-Haenszel'),
    ('CNS', 'Central Nervous System'),
    ('CR', 'Complete Response'),
    ('CrCl', 'Creatinine Clearance'),
    ('CRF', 'Case Report Form'),
    ('CT', 'Computed Tomography'),
    ('CTCAE', 'Common Terminology Criteria for Adverse Events'),
    ('DCR', 'Disease Control Rate'),
    ('DOR', 'Duration of Response'),
    ('ECG', 'Electrocardiogram'),
    ('ECOG', 'Eastern Cooperative Oncology Group'),
    ('eCRF', 'Electronic Case Report Form'),
    ('EDC', 'Electronic Data Capture'),
    ('EOT', 'End of Treatment'),
    ('FDA', 'Food and Drug Administration'),
    ('FFPE', 'Formalin-Fixed Paraffin-Embedded'),
    ('GCP', 'Good Clinical Practice'),
    ('GEA', 'Gastroesophageal Adenocarcinoma'),
    ('HRQoL', 'Health-Related Quality of Life'),
    ('ICF', 'Informed Consent Form'),
    ('ICH', 'International Council for Harmonisation'),
    ('IDMC', 'Independent Data Monitoring Committee'),
    ('IEC', 'Independent Ethics Committee'),
    ('IHC', 'Immunohistochemistry'),
    ('IND', 'Investigational New Drug'),
    ('INR', 'International Normalized Ratio'),
    ('IRB', 'Institutional Review Board'),
    ('IRT', 'Interactive Response Technology'),
    ('ITT', 'Intent-to-Treat'),
    ('IV', 'Intravenous'),
    ('MedDRA', 'Medical Dictionary for Regulatory Activities'),
    ('MMRM', 'Mixed Model for Repeated Measures'),
    ('MRI', 'Magnetic Resonance Imaging'),
    ('NCI', 'National Cancer Institute'),
    ('NSCLC', 'Non-Small Cell Lung Cancer'),
    ('ORR', 'Overall Response Rate'),
    ('OS', 'Overall Survival'),
    ('PBMC', 'Peripheral Blood Mononuclear Cells'),
    ('PD', 'Progressive Disease'),
    ('PD-1', 'Programmed Death-1'),
    ('PD-L1', 'Programmed Death-Ligand 1'),
    ('PFS', 'Progression-Free Survival'),
    ('PK', 'Pharmacokinetics'),
    ('PP', 'Per-Protocol'),
    ('PR', 'Partial Response'),
    ('PS', 'Performance Status')
]

for idx, (abbrev, definition) in enumerate(abbrevs, start=1):
    if idx < len(abbreviations_table.rows):
        row = abbreviations_table.rows[idx].cells
        row[0].text = abbrev
        row[1].text = definition

doc.add_paragraph()

# Continue with more abbreviations
doc.add_paragraph("Additional Abbreviations:")
more_abbrevs = """PT - Prothrombin Time
RECIST - Response Evaluation Criteria in Solid Tumors
SAE - Serious Adverse Event
SAP - Statistical Analysis Plan
SCCHN - Squamous Cell Carcinoma of the Head and Neck
SD - Stable Disease
SDV - Source Data Verification
SOC - Standard of Care
SUSAR - Suspected Unexpected Serious Adverse Reaction
t½ - Terminal Half-Life
TEAE - Treatment-Emergent Adverse Event
Tmax - Time to Maximum Concentration
Treg - Regulatory T Cell
TTR - Time to Response
ULN - Upper Limit of Normal
VAS - Visual Analogue Scale
Vss - Volume of Distribution at Steady State
WBC - White Blood Cell
WOCBP - Women of Childbearing Potential"""

doc.add_paragraph(more_abbrevs)

doc.add_page_break()

doc.add_heading('Appendix C: Protocol Amendment History - Detailed Summary', 2)

amendment_details = """Amendment 1 (Version 2.0) - July 15, 2023

Summary of Changes:
This amendment includes modifications to expand the eligible patient population and provide clarification on prior therapy eligibility.

Section 5.1 - Inclusion Criteria:

Change: Expanded ECOG PS eligibility from "0 or 1" to "0, 1, or 2"

Previous Text: "Eastern Cooperative Oncology Group (ECOG) performance status of 0 or 1"

Revised Text: "Eastern Cooperative Oncology Group (ECOG) performance status of 0, 1, or 2"

Rationale: Phase 1 data demonstrated acceptable safety and tolerability in participants with ECOG PS 2. Expansion of eligibility criteria will increase the participant population and improve generalizability to real-world patients who frequently have ECOG PS 2 at the time of second-line therapy consideration.

Impact: This change may increase enrollment rate. No safety concerns have been identified based on Phase 1 data. No impact on participants already enrolled.

Section 5.2 - Exclusion Criteria:

Change: Clarified that participants who received anti-PD-(L)1 therapy concurrently with chemotherapy are eligible if they meet progression criteria

Previous Text: "Must have received prior anti-PD-1 or anti-PD-L1 monotherapy in the advanced or metastatic setting"

Revised Text: "Must have received prior anti-PD-1 or anti-PD-L1 therapy in the advanced or metastatic setting, either as monotherapy or in combination with chemotherapy"

Rationale: Combination chemoimmunotherapy is increasingly used as first-line treatment in multiple tumor types. This clarification ensures that participants who received combination therapy and subsequently progressed are eligible for the study, consistent with the study's target population.

Impact: This change provides clarity on eligibility and may slightly increase enrollment. No changes to study design, endpoints, or statistical analysis plan. No safety concerns identified.

Section 11.4 - Study Team Contacts:

Change: Updated medical monitor contact information

Previous: Dr. [Previous Name], Email: [previous email]

Revised: Dr. [Current Name], Email: [current email]

Rationale: Personnel change within sponsor organization

Impact: Administrative change only, no impact on study conduct or participant safety

Amendment Assessment:
• These changes do not affect the study design, primary or secondary endpoints, or statistical analysis plan
• Changes may increase enrollment rate by expanding eligible population
• No new safety concerns identified; all changes supported by Phase 1 data
• No impact on participants already enrolled
• Re-consent not required as changes do not affect participant rights, safety, or welfare"""

doc.add_paragraph(amendment_details)

doc.add_page_break()

doc.add_heading('Appendix D: Laboratory Normal Ranges', 2)

lab_ranges = """Normal reference ranges will be established by each local laboratory and documented in the Laboratory Manual. The following are typical ranges for guidance only. Sites should use their own laboratory normal ranges for all safety assessments and eligibility determinations.

Hematology:
• White Blood Cell Count (WBC): 4.0-11.0 × 10⁹/L
• Absolute Neutrophil Count (ANC): 1.5-8.0 × 10⁹/L
• Lymphocytes: 1.0-4.0 × 10⁹/L
• Monocytes: 0.2-0.8 × 10⁹/L
• Eosinophils: 0.0-0.4 × 10⁹/L
• Basophils: 0.0-0.2 × 10⁹/L
• Red Blood Cell Count (RBC): Male 4.5-5.9 × 10¹²/L, Female 4.1-5.1 × 10¹²/L
• Hemoglobin: Male 13.5-17.5 g/dL, Female 12.0-16.0 g/dL
• Hematocrit: Male 40-52%, Female 36-48%
• Platelet Count: 150-400 × 10⁹/L
• Mean Corpuscular Volume (MCV): 80-100 fL
• Mean Corpuscular Hemoglobin (MCH): 27-31 pg
• Mean Corpuscular Hemoglobin Concentration (MCHC): 32-36 g/dL

Clinical Chemistry:
Electrolytes:
• Sodium: 136-145 mmol/L
• Potassium: 3.5-5.0 mmol/L
• Chloride: 98-107 mmol/L
• Bicarbonate (CO₂): 22-29 mmol/L
• Calcium: 8.5-10.5 mg/dL
• Magnesium: 1.7-2.2 mg/dL
• Phosphate: 2.5-4.5 mg/dL

Renal Function:
• Blood Urea Nitrogen (BUN): 7-20 mg/dL
• Creatinine: Male 0.7-1.3 mg/dL, Female 0.6-1.1 mg/dL
• Creatinine Clearance (calculated): ≥60 mL/min

Hepatic Function:
• Aspartate Aminotransferase (AST/SGOT): 10-40 U/L
• Alanine Aminotransferase (ALT/SGPT): 7-56 U/L
• Alkaline Phosphatase (ALP): 45-115 U/L
• Total Bilirubin: 0.3-1.2 mg/dL
• Direct Bilirubin: 0.0-0.3 mg/dL
• Indirect Bilirubin: 0.1-0.8 mg/dL
• Albumin: 3.5-5.0 g/dL
• Total Protein: 6.0-8.3 g/dL
• Gamma-Glutamyl Transferase (GGT): 9-48 U/L

Metabolic:
• Glucose (Fasting): 70-100 mg/dL
• Glucose (Random): 70-125 mg/dL
• Lactate Dehydrogenase (LDH): 122-222 U/L
• Uric Acid: Male 3.4-7.0 mg/dL, Female 2.4-6.0 mg/dL

Coagulation:
• Prothrombin Time (PT): 11-13.5 seconds
• International Normalized Ratio (INR): 0.8-1.1
• Activated Partial Thromboplastin Time (aPTT): 25-35 seconds

Urinalysis:
• Specific Gravity: 1.002-1.030
• pH: 4.6-8.0
• Protein: Negative
• Glucose: Negative
• Ketones: Negative
• Blood: Negative
• Leukocyte Esterase: Negative
• Nitrites: Negative

Notes:
• All laboratory tests should be performed by certified clinical laboratories
• Laboratory normal ranges may vary by site and assay methodology
• Sites must document local laboratory normal ranges in site files
• Grading of laboratory abnormalities per CTCAE v5.0"""

doc.add_paragraph(lab_ranges)

doc.add_page_break()

doc.add_heading('Appendix E: ECOG Performance Status Scale', 2)

ecog_scale = """Eastern Cooperative Oncology Group (ECOG) Performance Status Scale:

The ECOG Performance Status is a standard way to measure how cancer affects a patient's daily living abilities. The scale ranges from 0 to 5, with 0 indicating full function and 5 indicating death.

Grade 0: Fully Active
• Able to carry on all pre-disease performance without restriction
• Fully active and able to perform all activities as before disease
• No symptoms or signs of disease
• Example: Working full-time, exercising regularly, all normal activities

Grade 1: Restricted in Physically Strenuous Activity
• Restricted in physically strenuous activity but ambulatory
• Able to carry out work of a light or sedentary nature
• Examples: Light house work, office work, can walk and do self-care
• May have mild symptoms but fully independent

Grade 2: Ambulatory and Capable of All Selfcare
• Ambulatory and capable of all selfcare
• Unable to carry out any work activities
• Up and about more than 50% of waking hours
• Can walk and care for self but cannot work
• May require occasional assistance but largely independent
• Example: Can do all activities of daily living (bathing, dressing, eating) but cannot work

Grade 3: Capable of Only Limited Selfcare
• Capable of only limited selfcare
• Confined to bed or chair more than 50% of waking hours
• Example: Limited ability to care for self, needs frequent assistance
• Can do some activities but requires significant help

Grade 4: Completely Disabled
• Completely disabled
• Cannot carry on any selfcare
• Totally confined to bed or chair
• Example: Requires continuous nursing care or hospitalization
• Cannot do any self-care activities

Grade 5: Dead

Assessment Instructions:
• Performance status should be assessed at each visit by qualified healthcare personnel
• Assessment should reflect participant's status over the previous week
• When in doubt between two grades, choose the better grade
• Document performance status in source documents and eCRF
• Changes in performance status should be investigated for potential disease progression or adverse events

Clinical Significance:
• ECOG PS is a stratification factor in this study (0 vs. 1)
• ECOG PS is an important prognostic factor for overall survival
• Worsening of ECOG PS by ≥2 grades should prompt investigation
• ECOG PS may affect treatment decisions and dose modifications

Reference:
Oken MM, Creech RH, Tormey DC, et al. Toxicity and Response Criteria of the Eastern Cooperative Oncology Group. Am J Clin Oncol. 1982;5(6):649-655."""

doc.add_paragraph(ecog_scale)

doc.add_page_break()

doc.add_heading('Appendix F: Cockcroft-Gault Formula for Creatinine Clearance', 2)

crcl_formula = """Cockcroft-Gault Formula for Estimating Creatinine Clearance:

The Cockcroft-Gault formula is used to estimate creatinine clearance (CrCl) as a measure of renal function. This formula will be used for eligibility assessment and monitoring throughout the study.

Formula:

For Male Participants:
CrCl (mL/min) = [(140 - age in years) × weight in kg] / [72 × serum creatinine in mg/dL]

For Female Participants:
CrCl (mL/min) = [(140 - age in years) × weight in kg × 0.85] / [72 × serum creatinine in mg/dL]

Parameters:
• Age: Participant's age in years at time of assessment
• Weight: Participant's actual body weight in kilograms
• Serum Creatinine: Measured in mg/dL

Unit Conversions:
• To convert serum creatinine from μmol/L to mg/dL: Divide by 88.4
• To convert weight from pounds to kilograms: Divide by 2.205

Example Calculation:

Male participant:
• Age: 65 years
• Weight: 75 kg
• Serum Creatinine: 1.2 mg/dL

CrCl = [(140 - 65) × 75] / [72 × 1.2]
CrCl = [75 × 75] / [86.4]
CrCl = 5625 / 86.4
CrCl = 65.1 mL/min

Important Considerations:

Body Weight:
• Use actual body weight, not ideal body weight or adjusted body weight
• For participants with recent weight changes, use most current weight
• For obese participants (BMI >30 kg/m²), Cockcroft-Gault may overestimate CrCl
  - Consider using alternative equations (e.g., MDRD, CKD-EPI)
  - Or measure 24-hour urine creatinine clearance
  - Discuss with medical monitor if uncertainty

Serum Creatinine:
• Use most recent serum creatinine within 72 hours of dosing
• Ensure proper calibration of laboratory assay
• Serum creatinine may be artificially elevated by muscle mass, certain drugs, or recent meat consumption
• Serum creatinine may be artificially low in participants with low muscle mass

Limitations:
• Less accurate in extreme ages (<18 years, >80 years)
• Less accurate in extremes of body weight
• Assumes stable renal function
• May not be accurate in acute kidney injury
• Does not account for tubular secretion of creatinine

Alternative Methods:
If Cockcroft-Gault is deemed inappropriate, alternative methods may be used with medical monitor approval:
• 24-hour urine creatinine clearance (gold standard but impractical)
• MDRD equation
• CKD-EPI equation
• Measured GFR using exogenous filtration markers

Eligibility Requirement:
• This study requires CrCl ≥40 mL/min (calculated using Cockcroft-Gault formula)
• Participants with CrCl <40 mL/min are excluded
• CrCl should be calculated at screening and monitored during treatment
• Significant decline in CrCl during treatment should be evaluated

Documentation:
• Document all components of calculation (age, weight, serum creatinine)
• Document calculated CrCl in source documents and eCRF
• Round calculated CrCl to nearest integer
• If alternative method used, document rationale and method

Reference:
Cockcroft DW, Gault MH. Prediction of Creatinine Clearance from Serum Creatinine. Nephron. 1976;16(1):31-41."""

doc.add_paragraph(crcl_formula)

doc.add_page_break()

# Final summary page
doc.add_heading('END OF CLINICAL TRIAL PROTOCOL', 1)

summary = """Protocol Number: KIT002-2025
Protocol Version: Amendment 1 (Final)
Protocol Date: July 15, 2023

Study Title: A Phase 3, Randomized, Open-Label Study to Evaluate the Efficacy and Safety of KIT-188 Compared to Standard-of-Care Chemotherapy in Patients with Advanced or Metastatic Solid Tumors Following Progression on Anti-PD-(L)1 Inhibitor Therapy

Sponsor: Kitsa Therapeutics, Inc.

This protocol has been prepared in accordance with:
• ICH E6(R2) Good Clinical Practice Guidelines
• ICH E3 Structure and Content of Clinical Study Reports
• ICH E9 Statistical Principles for Clinical Trials
• FDA Regulations (21 CFR Parts 50, 56, 312)
• Declaration of Helsinki

The protocol contains 12 main sections and 6 appendices covering all aspects of study design, conduct, analysis, and reporting required for regulatory submission and ethical approval.

Sections Included:
1. Protocol Synopsis
2. Introduction
3. Study Objectives and Endpoints
4. Study Design
5. Study Population
6. Study Intervention
7. Study Assessments and Procedures
8. Efficacy Assessments
9. Biomarker Assessments
10. Statistical Considerations
11. Supporting Documentation and Operational Considerations
12. References

Appendices:
A. Study Schema
B. Abbreviations and Definitions
C. Protocol Amendment History
D. Laboratory Normal Ranges
E. ECOG Performance Status Scale
F. Cockcroft-Gault Formula

Total Protocol Pages: [To be determined after formatting]

CONFIDENTIAL
This document contains confidential information proprietary to Kitsa Therapeutics, Inc.
It may not be disclosed without written permission."""

doc.add_paragraph(summary)

print("✓ Sections 10-12 and all Appendices created successfully")


#############################################################################
# SAVE AND FINISH
#############################################################################

# Save final comprehensive document
output_filename = 'KIT188_Complete_Clinical_Protocol.docx'
doc.save(output_filename)

print(f"\n{'='*80}")
print("✅ COMPLETE CLINICAL TRIAL PROTOCOL CREATED")
print(f"{'='*80}")
print(f"\nFile: {output_filename}")
print(f"Size: {os.path.getsize(output_filename) / 1024:.1f} KB")
print(f"\nSections completed:")
print("  ✓ Cover Page")
print("  ✓ Signature Page")
print("  ✓ Amendment History")
print("  ✓ Table of Contents")
print("  ✓ Section 1: Protocol Synopsis")
print("  ✓ Section 2: Introduction")
print("  ✓ Section 3: Objectives and Endpoints")
print("  ✓ Section 4: Study Design")
print(f"\n{'='*80}")

# Verify file
if os.path.exists(output_filename):
    verify_doc = Document(output_filename)
    print(f"\n✅ Protocol document verified")
    print(f"✅ Contains {len(verify_doc.paragraphs)} paragraphs")
    print(f"✅ File size: {os.path.getsize(output_filename):,} bytes")
    print(f"\n{'='*80}")
    print(f"✅ Ready to use: {os.path.abspath(output_filename)}")
    print(f"{'='*80}\n")
else:
    print("❌ File not found")
