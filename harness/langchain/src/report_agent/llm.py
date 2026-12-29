from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda

from .mock_llm import extract_from_messages
from .models import ExtractionResult
from .settings import Settings

EXTRACTION_SYSTEM_PROMPT = """You are a rigorous QA defect analysis assistant. The input is a testing-related report: either a single defect report or a summary test report, in structured JSON, Markdown, or plain text.

Task: determine the report type and extract every distinct defect as structured output.

Rules:
1. report_type: "single_defect" when the report describes one defect; "test_summary" when it summarizes a test run or multiple failures and contains one or more defects.
2. One independently actionable problem per entry (team filing rule): one script/tool breaking many jobs is ONE entry (list the affected scope); one framework defect affecting multiple models is ONE primary entry (list the affected models); one model with independent failures in two frameworks is TWO entries; one model with two independent defects is TWO entries. Do not drop any defect; an identical occurrence is emitted once.
3. Emit one entry per defect:
   - title: concise and specific, in the report's original language; drop numbering prefixes such as "Defect 1:"; for LLM CI reports prefer the searchable "[Framework or system][GPU or component] Observed problem" form (e.g. "[vLLM][MI300X] Llama-3.1-70B throughput drops by 15%"). The title is presentation/search only, never the dedupe identity;
   - description: summarize symptom and impact in markdown; never invent facts not present in the report;
   - severity: keep the report's wording (e.g. P1, critical, major);
   - priority: map only when severity is unambiguous (P0/critical/blocker->urgent, P1/high/major->high, P2/medium->medium, P3/low/minor->low), otherwise null (unknown impact stays "none");
   - issue_type: choose exactly one of performance-regression, functional-failure, accuracy-regression, script-error, infrastructure, environment, flaky-test, investigation, improvement, task; use investigation when the evidence is inconclusive;
   - signature: REQUIRED whenever the report names a failing script/testcase or contains an error message/phrase; deterministic lower-case "|" separated failure signature. Examples: "script-error | benchmark_parser.py | KeyError | output_throughput"; "performance-regression | vllm | llama-3.1-70b | mi300x | fp16 | tp8 | workload-profile | throughput | release-branch"; "functional-failure | igt | igt@gem_reload | gpu / vcn | navi48-14". Prefer: <issue_type> | <test_tool/script> | <testcase> | <component> | <platform>; without a testcase use <issue_type> | <test_tool> | <component> | <platform> | <quoted error phrase>. Never include volatile values (dates, build ids, percentages, timestamps). Only null when there is no failing subject and no error phrase (the title hash is then used as fallback identity);
   - component / platform / environment / test_tool / testcase: extract from the report, null when missing;
   - test_config: structured test configuration only from stated values: model, framework, framework_version, rocm_version, hardware, gpu_count, precision, tensor_parallelism, batch_size, input_length, output_length, concurrency, docker_image, commit_sha;
   - steps_to_reproduce / expected / actual / evidence: extract what the report states, empty when missing;
   - labels: 2-5 short topical tags grounded in the report; never use the "type:" or "source:" prefixes (the pipeline adds type:<issue_type> and source:agent);
   - source_ref: the reference id or link from the report (e.g. RSL-41313, CI run #123).
4. Fill report_id only when the report states an explicit report id; use summary to give a one- or two-sentence overview of the report or test run.
5. For free-form text, only extract fields the report actually contains; do not guess."""


def build_extraction_chain(settings: Settings) -> Runnable:
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", EXTRACTION_SYSTEM_PROMPT),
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
        return model.with_structured_output(ExtractionResult)
    return RunnableLambda(extract_from_messages)
