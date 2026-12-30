from __future__ import annotations

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda

from .mock_llm import extract_from_messages
from .models import ExtractionResult
from .settings import Settings
from .skills import failure_analysis_prompt


def build_extraction_chain(settings: Settings) -> Runnable:
    # Skill content contains JSON braces; pass it as a literal message, not a template.
    prompt = ChatPromptTemplate.from_messages(
        [
            SystemMessage(content=failure_analysis_prompt(settings.skills_dir)),
            ("human", "Report content to analyze:\n\n{text}"),
        ]
    )
    return prompt | _structured_runnable(settings)


def _structured_runnable(settings: Settings) -> Runnable:
    if settings.resolved_llm_mode() == "openai":
        from langchain_openai import ChatOpenAI

        if not settings.openai_api_key:
            raise RuntimeError("LLM_MODE=openai requires OPENAI_API_KEY")
        extra: dict = {}
        if settings.llm_extra_body:
            extra["extra_body"] = settings.llm_extra_body
        model = ChatOpenAI(
            model=settings.llm_model,
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url or None,
            temperature=settings.llm_temperature,
            **extra,
        )
        # json_object mode keeps the response_format a plain dict (so the OpenAI SDK's
        # strict model_validate_json auto-parse is not used) and parses content with
        # PydanticOutputParser/parse_json_markdown, which tolerates ```json fences
        # returned by OpenAI-compatible endpoints that ignore response_format.
        return model.with_structured_output(ExtractionResult, method="json_mode")
    return RunnableLambda(extract_from_messages)
