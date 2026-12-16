"""Isolated fake-provider app used only by the browser test suite."""

import json

import skillpath.main as main
from skillpath.adapters.llm.fake import FakeLLM
from skillpath.config import Settings
from skillpath.domain.errors import LLMUnavailableError
from skillpath.ports.llm import LLMRequest


def build_test_llm(settings: Settings) -> FakeLLM:
    llm = FakeLLM()
    failed_users: set[str] = set()

    async def respond(request: LLMRequest) -> str:
        context = json.loads(request.user_prompt.split("CONTEXT:\n", 1)[1])
        user_id = context.get("userId")
        skills = context.get("declaredSkills", [])
        if (
            request.action == "competency"
            and any(skill.get("name") == "failure-once" for skill in skills)
            and user_id not in failed_users
        ):
            failed_users.add(user_id)
            raise LLMUnavailableError("Simulated provider failure")
        response = llm._default_response(request.action.split(".")[0], request)
        if request.action == "recommendation" and any(
            skill.get("name") == "unsafe-link"
            for skill in context["competencyReport"]["declaredSkills"]
        ):
            payload = json.loads(response)
            payload["sources"] = [
                {
                    "title": "Unsafe source",
                    "url": "javascript:alert(1)",
                    "verified": True,
                },
                {
                    "title": "Safe source",
                    "url": "https://example.com",
                    "verified": False,
                },
            ]
            return json.dumps(payload)
        return response

    llm.handler = respond
    return llm


main.build_llm = build_test_llm
app = main.create_app()
