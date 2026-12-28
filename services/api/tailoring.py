"""Deterministic, evidence-only resume tailoring. No model or network access."""
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from .matching import AMBIGUOUS, SKILL_NAMES, SUSPICIOUS, MatchResult, Reference

SECTIONS = ("technical_skills", "education", "internships", "work_experience", "projects", "certifications")
GENERATOR = "1"


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Fact(Contract):
    id: UUID
    category: str
    value: str
    evidence: Reference


class Summary(Contract):
    text: str
    evidence: list[Reference]


class Quality(Contract):
    components: dict[str, float | None]
    unsupported_claims: int
    recommendations: list[str]
    disclaimer: str = "Heuristic review guidance. This is not an ATS score or hiring prediction."


class Document(Contract):
    summary: Summary | None
    sections: dict[str, list[Fact]]
    keywords: list[str]
    missing: list[str]
    uncertain: list[str]
    quality: Quality


class TailoringProvider(Protocol):
    def select(self, facts: list[Fact], result: MatchResult) -> list[UUID]: ...


def usable(fact):
    return (fact.category in SECTIONS and bool(fact.value.strip()) and len(fact.value) <= 300
            and not AMBIGUOUS.search(fact.value) and not SUSPICIOUS.search(fact.value)
            and not any(ord(c) < 32 for c in fact.value))


def references(result):
    return {(r.block_id, r.start, r.end) for c in result.components.values()
            for req in c.requirements for r in req.evidence}


def ref_key(r):
    return r.block_id, r.start, r.end


class DeterministicProvider:
    def select(self, facts, result):
        relevant = references(result)
        valid = [f for f in facts if usable(f)]
        return [f.id for f in sorted(valid, key=lambda f: ref_key(f.evidence) not in relevant)[:100]]


def render(facts: list[Fact], selected: list[UUID], result: MatchResult, missing, uncertain) -> Document:
    lookup = {f.id: f for f in facts}
    if not selected or len(selected) > 100 or len(set(selected)) != len(selected):
        raise ValueError("Invalid selection")
    if any(i not in lookup or not usable(lookup[i]) for i in selected):
        raise ValueError("Unsupported claim")
    chosen = [lookup[i] for i in selected]
    sections = {s: [f for f in chosen if f.category == s] for s in SECTIONS}
    skills = [f for f in sections["technical_skills"] if f.value.casefold() in SKILL_NAMES][:5]
    summary = (Summary(text="Technical skills include " + ", ".join(f.value for f in skills) + ".",
                       evidence=[f.evidence for f in skills]) if skills else None)
    selected_refs = {ref_key(f.evidence) for f in chosen}
    keywords = []
    counts = {}
    for name, component in result.components.items():
        matches = [r for r in component.requirements if any(ref_key(e) in selected_refs for e in r.evidence)]
        counts[name] = round(100 * len(matches) / len(component.requirements), 2) if component.requirements else None
        keywords.extend(r.requirement for r in matches if name in ("required_skills", "preferred_skills"))
    present = sum(bool(v) for v in sections.values())
    readable = round(100 * sum(len(f.value) <= 160 for f in chosen) / len(chosen), 2)
    components = {
        "job_relevance": result.score if selected_refs == {ref_key(f.evidence) for f in facts}
                         else _relevance(result, selected_refs),
        "required_skill_coverage": counts["required_skills"],
        "keyword_coverage": round(100 * len(set(keywords)) / len({
            r.requirement for k in ("required_skills", "preferred_skills")
            for r in result.components[k].requirements}), 2) if any(
                result.components[k].requirements for k in ("required_skills", "preferred_skills")) else None,
        "completeness": round(100 * present / len(SECTIONS), 2),
        "section_organization": 100.0,  # Fixed, non-empty sections in a stable order.
        "evidence_accuracy": 100.0,
        "readability": readable,
    }
    advice = []
    if counts["required_skills"] is not None and counts["required_skills"] < 100:
        advice.append("Review missing required skills. Add evidence only if you actually have it.")
    if present < len(SECTIONS):
        advice.append("Review empty sections and include relevant verified information when available.")
    if readable < 100:
        advice.append("Review long entries for clarity while preserving their meaning.")
    if result.unsupported_requirements or uncertain:
        advice.append("Review uncertain or unsupported requirements manually.")
    return Document(summary=summary, sections=sections, keywords=list(dict.fromkeys(keywords)),
                    missing=missing, uncertain=uncertain,
                    quality=Quality(components=components, unsupported_claims=0, recommendations=advice))


def _relevance(result, refs):
    total = weight = 0
    for component in result.components.values():
        if component.requirements:
            covered = sum(any(ref_key(e) in refs for e in r.evidence) for r in component.requirements)
            total += component.weight * 100 * covered / len(component.requirements)
            weight += component.weight
    return round(total / weight, 2) if weight else None
