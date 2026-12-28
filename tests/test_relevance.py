from uuid import uuid4

import pytest

from services.api.discovery import Unavailable
from services.api.discovery_search import Preferences, rank
from services.api.discovery_worker import normalize
from services.api.matching import Reference, VerifiedFact


def test_offline_board():
    raw = b'{"jobs":[{"id":42,"title":"Intern","content":"<b>SQL</b>","absolute_url":"https://fixtures.invalid/42"}]}'
    result = normalize(raw)
    assert b"gh-fixture-42" in result.body and b"<b>" not in result.body
    with pytest.raises(Unavailable):
        normalize(raw.replace(b"fixtures.invalid", b"unexpected.invalid"))


def test_rank():
    fact = VerifiedFact(
        category="technical_skills",
        value="Python",
        evidence=Reference(block_id=uuid4(), start=0, end=6),
    )
    rows = [
        {"id": "b", "payload": {"required": ["SQL"]}},
        {"id": "a", "payload": {"required": ["Python"], "mode": "remote"}},
    ]
    prefs = Preferences(mode="remote")
    output = rank(rows, [fact], [], prefs)
    assert output == rank(rows[::-1], [fact], [], prefs)
    assert output[0]["id"] == "a" and output[0]["score"] == 100
    assert output[1]["score"] == 0
    assert rank(rows, [], [], prefs)[0]["score"] < 100
    assert (
        rank(
            [{"id": "x", "payload": {"required": ["invented-unsupported"]}}],
            [],
            [],
            prefs,
        )[0]["score"]
        is None
    )
