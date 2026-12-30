from __future__ import annotations

import json

import httpx
import langchain_openai

from report_agent.llm import build_extraction_chain
from report_agent.models import ExtractionResult

EXTRACTION = {
    "report_type": "single_defect",
    "report_id": "R-LLM-1",
    "summary": None,
    "defects": [
        {
            "title": "GPU reload fails with VCN IB self-test timeout",
            "description": "VCN IB self-test times out on resume.",
            "severity": "P1",
            "issue_type": "functional-failure",
            "component": "GPU / VCN",
            "platform": "Navi48-14",
            "actual": 'dmesg shows "IB self-test timed out"',
            "evidence": ["dmesg: IB self-test timed out"],
        }
    ],
}


def _completion(content: str) -> dict:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1760000000,
        "model": "deepseek-flash",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
    }


def _install_fake_endpoint(monkeypatch, content: str) -> list[dict]:
    requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=_completion(content))

    real_chat_openai = langchain_openai.ChatOpenAI

    def factory(**kwargs):
        kwargs["http_client"] = httpx.Client(transport=httpx.MockTransport(handler))
        return real_chat_openai(**kwargs)

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", factory)
    return requests


def _openai_settings(settings):
    return settings.model_copy(
        update={
            "llm_mode": "openai",
            "openai_api_key": "sk-test",
            "openai_base_url": "http://llm.test/v1",
            "llm_model": "deepseek-flash",
        }
    )


def test_extraction_chain_accepts_markdown_fenced_json(settings, monkeypatch):
    fenced = "```json\n" + json.dumps(EXTRACTION) + "\n```"
    requests = _install_fake_endpoint(monkeypatch, fenced)

    result = build_extraction_chain(_openai_settings(settings)).invoke({"text": "GPU reload fails ..."})

    assert isinstance(result, ExtractionResult)
    assert result.report_id == "R-LLM-1"
    assert result.defects[0].title == "GPU reload fails with VCN IB self-test timeout"
    assert len(requests) == 1
    assert requests[0]["model"] == "deepseek-flash"
    # json_object keeps response_format a plain dict, avoiding the SDK's strict auto-parse.
    assert requests[0]["response_format"] == {"type": "json_object"}


def test_extraction_chain_accepts_plain_json(settings, monkeypatch):
    requests = _install_fake_endpoint(monkeypatch, json.dumps(EXTRACTION))

    result = build_extraction_chain(_openai_settings(settings)).invoke({"text": "report"})

    assert result.defects[0].component == "GPU / VCN"
    assert requests[0]["response_format"] == {"type": "json_object"}
