from typing import Any, Protocol
from app.core.config import get_settings

AI_NOTICE = "AI suggestions may be incorrect. Review before applying."


class AIAdapter(Protocol):
    provider_name: str

    def parse_resume(self, *, resume_text: str, existing_skills: list[str]) -> list[dict[str, Any]]:
        ...

    def match_summary(
        self,
        *,
        student_profile: dict[str, Any],
        criteria: dict[str, Any],
        eligibility_result: dict[str, Any],
    ) -> dict[str, Any]:
        ...


class HeuristicAIAdapter:
    """Advisory, evidence-linked parser and match summarizer for offline/pilot use.

    Never infers protected attributes and never modifies application status.
    """

    provider_name = "heuristic-advisory-v1"

    KNOWN_SKILLS = [
        "Python",
        "Java",
        "TypeScript",
        "JavaScript",
        "React",
        "FastAPI",
        "SQL",
        "PostgreSQL",
        "Docker",
        "Kubernetes",
        "Machine Learning",
        "Data Structures",
        "Git",
        "AWS",
    ]

    def parse_resume(self, *, resume_text: str, existing_skills: list[str]) -> list[dict[str, Any]]:
        suggestions: list[dict[str, Any]] = []
        lower_text = (resume_text or "").lower()
        existing_lower = {s.lower() for s in existing_skills}

        for skill in self.KNOWN_SKILLS:
            if skill.lower() in lower_text and skill.lower() not in existing_lower:
                suggestions.append({
                    "field": "skills",
                    "value": skill,
                    "evidence": f"Matched keyword '{skill}' in uploaded resume content",
                    "confidence": 0.84,
                })

        if not suggestions and resume_text.strip():
            suggestions.append({
                "field": "projects",
                "value": {"name": "Extracted Resume Project", "summary": resume_text.strip()[:160], "skills": []},
                "evidence": "Resume text excerpt",
                "confidence": 0.65,
            })

        return suggestions

    def match_summary(
        self,
        *,
        student_profile: dict[str, Any],
        criteria: dict[str, Any],
        eligibility_result: dict[str, Any],
    ) -> dict[str, Any]:
        stu_skills = {str(s).strip().lower(): s for s in (student_profile.get("skills") or [])}
        req_skills = [str(s).strip() for s in (criteria.get("requiredSkills") or [])]

        matched = [s for s in req_skills if s.lower() in stu_skills]
        missing = [s for s in req_skills if s.lower() not in stu_skills]
        projects = student_profile.get("projects") or []

        evidence: list[dict[str, str]] = []
        for s in matched:
            evidence.append({"signal": f"Skill: {s}", "source": "Student profile skills"})
        for p in projects[:2]:
            if isinstance(p, dict) and p.get("name"):
                evidence.append({"signal": f"Project: {p['name']}", "source": "Student profile projects"})

        return {
            "generated": True,
            "modelProvider": self.provider_name,
            "notice": AI_NOTICE,
            "advisorySummary": (
                f"Matched {len(matched)} of {len(req_skills)} required skills; "
                f"deterministic eligibility status is '{eligibility_result.get('status')}'."
            ),
            "supportingEvidence": evidence,
            "missingInformation": missing,
        }


def get_ai_adapter() -> AIAdapter | None:
    settings = get_settings()
    if not settings.ai_enabled:
        return None
    return HeuristicAIAdapter()
