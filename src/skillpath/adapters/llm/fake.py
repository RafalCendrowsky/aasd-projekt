import inspect
import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

from skillpath.domain.errors import LLMUnavailableError
from skillpath.ports.llm import LLMRequest

ResponseValue = str | dict[str, Any] | list[Any] | Callable[[LLMRequest], Any]


class FakeLLM:
    """Deterministic offline LLM used for tests and local demos."""

    def __init__(
        self,
        responses: dict[str, ResponseValue] | None = None,
        *,
        fail_actions: set[str] | None = None,
        handler: Callable[[LLMRequest], Awaitable[str]] | None = None,
    ) -> None:
        self.responses = responses or {}
        self.fail_actions = fail_actions or set()
        self.handler = handler
        self.calls: list[LLMRequest] = []

    async def complete(self, request: LLMRequest) -> str:
        self.calls.append(request)
        base_action = request.action.split(".")[0]

        if request.action in self.fail_actions or base_action in self.fail_actions:
            raise LLMUnavailableError(f"Fake failure for action {base_action}")

        if self.handler is not None:
            return await self.handler(request)

        configured = self.responses.get(request.action)
        if configured is None:
            configured = self.responses.get(base_action)
        if configured is not None:
            return await self._render(configured, request)

        return self._default_response(base_action, request)

    async def aclose(self) -> None:
        return None

    async def _render(self, value: ResponseValue, request: LLMRequest) -> str:
        if callable(value):
            result = value(request)
            if inspect.isawaitable(result):
                result = await result
            return await self._render(result, request)
        if isinstance(value, str):
            return value
        return json.dumps(value)

    def _default_response(self, action: str, request: LLMRequest) -> str:
        context = _context_from_prompt(request.user_prompt)
        if action == "interest":
            return json.dumps(_default_interest(context))
        if action == "competency":
            return json.dumps(_default_competency(context))
        if action == "recommendation":
            return json.dumps(_default_recommendation(context))
        if action == "intake":
            return json.dumps(_default_intake(context))
        return json.dumps({"status": "COMPLETED"})


def _context_from_prompt(prompt: str) -> dict[str, Any]:
    start = prompt.find("{")
    end = prompt.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        value = json.loads(prompt[start : end + 1])
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _default_interest(context: dict[str, Any]) -> dict[str, Any]:
    interests = [str(item) for item in context.get("interests", [])]
    target = context.get("targetDirection")
    primary = interests[0] if interests else "software development"
    if target:
        candidates = [
            {
                "name": target,
                "explanation": (
                    f"The stated target matches the profile interest in {primary}."
                ),
                "confidence": 0.9,
            },
            {
                "name": f"Senior {target}",
                "explanation": "A longer-term variant of the stated target.",
                "confidence": 0.65,
            },
        ]
    else:
        candidates = [
            {
                "name": "Backend engineering",
                "explanation": (
                    "Combines the declared technical skills with an interest in "
                    f"{primary}."
                ),
                "confidence": 0.86,
            },
            {
                "name": "Data engineering",
                "explanation": (
                    "Uses analytical strengths and can build on existing data-oriented "
                    "experience."
                ),
                "confidence": 0.74,
            },
            {
                "name": "Technical product management",
                "explanation": (
                    "Leverages domain experience and communication strengths while "
                    "moving closer to product decisions."
                ),
                "confidence": 0.62,
            },
        ]
    return {
        "status": "COMPLETED",
        "candidateDirections": candidates,
        "explanations": [
            "Directions combine current skills, stated interests and practical "
            "constraints."
        ],
        "missingFields": [],
    }


def _normalise_skills(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    skills: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, str):
            skills.append(
                {
                    "name": item,
                    "level": None,
                    "evidence": "SELF_DECLARED",
                    "transferableTo": [],
                }
            )
        elif isinstance(item, dict) and item.get("name"):
            skills.append(
                {
                    "name": str(item["name"]),
                    "level": item.get("level"),
                    "evidence": item.get("evidence", "SELF_DECLARED"),
                    "transferableTo": item.get("transferableTo", []),
                }
            )
    return skills


def _default_competency(context: dict[str, Any]) -> dict[str, Any]:
    declared = _normalise_skills(context.get("declaredSkills"))
    work = context.get("workExperience") or {}
    has_experience = bool(
        work.get("description") or work.get("roles") or work.get("industry")
    )
    include_gaps = bool(context.get("includeGaps"))
    target = context.get("targetDirection")
    target_competencies = [
        str(item) for item in context.get("targetCompetencies", []) if str(item).strip()
    ]

    missing_fields: list[str] = []
    if not declared and not has_experience:
        missing_fields.append("declaredSkills")
    if include_gaps and not target and not target_competencies:
        missing_fields.append("targetDirection")
    if missing_fields:
        return {
            "status": "INCOMPLETE",
            "declaredSkills": declared,
            "transferableSkills": [],
            "potentialGaps": [],
            "evidenceLevel": "SELF_DECLARED",
            "missingFields": missing_fields,
        }

    transferable = [
        {
            "name": skill["name"],
            "level": skill["level"],
            "evidence": "INFERRED",
            "transferableTo": [target or "adjacent technical roles"],
        }
        for skill in declared[:3]
    ]
    gaps: list[dict[str, Any]] = []
    if include_gaps:
        required = target_competencies or [f"Advanced {target} practices"]
        for skill in required:
            gaps.append(
                {
                    "skill": skill,
                    "requiredLevel": "advanced",
                    "currentLevel": None,
                    "recommendedAction": (
                        f"Practise {skill} through a focused project and a structured "
                        "learning plan."
                    ),
                }
            )
    return {
        "status": "COMPLETED",
        "declaredSkills": declared,
        "transferableSkills": transferable,
        "potentialGaps": gaps,
        "evidenceLevel": "SELF_DECLARED",
        "missingFields": [],
    }


def _default_recommendation(context: dict[str, Any]) -> dict[str, Any]:
    direction = str(context.get("selectedDirection") or "the selected direction")
    competency = context.get("competencyReport") or {}
    gaps = [str(gap.get("skill")) for gap in competency.get("potentialGaps", [])]
    support_format = str(context.get("supportFormat") or "ROADMAP")

    steps: list[dict[str, Any]] = []
    if gaps:
        steps.append(
            {
                "order": 1,
                "title": "Close the highest-priority gaps",
                "description": (
                    "Work through the identified gaps with focused practice: "
                    + ", ".join(gaps)
                    + "."
                ),
                "skills": gaps,
                "estimatedEffort": "3-4 weeks",
            }
        )
    steps.extend(
        [
            {
                "order": len(steps) + 1,
                "title": "Build a portfolio project",
                "description": (
                    f"Build a small but complete project that demonstrates "
                    f"{direction} skills end to end."
                ),
                "skills": gaps[:2] or ["system design", "implementation"],
                "estimatedEffort": "2-3 weeks",
            },
            {
                "order": len(steps) + 2,
                "title": "Practise interview-level scenarios",
                "description": (
                    "Work through realistic exercises, explain trade-offs and collect "
                    "feedback on weak areas."
                ),
                "skills": ["communication", "problem solving"],
                "estimatedEffort": "1-2 weeks",
            },
            {
                "order": len(steps) + 3,
                "title": "Review progress and adjust the plan",
                "description": (
                    "Compare outcomes with the target role requirements and update the "
                    "plan based on remaining gaps."
                ),
                "skills": ["reflection", "planning"],
                "estimatedEffort": "ongoing",
            },
        ]
    )
    return {
        "status": "COMPLETED",
        "roadmap": steps,
        "rationale": (
            f"The plan supports the confirmed direction '{direction}', builds on "
            "existing strengths and addresses the identified gaps first. The requested "
            f"support format is {support_format.lower()}."
        ),
        "missingFields": [],
        "sources": [
            {
                "title": "Official technology documentation",
                "url": None,
                "verified": False,
            }
        ],
    }


def _default_intake(context: dict[str, Any]) -> dict[str, Any]:
    message = str(context.get("message") or "")
    lowered = message.lower()
    result: dict[str, Any] = {
        "goalKnown": None,
        "targetDirection": None,
        "selectedDirection": None,
        "supportFormat": None,
        "profileUpdates": {},
        "confidence": 0.9,
    }

    if "explore" in lowered or "not sure" in lowered or "find possible" in lowered:
        result["goalKnown"] = False
        return result

    marker = re.search(r"goal\s*:\s*([a-zA-Z][\w /\-]{2,60})", message, re.IGNORECASE)
    if marker:
        result["goalKnown"] = True
        result["targetDirection"] = marker.group(1).strip()
        return result

    if "already know" in lowered:
        result["goalKnown"] = True
        return result

    return result
