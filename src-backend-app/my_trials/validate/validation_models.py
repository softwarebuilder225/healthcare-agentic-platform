"""
validation_models.py

Pydantic models for the document validation pipeline.

These are output_type contracts for pydantic-ai agents — they define the
structured output shape that LLM agents produce.  They are NOT database
tables; they serialize into the existing ``AgentJob.plan`` and
``AgentJob.result`` JSONB columns.

Models
------
ValidationTask          — a single check to run (part of the plan)
ValidationPlan          — planner agent output (list of tasks + questions)
ValidationFinding       — a single issue found by a specialist check
ValidationCheckResult   — specialist check agent output (findings + summary)
ValidationReport        — synthesized report across all checks
"""
from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


# ============================================================================
# Planning models
# ============================================================================

CHECK_TYPES = Literal[
    "structural_completeness",
    "content_quality",
    "regulatory_alignment",
    "internal_consistency",
    "cross_document_consistency",
]


class ValidationTask(BaseModel):
    """A single validation check to run, as determined by the planner."""
    model_config = ConfigDict(extra="forbid")

    check_type: CHECK_TYPES = Field(
        description="Which validation check to run",
    )
    target_data_hub_ids: List[int] = Field(
        description="Data hub record IDs of the document(s) this check applies to",
    )
    focus_sections: Optional[List[str]] = Field(
        default=None,
        description="Specific sections to focus on (None = check all sections)",
    )
    priority: int = Field(
        description="Execution order (1 = first)",
    )
    rationale: str = Field(
        description="Why this check is included in the plan",
    )
    agent_type: str = Field(
        description="Tool ID of the specialist agent to use (e.g., 'validate_structural_completeness')",
    )


class ValidationPlan(BaseModel):
    """Structured plan produced by the validation planner agent."""
    model_config = ConfigDict(extra="forbid")

    validation_tasks: List[ValidationTask] = Field(
        description="Ordered list of validation checks to run",
    )
    questions_for_user: List[str] = Field(
        default_factory=list,
        description=(
            "Critical blocking questions that must be answered before validation "
            "can proceed. Non-empty → job pauses for user input."
        ),
    )
    overall_approach: str = Field(
        description="2–3 sentence summary of the validation strategy",
    )
    planning_notes: str = Field(
        default="",
        description="Observations about the documents or potential focus areas",
    )


# ============================================================================
# Check result models
# ============================================================================

SEVERITY_LEVELS = Literal["critical", "major", "minor", "informational"]


class ValidationFinding(BaseModel):
    """A single issue found by a validation specialist."""
    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(
        description="Sequential ID (e.g., 'SC-1', 'CQ-2', 'RA-3')",
    )
    severity: SEVERITY_LEVELS = Field(
        description="How serious this finding is",
    )
    check_type: str = Field(
        description="Which specialist check found this (e.g., 'structural_completeness')",
    )
    document_title: str = Field(
        description="Title of the document this finding applies to",
    )
    section: Optional[str] = Field(
        default=None,
        description="Which section is affected (may reference two sections for consistency findings)",
    )
    finding: str = Field(
        description="What is wrong — specific, factual, quoting the problematic text where applicable",
    )
    citation: str = Field(
        description="Regulatory reference or standard being violated (e.g., 'ICH E6(R2) §6.4')",
    )
    recommendation: str = Field(
        description="How to fix — actionable and specific, not vague advice",
    )


class ValidationCheckResult(BaseModel):
    """Output of a single specialist validation check."""
    model_config = ConfigDict(extra="forbid")

    check_type: str = Field(
        description="Which check was performed (e.g., 'structural_completeness')",
    )
    findings: List[ValidationFinding] = Field(
        default_factory=list,
        description="List of issues found during this check",
    )
    summary: str = Field(
        description="2–3 sentence overall assessment for this check",
    )


# ============================================================================
# Synthesized report
# ============================================================================

OVERALL_ASSESSMENTS = Literal[
    "Ready for submission",
    "Needs revision",
    "Major gaps — not submission-ready",
]


class ValidationReport(BaseModel):
    """
    Final synthesized validation report across all checks.

    Stored in ``AgentJob.result`` as JSON.
    """
    model_config = ConfigDict(extra="forbid")

    documents_validated: List[str] = Field(
        description="Titles of all documents that were validated",
    )
    total_findings: int = Field(description="Total number of findings across all checks")
    critical_count: int = Field(default=0)
    major_count: int = Field(default=0)
    minor_count: int = Field(default=0)
    informational_count: int = Field(default=0)
    overall_assessment: str = Field(
        description="High-level assessment: Ready for submission / Needs revision / Major gaps",
    )
    findings: List[ValidationFinding] = Field(
        default_factory=list,
        description="All findings sorted by severity (critical → informational)",
    )
    synthesis_notes: str = Field(
        default="",
        description="Notes from the synthesis stage (e.g., deduplicated findings, cross-check observations)",
    )
