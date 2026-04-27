import importlib.util
import sys
import types
from pathlib import Path

from common.ctgov.ctgov_render import render_all_chunks


def _load_create_content_hash():
    """
    Load the real helper without importing the full SQLAlchemy model graph.
    ctgov_embed.py imports DB models at module import time; this smoke test only
    needs the hashing helper.
    """
    stubs = {
        "common.ctgov.util_ctgov_reader": types.SimpleNamespace(CTGovDataReader=object),
        "common.llm.util_cohere_embed": types.SimpleNamespace(CohereEmbedder=object),
        "common.sqlalchemy_models.ctgov.ctgov_content": types.SimpleNamespace(
            CtgovContent=object,
            CtgovContentEmbedding=object,
        ),
    }
    previous = {name: sys.modules.get(name) for name in stubs}
    sys.modules.update(stubs)
    try:
        path = Path(__file__).parents[3] / "_common/common/ctgov/ctgov_embed.py"
        spec = importlib.util.spec_from_file_location("_ctgov_embed_hash_only", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.create_content_hash
    finally:
        for name, value in previous.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value


create_content_hash = _load_create_content_hash()


def _canonical_content_and_hash(chunks):
    chunk_hashes = {
        chunk_type: create_content_hash(text)
        for chunk_type, text in chunks.items()
    }
    content_hash = create_content_hash("".join(sorted(chunk_hashes.values())))
    canonical_content = "\n\n".join(
        f"[{chunk_type}]\n{chunks[chunk_type]}"
        for chunk_type in sorted(chunks)
    )
    return canonical_content, content_hash


def test_rendered_chunk_hash_is_stable_and_canonicalized():
    trial_data = {
        "nct_id": "NCT00000001",
        "brief_title": "Example oncology trial",
        "phase": "Phase 3",
        "phase_normalized": "PHASE3",
        "study_type": "Interventional",
        "overall_status": "COMPLETED",
        "conditions": ["Non-Small Cell Lung Cancer"],
        "lead_sponsor": "Example Pharma",
        "sponsor_class": "INDUSTRY",
        "countries": ["United States", "United Kingdom"],
        "completion_year": 2025,
        "enrollment": 240,
        "enrollment_type": "Actual",
        "has_results": False,
        "study_design": [{
            "allocation": "Randomized",
            "intervention_model": "Parallel Assignment",
            "primary_purpose": "TREATMENT",
            "masking": "Double",
        }],
        "interventions": [{
            "intervention_type": "Drug",
            "intervention_name": "Examplemab",
        }],
        "design_outcomes": [{
            "outcome_type": "primary",
            "outcome_measure": "Progression-free survival",
            "outcome_time_frame": "12 months",
        }],
        "criteria": "Inclusion: adults with confirmed disease. Exclusion: prior intolerance.",
    }

    chunks = render_all_chunks(trial_data)

    assert set(chunks) == {
        "design_rationale",
        "endpoints",
        "eligibility",
        "context",
    }

    canonical_content, content_hash = _canonical_content_and_hash(chunks)
    reordered_chunks = dict(reversed(list(chunks.items())))
    reordered_content, reordered_hash = _canonical_content_and_hash(reordered_chunks)

    assert canonical_content == reordered_content
    assert content_hash == reordered_hash
    assert canonical_content.startswith("[context]\n")
    assert content_hash == create_content_hash(
        "".join(sorted(create_content_hash(text) for text in chunks.values()))
    )
