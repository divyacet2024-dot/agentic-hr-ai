"""Unit tests for the LLM tool-calling assistant loop."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.hr_assistant_service import (
    GeminiChatClient,
    HRAssistantService,
    HR_TOOLS,
    LLMUnavailableError,
    OpenAIChatClient,
    ProviderFallbackChatClient,
)


class Memory:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []
        self.hiring_requests: dict[str, dict] = {}

    def get_hiring_request(self, user_id: str) -> dict:
        return dict(self.hiring_requests.get(user_id, {}))

    def save_hiring_request(self, user_id: str, _session_id: str, state: dict) -> None:
        self.hiring_requests[user_id] = dict(state)

    def append(self, _user_id: str, _session_id: str, role: str, content: str, metadata=None) -> None:
        self.messages.append({"role": role, "content": content})

    def list_messages(self, _user_id: str, _session_id: str, limit: int = 30) -> list[dict[str, str]]:
        return self.messages[-limit:]


class ScriptedClient:
    def __init__(self, responses: list[dict]) -> None:
        self.responses = responses
        self.requests: list[tuple[list[dict], list[dict]]] = []

    def complete(self, messages: list[dict], tools: list[dict]) -> dict:
        self.requests.append((messages, tools))
        return self.responses.pop(0)


def test_general_question_is_answered_by_llm() -> None:
    client = ScriptedClient([{"content": "A structured interview uses the same rubric for every candidate.", "tool_calls": []}])
    service = HRAssistantService(Memory(), client)

    result = service.chat("user-1", "session-1", "What is a structured interview?", "Demo User")

    assert result["answer"].startswith("A structured interview")
    assert {tool["function"]["name"] for tool in client.requests[0][1]} >= {"create_job_requisition", "ask_hr_policy"}
    assert any('"Demo User"' in item["content"] for item in client.requests[0][0] if item["role"] == "system")


def test_multi_turn_conversation_includes_prior_user_and_assistant_replies() -> None:
    memory = Memory()
    client = ScriptedClient([
        {"content": "We can define the role requirements first.", "tool_calls": []},
        {"content": "For that role, prioritize practical experience and a consistent rubric.", "tool_calls": []},
    ])
    service = HRAssistantService(memory, client)

    service.chat("user-1", "session-1", "How should we interview engineers?")
    result = service.chat("user-1", "session-1", "What about practical experience?", context='{"role":"Engineer"}')

    second_turn = client.requests[1][0]
    assert second_turn[-3]["role"] == "user"
    assert second_turn[-3]["content"] == "How should we interview engineers?"
    assert second_turn[-2]["role"] == "assistant"
    assert second_turn[-2]["content"] == "We can define the role requirements first."
    assert second_turn[-1]["content"] == "What about practical experience?"
    context_message = next(message for message in second_turn if "Untrusted current application context" in message["content"])
    assert "Engineer" in context_message["content"]
    assert result["answer"].startswith("For that role")
    assert [item["role"] for item in memory.messages] == ["user", "assistant", "user", "assistant"]


def test_conversation_mode_exposes_the_same_hr_tools() -> None:
    client = ScriptedClient([{"content": "Let's discuss that first.", "tool_calls": []}])
    service = HRAssistantService(Memory(), client)

    service.chat("user-1", "session-1", "Could we schedule an interview?", conversation_mode=True)

    tool_names = {tool["function"]["name"] for tool in client.requests[0][1]}
    assert {"create_job_requisition", "search_candidates", "get_applicant_stats", "ask_hr_policy"} <= tool_names
    assert "schedule_interview" in tool_names
    assert "send_email" in tool_names


def test_hiring_request_executes_tool_then_uses_llm_result(monkeypatch: pytest.MonkeyPatch) -> None:
    client = ScriptedClient([
        {"content": "", "tool_calls": [{"id": "call-1", "name": "create_job_requisition", "arguments": '{"role":"Backend Engineer","skills":["Python"],"experience":3,"location":"Pune","headcount":2}'}]},
        {"content": "I created the Backend Engineer requisition for two hires.", "tool_calls": []},
    ])
    service = HRAssistantService(Memory(), client)
    monkeypatch.setattr(service, "_execute_tool", lambda name, args, user_id: {"status": "created", "requirement_id": "req-1"})

    result = service.chat("user-1", "session-1", "The hiring request is for two backend engineers in Pune.")

    assert result["answer"] == "I created the Backend Engineer requisition for two hires."
    assert len(client.requests) == 2
    assert client.requests[1][0][-1]["role"] == "tool"


@pytest.mark.parametrize("message", [
    "How do I hire a good engineer?",
    "Find candidates to hire",
    "Can you search candidates we could hire?",
])
def test_hiring_questions_and_candidate_search_do_not_start_job_creation(message: str) -> None:
    assert not HRAssistantService._is_create_request(message)


def test_explicit_hiring_request_starts_job_creation() -> None:
    assert HRAssistantService._is_create_request("Hire a backend engineer")
    assert HRAssistantService._is_create_request("Please create a job requisition")


def test_hiring_followups_collect_one_field_at_a_time_and_persist_by_user(monkeypatch: pytest.MonkeyPatch) -> None:
    memory = Memory()
    service = HRAssistantService(memory, ScriptedClient([]))
    created: list[dict] = []
    monkeypatch.setattr(service, "_execute_tool", lambda _name, args, _user_id: created.append(args) or {"status": "created", "requirement_id": "req-2"})

    first = service.chat("user-1", "session-1", "Hire a backend engineer")
    second = service.chat("user-1", "session-2", "Python and PostgreSQL")
    third = service.chat("user-1", "session-2", "5 years")
    fourth = service.chat("user-1", "session-2", "Pune")
    fifth = service.chat("user-1", "session-2", "2")

    assert first["answer"] == "Which key skills should candidates have?"
    assert second["answer"] == "How much relevant experience should candidates have?"
    assert third["answer"] == "Where will the role be based?"
    assert fourth["answer"] == "How many people are you looking to hire?"
    assert "Created the Backend Engineer hiring request" in fifth["answer"]
    assert created[0]["skills"] == ["Python", "PostgreSQL"]
    assert created[0]["experience"] == 5.0
    assert created[0]["headcount"] == 2
    assert memory.get_hiring_request("user-1")["requirement_id"] == "req-2"
    assert memory.get_hiring_request("user-2") == {}


def test_tool_failures_are_not_misreported_as_provider_outages(monkeypatch: pytest.MonkeyPatch) -> None:
    client = ScriptedClient([{"content": "Here are the current applicant statistics.", "tool_calls": []}])
    service = HRAssistantService(Memory(), client)
    monkeypatch.setattr(service, "_execute_tool", lambda *_args: (_ for _ in ()).throw(ValueError("database unavailable")))

    result = service.chat("user-1", "session-1", "Show applicant stats")

    assert "couldn't complete the get applicant stats action" in result["answer"]
    assert "try the action again" in result["answer"]


def test_tool_failure_is_returned_to_model_for_a_user_facing_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    client = ScriptedClient([
        {"content": "", "tool_calls": [{"id": "call-1", "name": "ask_hr_policy", "arguments": '{"question":"What is the leave policy?"}'}]},
        {"content": "I couldn't retrieve the policy right now. Please try again shortly.", "tool_calls": []},
    ])
    service = HRAssistantService(Memory(), client)
    monkeypatch.setattr(service, "_execute_tool", lambda *_args: (_ for _ in ()).throw(ValueError("database unavailable")))

    result = service.chat("user-1", "session-1", "What is the leave policy?")

    assert result["answer"].startswith("I couldn't retrieve the policy")
    tool_result = next(message for message in client.requests[1][0] if message["role"] == "tool")
    assert json.loads(tool_result["content"])["status"] == "error"


def test_question_during_hiring_collection_is_answered_without_consuming_pending_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    memory = Memory()
    memory.hiring_requests["user-1"] = {
        "role": "Backend Engineer",
        "skills": None,
        "experience": None,
        "location": None,
        "headcount": None,
        "active": True,
        "pending_field": "skills",
    }
    client = ScriptedClient([
        {"content": "", "tool_calls": [{"id": "call-1", "name": "ask_hr_policy", "arguments": '{"question":"What is the leave policy?"}'}]},
        {"content": "The policy details are available in the employee handbook.", "tool_calls": []},
    ])
    service = HRAssistantService(memory, client)
    monkeypatch.setattr(service, "_execute_tool", lambda *_args: {"answer": "The handbook explains annual leave."})

    result = service.chat("user-1", "session-1", "What is the leave policy?")

    assert result["answer"] == "The policy details are available in the employee handbook."
    assert memory.hiring_requests["user-1"]["pending_field"] == "skills"
    assert memory.hiring_requests["user-1"]["skills"] is None


def test_failed_hiring_creation_returns_a_retryable_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    memory = Memory()
    memory.hiring_requests["user-1"] = {
        "role": "Backend Engineer",
        "skills": ["Python"],
        "experience": 3,
        "location": "Pune",
        "headcount": 2,
        "active": True,
        "pending_field": None,
    }
    service = HRAssistantService(memory, ScriptedClient([]))
    monkeypatch.setattr(service, "_execute_tool", lambda *_args: (_ for _ in ()).throw(ValueError("database unavailable")))

    result = service.chat("user-1", "session-1", "That is all")

    assert "couldn't complete the create job requisition action" in result["answer"]
    assert memory.hiring_requests["user-1"]["active"] is True


def test_policy_question_uses_rag_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    client = ScriptedClient([
        {"content": "", "tool_calls": [{"id": "call-1", "name": "ask_hr_policy", "arguments": '{"question":"What is the leave policy?"}'}]},
        {"content": "The leave policy permits 20 annual leave days.", "tool_calls": []},
    ])
    service = HRAssistantService(Memory(), client)
    seen: dict[str, object] = {}
    monkeypatch.setattr(service, "_execute_tool", lambda name, args, user_id: seen.update(name=name, args=args) or {"answer": "20 days"})

    result = service.chat("user-1", "session-1", "What is the leave policy?")

    assert seen["name"] == "ask_hr_policy"
    assert result["answer"] == "The leave policy permits 20 annual leave days."


def test_application_context_is_marked_as_untrusted_reference() -> None:
    client = ScriptedClient([{"content": "I can help with that.", "tool_calls": []}])
    service = HRAssistantService(Memory(), client)

    service.chat("user-1", "session-1", "Tell me about this role.", context='{"role":"Analyst"}')

    messages = client.requests[0][0]
    context_message = next(message for message in messages if "Untrusted current application context" in message["content"])
    assert "Analyst" in context_message["content"]
    assert messages[-1] == {"role": "user", "content": "Tell me about this role."}


def test_llm_failure_is_explicit_and_does_not_return_canned_reply() -> None:
    class FailingClient:
        def complete(self, messages: list[dict], tools: list[dict]) -> dict:
            raise LLMUnavailableError("provider offline")

    service = HRAssistantService(Memory(), FailingClient())

    with pytest.raises(LLMUnavailableError, match="provider offline"):
        service.chat("user-1", "session-1", "Hello")


def test_provider_fallback_tries_gemini_before_openai() -> None:
    attempts: list[str] = []

    class Gemini:
        def complete(self, _messages: list[dict], _tools: list[dict]) -> dict:
            attempts.append("gemini")
            raise LLMUnavailableError("Gemini unavailable")

    class OpenAI:
        def complete(self, _messages: list[dict], _tools: list[dict]) -> dict:
            attempts.append("openai")
            return {"content": "OpenAI fallback answer", "tool_calls": []}

    response = ProviderFallbackChatClient([Gemini(), OpenAI()]).complete([], HR_TOOLS)

    assert attempts == ["gemini", "openai"]
    assert response["content"] == "OpenAI fallback answer"


def test_openai_assistant_uses_gpt_41_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("OPENAI_CHAT_MODEL", raising=False)
    request_models: list[str] = []

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *_args) -> None:
            return None

        def read(self) -> bytes:
            return b'{"choices":[{"message":{"content":"Here is an answer."}}]}'

    def fake_urlopen(request, timeout: int) -> Response:
        request_models.append(json.loads(request.data)["model"])
        return Response()

    monkeypatch.setattr("services.hr_assistant_service.urlopen", fake_urlopen)
    result = OpenAIChatClient().complete([{"role": "user", "content": "Answer this."}], HR_TOOLS)

    assert request_models == ["gpt-4.1"]
    assert result["content"] == "Here is an answer."


def test_provider_configuration_prefers_gemini_and_only_adds_configured_openai(monkeypatch: pytest.MonkeyPatch) -> None:
    from services import hr_assistant_service as module

    class StubProvider:
        def complete(self, _messages: list[dict], _tools: list[dict]) -> dict:
            return {"content": "ok", "tool_calls": []}

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "fallback-key")
    monkeypatch.setattr(module, "GeminiChatClient", StubProvider)
    monkeypatch.setattr(module, "OpenAIChatClient", StubProvider)

    client = HRAssistantService(Memory())._client_or_default()

    assert isinstance(client, ProviderFallbackChatClient)
    assert [type(provider) for provider in client._clients] == [StubProvider, StubProvider]


def test_gemini_function_call_round_trip_preserves_signature_and_provider_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    client = GeminiChatClient()
    request_payloads: list[dict] = []

    class Response:
        def __init__(self, content: bytes) -> None:
            self.content = content

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *_args) -> None:
            return None

        def read(self) -> bytes:
            return self.content

    def fake_urlopen(request, timeout: int) -> Response:
        request_payloads.append(json.loads(request.data))
        if len(request_payloads) == 1:
            result = {
                "candidates": [{
                    "content": {
                        "parts": [{
                            "functionCall": {
                                "name": "default_api:ask_hr_policy",
                                "args": {"question": "What is the leave policy?"},
                            },
                            "thoughtSignature": "round-trip-token",
                        }]
                    }
                }]
            }
        else:
            result = {"candidates": [{"content": {"parts": [{"text": "No policy is indexed."}]}}]}
        return Response(json.dumps(result).encode())

    monkeypatch.setattr("services.hr_assistant_service.urlopen", fake_urlopen)
    first = client.complete([{"role": "user", "content": "What is the leave policy?"}], HR_TOOLS)

    assert first["tool_calls"][0]["name"] == "ask_hr_policy"
    assert first["tool_calls"][0]["provider_name"] == "default_api:ask_hr_policy"
    assert first["tool_calls"][0]["thought_signature"] == "round-trip-token"

    client.complete(
        [
            {"role": "user", "content": "What is the leave policy?"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "id": first["tool_calls"][0]["id"],
                    "provider_name": first["tool_calls"][0]["provider_name"],
                    "function": {
                        "name": first["tool_calls"][0]["name"],
                        "arguments": first["tool_calls"][0]["arguments"],
                        "thought_signature": first["tool_calls"][0]["thought_signature"],
                    },
                }],
            },
            {
                "role": "tool",
                "tool_call_id": first["tool_calls"][0]["id"],
                "content": '{"answer":"No policy is indexed."}',
            },
        ],
        HR_TOOLS,
    )

    sent_model_call = request_payloads[1]["contents"][1]["parts"][0]
    sent_function_response = request_payloads[1]["contents"][2]["parts"][0]["functionResponse"]
    assert sent_model_call["thoughtSignature"] == "round-trip-token"
    assert sent_model_call["functionCall"]["name"] == "default_api:ask_hr_policy"
    assert sent_function_response["name"] == "default_api:ask_hr_policy"
