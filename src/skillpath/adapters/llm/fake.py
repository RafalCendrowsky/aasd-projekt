import asyncio
import inspect
import json
import re
from collections.abc import Callable
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from skillpath.domain.errors import LLMUnavailableError
from skillpath.ports.llm import LLMRequest

ResponseValue = str | dict[str, Any] | list[Any] | Callable[[LLMRequest], Any]

ACTION_MARKERS = {
    "intake coordinator": "intake",
    "interest analyst": "interest",
    "competency analyst": "competency",
    "recommendation planner": "recommendation",
    "conversational assistant": "reply",
}


class FakeLLM(BaseChatModel):
    """Deterministic offline LangChain chat model used for tests and local demos."""

    responses: dict[str, Any] = Field(default_factory=dict)
    fail_actions: set[str] = Field(default_factory=set)
    handler: Any = None
    calls: list[LLMRequest] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "skillpath-fake"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return asyncio.run(
            self._agenerate(
                messages,
                stop=stop,
                run_manager=run_manager,
                **kwargs,
            )
        )

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        request = _request_from_messages(messages, kwargs)
        self.calls.append(request)
        base_action = request.action.split(".")[0]

        if request.action in self.fail_actions or base_action in self.fail_actions:
            raise LLMUnavailableError(f"Fake failure for action {base_action}")

        if self.handler is not None:
            text = await self.handler(request)
        else:
            configured = self.responses.get(request.action)
            if configured is None:
                configured = self.responses.get(base_action)
            if configured is not None:
                text = await self._render(configured, request)
            else:
                text = self._default_response(base_action, request)

        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])

    async def aclose(self) -> None:
        return None

    async def complete(self, request: LLMRequest) -> str:
        """Compatibility shim for older callers and fallback tests."""

        result = await self.ainvoke(
            [
                SystemMessage(content=request.system_prompt),
                _human(request.user_prompt, request.action),
            ],
            temperature=request.temperature,
        )
        return _message_text(result)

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
        if action == "reply":
            return json.dumps(
                {"reply": context.get("fallbackReply", "Please continue.")}
            )
        return json.dumps({"status": "COMPLETED"})


def _human(content: str, action: str) -> BaseMessage:
    from langchain_core.messages import HumanMessage

    return HumanMessage(
        content=content,
        additional_kwargs={"action": action},
    )


def _request_from_messages(
    messages: list[BaseMessage], kwargs: dict[str, Any]
) -> LLMRequest:
    temperature = kwargs.get("temperature")
    if temperature is None:
        temperature = 0.2
    return LLMRequest(
        action=_action_from_messages(messages),
        system_prompt=_system_text(messages),
        user_prompt=_user_text(messages),
        temperature=float(temperature),
    )


def _action_from_messages(messages: list[BaseMessage]) -> str:
    for message in reversed(messages):
        action = message.additional_kwargs.get("action")
        if isinstance(action, str) and action:
            return action
    system_text = "\n".join(
        _message_text(message)
        for message in messages
        if isinstance(message, SystemMessage)
    ).lower()
    for marker, action in ACTION_MARKERS.items():
        if marker in system_text:
            return action
    return "unknown"


def _system_text(messages: list[BaseMessage]) -> str:
    return "\n".join(
        _message_text(message)
        for message in messages
        if isinstance(message, SystemMessage)
    )


def _user_text(messages: list[BaseMessage]) -> str:
    for message in reversed(messages):
        if not isinstance(message, SystemMessage):
            return _message_text(message)
    return ""


def _message_text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    return ""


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
            f"support format is {support_format.lower().replace('_', ' ')}."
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

    profile_updates: dict[str, Any] = {}
    skills = []
    skill_names = {
        "python": "Python",
        "sql": "SQL",
        "java": "Java",
        "javascript": "JavaScript",
        "typescript": "TypeScript",
        "c++": "C++",
        "c#": "C#",
    }
    for level, skill in re.findall(
        r"\b(beginner|intermediate|advanced|expert)?\s*"
        r"(python|sql|java|javascript|typescript|c\+\+|c#)\b",
        lowered,
    ):
        skills.append(
            {
                "name": skill_names[skill],
                "level": level if level else None,
                "evidence": "SELF_DECLARED",
            }
        )
    if skills:
        profile_updates["declaredSkills"] = skills

    interest = re.search(
        r"\b(?:interested in|enjoy|like)\s+([^.;!?]+)", message, re.IGNORECASE
    )
    if interest:
        interest_text = re.split(
            r"\s+(?:and|but)\s+|,", interest.group(1), maxsplit=1, flags=re.IGNORECASE
        )[0].strip()
        if interest_text:
            profile_updates["interests"] = [interest_text]
    if profile_updates:
        result["profileUpdates"] = profile_updates

    stage = str(context.get("stage") or "")
    exploration = any(marker in lowered for marker in ("explore", "find possible"))
    if stage != "AWAITING_FORMAT" and "not sure" in lowered:
        exploration = True
    if exploration:
        result["goalKnown"] = False

    candidates = [str(item) for item in context.get("candidateDirections", [])]
    selection_cues = ("choose", "select", "pick", "go with", "prefer")
    if stage == "AWAITING_DIRECTION" and not exploration:
        for index, ordinal in enumerate(("first", "second", "third", "fourth")):
            if index < len(candidates) and re.search(rf"\b{ordinal}\b", lowered):
                result["selectedDirection"] = candidates[index]
                result["goalKnown"] = True
                break
    for candidate in candidates:
        if candidate.lower() in lowered and (
            stage == "AWAITING_DIRECTION"
            or any(cue in lowered for cue in selection_cues)
        ):
            result["selectedDirection"] = candidate
            result["goalKnown"] = True
            break

    if result["selectedDirection"] is None and not exploration:
        direction_match = re.search(
            r"\b(?:goal\s*(?:is|:)|target\s*(?:is|:)|focus on|become|prefer|"
            r"pursue|work as|work in)\s+(?:an?\s+|the\s+)?([a-z][\w /+.#-]{2,60})",
            message,
            re.IGNORECASE,
        )
        if direction_match:
            direction = re.split(
                r"\s+(?:and|but)\s+|[,;.!?]",
                direction_match.group(1),
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].strip()
            if direction:
                result["goalKnown"] = True
                result["targetDirection"] = direction

    if result["goalKnown"] is None and "already know" in lowered:
        result["goalKnown"] = True

    formats = {
        "study plan": "STUDY_PLAN",
        "roadmap": "ROADMAP",
        "material list": "MATERIAL_LIST",
        "course recommendation": "COURSE_RECOMMENDATION",
    }
    explicit_formats = {
        support_format
        for phrase, support_format in formats.items()
        if phrase in lowered
    }
    if len(explicit_formats) == 1:
        result["supportFormat"] = explicit_formats.pop()
    elif not explicit_formats and not re.search(
        r"\b(?:not|don't|do not|never|avoid|dislike|unsure|not sure)\b", lowered
    ):
        preference_markers = {
            "ROADMAP": (
                "hands-on",
                "hands on",
                "learn by doing",
                "building projects",
                "project-based",
                "practical projects",
                "milestones",
            ),
            "STUDY_PLAN": (
                "structured",
                "weekly",
                "daily",
                "schedule",
                "step-by-step",
                "step by step",
                "regular steps",
            ),
            "MATERIAL_LIST": (
                "reading",
                "read documents",
                "documentation",
                "resources",
                "self-paced",
                "self paced",
                "independently",
            ),
            "COURSE_RECOMMENDATION": (
                "guided",
                "instructor",
                "lessons",
                "video lessons",
                "being taught",
                "class",
            ),
        }
        preferred_formats = {
            support_format
            for support_format, markers in preference_markers.items()
            if any(
                re.search(rf"(?<!\w){re.escape(marker)}(?!\w)", lowered)
                for marker in markers
            )
        }
        if len(preferred_formats) == 1:
            result["supportFormat"] = preferred_formats.pop()

    if result["targetDirection"] and re.match(
        r"(?:learning|to learn|hands?[- ]on|guided|independent|self-paced|"
        r"structured|reading|practical projects|courses?)\b",
        result["targetDirection"],
        re.IGNORECASE,
    ):
        result["targetDirection"] = None
        result["goalKnown"] = None

    return result
