"""Chat styles and history budget (FR-009). Small talk and handbook texts: tests/test_chat.py.
FAKE LLM and FAKE retrieval: no network, no database, no key."""
import pytest

from backend import chat, chat_style
from backend.chat import chat_turn
from test_chat import HISTORY, RESULTS, SETTINGS, FakeLLM, FakeRetrieve

def turn(message, history=(), llm=None, retrieve=None, **kw):
    llm = llm or FakeLLM(sentences=[("Lift opposes weight. [748]", [748])])
    retrieve = retrieve or FakeRetrieve()
    return chat_turn(message, list(history), llm=llm, settings=SETTINGS, retrieve_fn=retrieve, **kw), llm, retrieve


def test_a_question_that_starts_with_hi_is_still_searched():
    _, _, retrieve = turn("Hi, what is lift?")
    assert retrieve.questions == ["Hi, what is lift?"]


@pytest.mark.parametrize("message, style, alone", [
    ("Give me more detail.", "detail", True),
    ("Explain it in simpler words", "simple", True),
    ("Summarize that", "summary", True),
    ("Can you give an example?", "example", True),
    ("How do I recover, step by step?", "steps", False),
    ("How is it different from an NDB?", "compare", False),
    ("What is lift?", None, False),
])
def test_styles(message, style, alone):
    assert chat_style.style_of(message) == style and chat_style.style_only(message) is alone


def test_more_detail_searches_the_previous_topic_again():
    out, llm, retrieve = turn("Give me more detail", HISTORY)
    assert retrieve.questions == ["what are the four forces"]
    assert [kind for kind, _ in llm.calls] == ["answer"]          # no rewrite call: no tokens spent on it
    assert "up to 10 sentences" in llm.calls[0][1][1]["content"]


def test_a_second_style_request_still_finds_the_topic():
    history = HISTORY + [{"role": "user", "content": "more detail"}, {"role": "assistant", "content": "..."}]
    _, _, retrieve = turn("now summarize it", history)
    assert retrieve.questions == ["what are the four forces"]


def test_only_the_last_three_exchanges_are_kept():
    history = []
    for i in range(10):
        history += [{"role": "user", "content": f"question number {i} about lift"},
                    {"role": "assistant", "content": "A long answer. " * 130}]
    kept = chat.recent_history(history)
    assert [m["content"] for m in kept if m["role"] == "user"] == [f"question number {i} about lift" for i in (7, 8, 9)]
    messages = chat.answer_messages("and drag?", "what is drag", kept, RESULTS)
    assert chat.estimate_tokens(messages) <= chat.MAX_INPUT_TOKENS


def test_small_talk_is_not_written_to_the_query_log(monkeypatch):
    from fastapi.testclient import TestClient
    from backend import app as app_module
    reply = {"question": "hello", "follow_ups": [], "results": [], "reason": None,
             "answer": {"mode": "chat", "sentences": [{"text": "Hi!", "citations": []}], "fallback_reason": None}}
    monkeypatch.setattr(app_module.documents, "from_chat", lambda *a: None)
    monkeypatch.setattr(app_module, "chat_turn", lambda *a: dict(reply))
    monkeypatch.setattr(app_module, "log_query", lambda *a, **kw: pytest.fail("logged"))
    r = TestClient(app_module.app).post("/chat", json={"message": "hello"})
    assert r.status_code == 200 and r.json()["query_id"] is None
