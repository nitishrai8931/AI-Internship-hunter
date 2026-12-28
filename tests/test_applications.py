from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from services.api.application_api import Decision, Revision, Snapshot, material
from services.api.matching import Reference
from services.api.tailoring import Fact


def test_no_freeform_qualifications():
    with pytest.raises(ValidationError):
        Revision(seq=1, claim_ids=[uuid4()], skills=["unsupported"])
    with pytest.raises(ValidationError):
        Decision(seq=True)


def test_application_traceability():
    key = uuid4()
    ref = Reference(block_id=uuid4(), start=0, end=6)
    facts = {
        key: Fact(id=key, category="technical_skills", value="Python", evidence=ref)
    }
    snapshot = Snapshot(
        opportunity="practice-python",
        external_id="test",
        employer="Test",
        title="Test",
        requirements=["Python", "Rust"],
        status="practice",
    )
    result = material(facts, [key], snapshot)
    assert result["claims"][0]["evidence"] == ref.model_dump(mode="json")
    assert "Python" in result["supported"] and "Rust" in result["missing"]
    for selection in ([key, key], [uuid4()]):
        with pytest.raises(HTTPException):
            material(facts, selection, snapshot)
