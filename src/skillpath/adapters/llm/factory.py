import logging

from skillpath.config import Settings
from skillpath.ports.llm import LLMPort

from .fake import FakeLLM
from .openai_compatible import OpenAICompatibleLLM, ProviderEntry

logger = logging.getLogger(__name__)


def build_llm(settings: Settings) -> LLMPort:
    if settings.llm_provider == "fake":
        return FakeLLM()

    entries: list[ProviderEntry] = []
    for raw_entry in settings.llm_chain.split(","):
        item = raw_entry.strip()
        if not item:
            continue
        provider, separator, model = item.partition(":")
        if not separator or not model:
            raise ValueError(
                f"Invalid LLM chain entry '{item}'. Expected provider:model."
            )
        provider = provider.strip().lower()
        model = model.strip()
        if provider == "groq":
            base_url = settings.groq_base_url
            api_key = settings.groq_api_key
        elif provider == "openrouter":
            base_url = settings.openrouter_base_url
            api_key = settings.openrouter_api_key
        else:
            raise ValueError(f"Unsupported LLM provider '{provider}'")
        if not api_key:
            logger.warning(
                "Skipping %s/%s because no API key is configured", provider, model
            )
            continue
        entries.append(
            ProviderEntry(
                provider=provider,
                model=model,
                base_url=base_url,
                api_key=api_key,
            )
        )

    if not entries:
        raise ValueError(
            "No usable LLM providers configured. Set GROQ_API_KEY or "
            "OPENROUTER_API_KEY, or use SKILLPATH_LLM_PROVIDER=fake."
        )

    return OpenAICompatibleLLM(
        entries,
        timeout_seconds=settings.llm_timeout_seconds,
        max_concurrency=settings.llm_max_concurrency,
        backoff_seconds=settings.llm_backoff_seconds,
    )
