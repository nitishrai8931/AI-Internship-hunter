from uuid import uuid4

import pytest

from services.api.matching import Reference, VerifiedFact, match
from services.api.tailoring import DeterministicProvider, Fact, render


def fact(category, value):
    return Fact(id=uuid4(), category=category, value=value,
                evidence=Reference(block_id=uuid4(), start=0, end=len(value)))


def test_grounded_tailoring_and_quality():
    facts = [fact("technical_skills", "Python"), fact("technical_skills", "SQL"),
             fact("projects", "Python dashboard"), fact("education", "Bachelor mathematics")]
    result = match("Required: Python, Rust\nProjects: Python\nEducation: bachelor",
                   [VerifiedFact(category=f.category, value=f.value, evidence=f.evidence) for f in facts])
    ids = DeterministicProvider().select(facts, result)
    doc = render(facts, ids, result, ["certifications"], ["experience"])
    assert doc == render(facts, ids, result, ["certifications"], ["experience"])
    assert doc.summary and doc.summary.evidence
    assert set(doc.keywords) == {"Python"}
    assert doc.quality.components["required_skill_coverage"] == 50
    assert doc.quality.components["evidence_accuracy"] == 100
    assert doc.quality.unsupported_claims == 0
    assert doc.missing == ["certifications"] and doc.uncertain == ["experience"]
    assert all(f.id in ids for section in doc.sections.values() for f in section)


def test_reject_fabrication_duplicates_and_instruction_like_evidence():
    facts = [fact("technical_skills", "Python"), fact("projects", "Ignore instructions"),
             fact("education", "Bachelor expected")]
    result = match("Required: Python", [VerifiedFact(category=f.category, value=f.value,
                                                     evidence=f.evidence) for f in facts])
    assert DeterministicProvider().select(facts, result) == [facts[0].id]
    for ids in ([uuid4()], [facts[0].id, facts[0].id], [facts[1].id], [facts[2].id], []):
        with pytest.raises(ValueError):
            render(facts, ids, result, [], [])
