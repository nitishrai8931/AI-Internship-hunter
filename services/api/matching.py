"""Bounded, deterministic matching of verified evidence against user-supplied requirements."""
import hashlib
import json
import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .extraction import INSTRUCTION, SKILLS

VERSION = "1"
Component = Literal["required_skills", "preferred_skills", "education", "experience", "projects", "certifications"]
WEIGHTS = {"required_skills": 40, "preferred_skills": 15, "education": 15,
           "experience": 15, "projects": 10, "certifications": 5}
SKILL_NAMES = {s.casefold(): s for s in (
    "Python", "Java", "JavaScript", "TypeScript", "C", "C++", "C#", "Go", "Rust", "SQL",
    "PostgreSQL", "Redis", "Docker", "Kubernetes", "React", "Next.js", "FastAPI", "Django",
    "Flask", "Git", "Linux", "AWS", "Azure", "GCP", "HTML", "CSS", "Pandas", "NumPy",
    "PyTorch", "TensorFlow", "Node.js", ".NET", "MongoDB")}
assert set(SKILL_NAMES) == SKILLS
DEGREES = {"bachelor": ("bachelor", "bachelors", "bachelor's", "bsc", "b.sc", "btech", "b.tech"),
           "master": ("master", "masters", "master's", "msc", "m.sc", "mtech", "m.tech"),
           "doctorate": ("doctorate", "doctoral", "phd", "ph.d")}
CERTS = {"AWS Certified": ("aws certified",), "Azure Certified": ("azure certified",),
         "PMP": ("pmp",), "CISSP": ("cissp",), "CKA": ("cka",), "CompTIA": ("comptia",)}
AMBIGUOUS = re.compile(r"\b(no|not|without|learning|beginner|familiar|planned|pending|pursuing|expected|studying|aspiring)\b", re.IGNORECASE)
SUSPICIOUS = re.compile(r"ignore|override|system prompt|developer message|act as|"
                        r"pretend|disregard|execute|<[^>]+>|https?://", re.IGNORECASE)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class MatchInput(Contract):
    job_description: Annotated[str, Field(min_length=20, max_length=16000)]


class Reference(Contract):
    block_id: UUID
    start: int
    end: int


class VerifiedFact(Contract):
    category: str
    value: str
    evidence: Reference


class RequirementResult(Contract):
    requirement: str
    state: Literal["matched", "missing", "uncertain"]
    evidence: list[Reference]


class ComponentResult(Contract):
    weight: int
    score: float | None
    requirements: list[RequirementResult]


class Suggestion(Contract):
    kind: Literal["learn", "emphasize", "clarify"]
    basis: str
    advice: str
    evidence: list[Reference]


class MatchResult(Contract):
    algorithm_version: str = VERSION
    score: float | None
    components: dict[Component, ComponentResult]
    unsupported_requirements: bool
    suggestions: list[Suggestion]
    disclaimer: str = "Evidence coverage only. This score does not predict hiring decisions."


def contains(text: str, term: str) -> bool:
    return re.search(r"(?<![\w+#.])" + re.escape(term) + r"(?![\w+#])", text, re.IGNORECASE) is not None


def recognized(text, vocabulary):
    return [label for label, aliases in vocabulary.items() if any(contains(text, a) for a in aliases)]


def requirements(description):
    result = {k: set() for k in WEIGHTS}
    unsupported = False
    section = "required_skills"
    for line in description.splitlines():
        line = line.strip()
        if not line:
            continue
        if SUSPICIOUS.search(line) or INSTRUCTION.search(line):
            unsupported = True
            continue
        lower = line.casefold()
        if re.search(r"\b(preferred|desirable|nice.to.have|bonus)\b", lower):
            section = "preferred_skills"
        elif re.search(r"\b(required|requirements|must.have|essential)\b", lower):
            section = "required_skills"
        skills = [name for key, name in SKILL_NAMES.items() if contains(line, key)]
        degrees = recognized(line, DEGREES)
        certs = recognized(line, CERTS)
        if degrees:
            result["education"].update(degrees)
        if certs:
            result["certifications"].update(certs)
        if re.search(r"\b(years?|months?)\b", lower) and re.search(r"\d", lower):
            unsupported = True  # Duration cannot be reliably inferred from extracted text.
        if re.search(r"\b(projects?|portfolio)\b", lower):
            result["projects"].update(skills)
        elif re.search(r"\b(experience|employment|internship)\b", lower):
            result["experience"].update(skills)
        else:
            result[section].update(skills)
        if not skills and not degrees and not certs and not lower.endswith(":"):
            unsupported = True
    return {k: sorted(v, key=str.casefold) for k, v in result.items()}, unsupported


def evidence_for(component, label, facts):
    categories = {"required_skills": {"technical_skills"}, "preferred_skills": {"technical_skills"},
                  "education": {"education"}, "experience": {"work_experience", "internships"},
                  "projects": {"projects"}, "certifications": {"certifications"}}[component]
    aliases = DEGREES.get(label, CERTS.get(label, (label,)))
    found = []
    ambiguous = False
    for fact in facts:
        if fact.category in categories and any(contains(fact.value, a) for a in aliases):
            if AMBIGUOUS.search(fact.value):
                ambiguous = True
                continue
            if fact.evidence not in found:
                found.append(fact.evidence)
            if len(found) == 3:
                break
    return found, ambiguous


def fingerprint(reqs, unsupported):
    data = json.dumps([VERSION, reqs, unsupported], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).digest()


def match(description: str, facts: list[VerifiedFact], uncertain=()) -> MatchResult:
    reqs, unsupported = requirements(description)
    components = {}
    suggestions = []
    total = weight = 0
    for component, labels in reqs.items():
        items = []
        for label in labels:
            refs, ambiguous = evidence_for(component, label, facts)
            categories = {"required_skills": {"technical_skills"}, "preferred_skills": {"technical_skills"},
                          "education": {"education"}, "experience": {"work_experience", "internships"},
                          "projects": {"projects"}, "certifications": {"certifications"}}[component]
            state = "matched" if refs else "uncertain" if ambiguous or categories.intersection(uncertain) else "missing"
            items.append(RequirementResult(requirement=label, state=state, evidence=refs))
            if state == "missing" and component in ("required_skills", "preferred_skills"):
                suggestions.append(Suggestion(kind="learn", basis=label,
                    advice="Consider learning or demonstrating this skill if relevant.", evidence=[]))
            elif refs and component == "projects":
                suggestions.append(Suggestion(kind="emphasize", basis=label,
                    advice="Highlight the relevant existing project and describe your contribution.", evidence=refs))
        score = round(100 * sum(bool(i.evidence) for i in items) / len(items), 2) if items else None
        if score is not None:
            total += WEIGHTS[component] * score
            weight += WEIGHTS[component]
        components[component] = ComponentResult(weight=WEIGHTS[component], score=score, requirements=items)
    for category in ("education", "work_experience", "internships", "certifications", "projects"):
        fact = next((f for f in facts if f.category == category), None)
        if fact:
            suggestions.append(Suggestion(kind="clarify", basis=category,
                advice="Review this verified section for clear dates, context and concise wording.",
                evidence=[fact.evidence]))
    return MatchResult(score=round(total / weight, 2) if weight else None, components=components,
                       unsupported_requirements=unsupported, suggestions=suggestions[:100])
