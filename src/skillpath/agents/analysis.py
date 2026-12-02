from typing import ClassVar, Generic, TypeVar

from pydantic import BaseModel

from skillpath.domain.enums import Status
from skillpath.domain.errors import LLMError
from skillpath.ports.llm import LLMPort

from .generation import StructuredChain
from .prompts import load_prompt

ContextT = TypeVar("ContextT", bound=BaseModel)
ReportT = TypeVar("ReportT", bound=BaseModel)


class AnalysisAgent(Generic[ContextT, ReportT]):
    """Base for report-producing agents backed by a LangChain structured chain."""

    name: ClassVar[str]
    prompt_name: ClassVar[str]
    schema: ClassVar[type[ReportT]]
    temperature: ClassVar[float] = 0.2

    def __init__(self, llm: LLMPort) -> None:
        self.llm = llm
        self.system_prompt = load_prompt(self.prompt_name)
        self.chain = StructuredChain(llm)

    async def run(self, context: ContextT) -> ReportT:
        return await self.chain.invoke(
            action=self.name,
            system_prompt=self.system_prompt,
            context=context.model_dump(mode="json", by_alias=True),
            schema=self.schema,
            temperature=self.temperature,
        )

    async def assess(self, context: ContextT) -> ReportT:
        try:
            report = await self.run(context)
        except LLMError as exc:
            return self.failure(context, exc)

        report.profile_version = context.profile_version
        report.conversation_id = context.conversation_id
        return self.postprocess(report, context)

    def failure(self, context: ContextT, exc: LLMError) -> ReportT:
        return self.schema(
            status=Status.FAILED,
            profile_version=context.profile_version,
            conversation_id=context.conversation_id,
            reason=str(exc),
        )

    def postprocess(self, report: ReportT, context: ContextT) -> ReportT:
        return report
