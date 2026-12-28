from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from services.api.discovery import (
    Config,
    Limited,
    Synthetic,
    Unavailable,
    possible_duplicate,
)

NOW = datetime.now(UTC)


def adapter():
    return Synthetic(Config(source="synthetic"))


def test_registry():
    with pytest.raises(PermissionError):
        Synthetic(Config(source="network"))
    with pytest.raises(ValidationError):
        Config(source="synthetic", size=100)
    with pytest.raises(ValidationError):
        Config(source="synthetic", url="https://invalid.example")


def test_pages():
    a = adapter()
    p = a.fetch(NOW)
    jobs = p.items + a.fetch(NOW, p.cursor).items
    assert len({j.id for j in jobs}) == 6
    assert all(
        j.synthetic and "[TEST]" in j.title and j.compensation is None for j in jobs
    )
    assert a.fetch(NOW).items == p.items
    with pytest.raises(ValueError):
        a.fetch(NOW, -1)


def test_normalize():
    a = adapter()
    row = {
        "external_id": "x",
        "title": "  Python  Intern ",
        "required": [" SQL", "sql"],
        "location": "New   York",
    }
    j = a.normalize(row, NOW)
    assert (
        j.title == "Python Intern"
        and j.required == ("sql",)
        and j.location == "New York"
    )
    assert j.status == "unknown" and j.company is None
    assert a.normalize(dict(row, expires=NOW), NOW).status == "expired"
    for value in ["private-marker\x00", " " * 3, "x" * 12001]:
        with pytest.raises(ValidationError) as exc:
            a.normalize(dict(row, description=value), NOW)
        assert "private-marker" not in str(exc.value)


def test_duplicates():
    j = adapter().fetch(NOW).items[0]
    assert possible_duplicate(j, j)
    other = j.model_copy(update={"source": "second"})
    assert possible_duplicate(j, other)
    assert not possible_duplicate(j, other.model_copy(update={"application_url": None}))
    assert not possible_duplicate(j, j.model_copy(update={"external_id": "different"}))


def test_limits_and_outage():
    a = adapter()
    for _ in range(30):
        a.fetch(NOW)
    with pytest.raises(Limited):
        a.fetch(NOW)
    assert a.fetch(NOW + timedelta(minutes=1)).remaining == 29
    with patch.object(a, "fetch", side_effect=Unavailable), pytest.raises(Unavailable):
        a.fetch(NOW)
