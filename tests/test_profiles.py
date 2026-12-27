import pytest
from pydantic import ValidationError

from services.api.profiles import ProfilePatch


def test_partial_and_clear():
    assert ProfilePatch.model_validate({"headline": "  Engineer  ", "bio": None}).model_dump(
        exclude_unset=True
    ) == {"headline": "Engineer", "bio": None}
    assert ProfilePatch.model_validate({"full_name": " Ada "}).full_name == "Ada"


@pytest.mark.parametrize("payload", [
    {"full_name": None}, {"full_name": "  "}, {"full_name": "x" * 151},
    {"headline": "x" * 201}, {"bio": "x" * 3001}, {"location": "x" * 151},
    {"country_code": "us"}, {"timezone": "Not/AZone"}, {"experience_level": "admin"},
    {"preferred_work_mode": "any"}, {"github_url": "javascript:alert(1)"},
    {"portfolio_url": "https://user:pass@example.com"}, {"bio": "bad" + chr(0) + "text"},
    {"user_id": "other"}, {"role": "admin"}, {"status": "active"},
    {"email_verified_at": None}, {"password": "ignored"}, {"headline": 1},
])
def test_rejected_fields(payload):
    with pytest.raises(ValidationError):
        ProfilePatch.model_validate(payload)


def test_allowed_values():
    value = ProfilePatch.model_validate({
        "country_code": "US", "timezone": "UTC", "experience_level": "student",
        "preferred_work_mode": "remote", "github_url": "https://github.com/example",
        "bio": "First line\nSecond line",
    })
    assert value.timezone == "UTC"
