"""Deterministic, evidence-only extraction. Input is untrusted document data."""
import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Category = Literal["technical_skills", "education", "work_experience", "internships",
                   "certifications", "projects"]
CATEGORIES = ("technical_skills", "education", "work_experience", "internships",
              "certifications", "projects")
HEADINGS = {
    "technical skills": "technical_skills", "skills": "technical_skills",
    "education": "education", "work experience": "work_experience",
    "professional experience": "work_experience", "employment": "work_experience",
    "internships": "internships", "certifications": "certifications", "projects": "projects",
}
SKILLS = frozenset(x.casefold() for x in (
    "Python", "Java", "JavaScript", "TypeScript", "C", "C++", "C#", "Go", "Rust",
    "SQL", "PostgreSQL", "Redis", "Docker", "Kubernetes", "React", "Next.js", "FastAPI",
    "Django", "Flask", "Git", "Linux", "AWS", "Azure", "GCP", "HTML", "CSS",
    "Pandas", "NumPy", "PyTorch", "TensorFlow", "Node.js", ".NET", "MongoDB",
))
INSTRUCTION = re.compile(r"\b(ignore|override|system prompt|developer message|execute|"
                         r"curl|wget|password|api key|instructions?)\b|https?://", re.IGNORECASE)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Source(Strict):
    id: UUID
    ordinal: Annotated[int, Field(ge=1, le=2000)]
    content: Annotated[str, Field(min_length=1, max_length=12000)]
    page: Annotated[int, Field(ge=1, le=100)] | None = None
    paragraph: Annotated[int, Field(ge=1, le=100000)] | None = None


class Claim(Strict):
    category: Category
    value: Annotated[str, Field(min_length=1, max_length=300)]
    block_id: UUID
    start: Annotated[int, Field(ge=0, le=11999)]
    end: Annotated[int, Field(ge=1, le=12000)]

    @model_validator(mode="after")
    def span(self):
        if self.end <= self.start or self.end - self.start != len(self.value):
            raise ValueError("Invalid evidence span")
        return self


class Draft(Strict):
    claims: Annotated[list[Claim], Field(max_length=300)]
    uncertain: Annotated[list[Category], Field(max_length=6)]

    @model_validator(mode="after")
    def unique(self):
        if len(set(self.uncertain)) != len(self.uncertain):
            raise ValueError("Duplicate category")
        keys = [(c.category, c.block_id, c.start, c.end) for c in self.claims]
        if len(set(keys)) != len(keys):
            raise ValueError("Duplicate evidence")
        return self

    def grounded(self, sources):
        lookup = {s.id: s.content for s in sources}
        if len(lookup) != len(sources):
            raise ValueError("Duplicate source")
        for claim in self.claims:
            content = lookup.get(claim.block_id)
            if content is None or content[claim.start:claim.end] != claim.value:
                raise ValueError("Unsupported claim")
        return self


def spans(content, split_skills):
    offset = 0
    for line in content.splitlines(keepends=True):
        pattern = r"[^,;|\n]+" if split_skills else r"[^\n]+"
        for match in re.finditer(pattern, line):
            value = match.group().strip()
            value = re.sub(r"^(?:[-*•] |\d+[.)] )", "", value).strip()
            if value:
                start = offset + line.find(value, match.start(), match.end())
                yield value, start, start + len(value)
        offset += len(line)


def extract(sources: list[Source]) -> Draft:
    if len(sources) > 2000 or sum(len(s.content) for s in sources) > 200000:
        raise ValueError("Source limit")
    category = None
    claims = []
    uncertain = set()
    seen = set()
    for source in sorted(sources, key=lambda s: s.ordinal):
        # Heading detection is line-based and accepts a heading on its own line.
        for value, start, end in spans(source.content, False):
            heading = value.rstrip(":").strip().casefold()
            if heading in HEADINGS:
                category = HEADINGS[heading]
                continue
            if heading in {"summary", "references", "interests", "contact", "objective", "publications"}:
                category = None
                continue
            if category is None:
                continue
            pieces = list(spans(value, True)) if category == "technical_skills" else [(value, 0, len(value))]
            for piece, a, b in pieces:
                if (len(piece) > 300 or INSTRUCTION.search(piece)
                        or category == "technical_skills" and piece.casefold() not in SKILLS):
                    uncertain.add(category)
                    continue
                key = (category, source.id, start + a, start + b)
                if key in seen:
                    continue
                if len(claims) >= 300:
                    uncertain.add(category)
                    continue
                seen.add(key)
                claims.append(Claim(category=category, value=piece, block_id=source.id,
                                    start=start + a, end=start + b))
    return Draft(claims=claims, uncertain=[c for c in CATEGORIES if c in uncertain]).grounded(sources)
