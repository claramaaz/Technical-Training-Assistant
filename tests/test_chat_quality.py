"""Chat styles, small talk, history budget and text excerpts (FR-009, BR-002, BR-004).
FAKE LLM, FAKE retrieval and FAKE excerpts: no network, no database, no key."""
import pytest

from backend import chat, chat_style
from backend.chat import chat_turn
from test_chat import HISTORY, RESULTS, SETTINGS, FakeLLM, FakeRetrieve

EXCERPT = {"id": 1_000_000_007, "handbook_id": "H", "handbook": "Handbook", "printed_page": "5-2",
           "text": "Drag acts rearward and is 20 pounds in this example."}


def turn(message, history=(), llm=None, retrieve=None, **kw):
    llm = llm or FakeLLM(sentences=[("Lift opposes weight. [748]", [748])])
    retrieve = retrieve or FakeRetrieve()
    kw.setdefault("use_excerpts", False)
    return chat_turn(message, list(history), llm=llm, settings=SETTINGS, retrieve_fn=retrieve, **kw), llm, retrieve


@pytest.mark.parametrize("message", ["Hello!", "thank you", "Who are you?"])
def test_small_talk_gets_a_fixed_reply_without_search_or_llm(message):
    out, llm, retrieve = turn(message)
    assert out["answer"]["mode"] == "smalltalk" and out["answer"]["sentences"][0]["citations"] == []
    assert llm.calls == [] and retrieve.questions == [] and out["results"] == []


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


def test_ten_long_exchanges_keep_every_question_and_stay_in_the_budget():
    history = []
    for i in range(10):
        history += [{"role": "user", "content": f"question number {i} about lift"},
                    {"role": "assistant", "content": "A long answer. " * 130}]
    messages = chat.answer_messages("and drag?", "what is drag", history, RESULTS)
    assert chat.estimate_tokens(messages) <= chat.MAX_INPUT_TOKENS
    assert all(f"question number {i} about lift" in messages[1]["content"] for i in range(10))


def test_excerpt_sentence_keeps_its_page_and_the_numeric_guard_applies():
    llm = FakeLLM(sentences=[("Drag is 20 pounds here. [1000000007]", [1000000007]),
                             ("Drag is 90 pounds here. [1000000007]", [1000000007])])
    out, _, _ = turn("what is drag", llm=llm, use_excerpts=True, excerpts_fn=lambda q: [EXCERPT])
    assert [s["text"] for s in out["answer"]["sentences"]] == ["Drag is 20 pounds here. [1000000007]"]
    assert out["excerpts"] == [EXCERPT]                            # handbook and page go to the page (BR-002)


def test_without_the_setting_an_excerpt_cannot_be_cited():
    llm = FakeLLM(sentences=[("Drag acts rearward. [1000000007]", [1000000007])])
    out, _, _ = turn("what is drag", llm=llm, excerpts_fn=lambda q: pytest.fail("excerpts read"))
    assert out["answer"]["mode"] == "extractive" and "excerpts" not in out


def test_the_search_result_is_the_same_with_and_without_excerpts():
    plain, _, _ = turn("what is lift")
    with_text, _, _ = turn("what is lift", use_excerpts=True, excerpts_fn=lambda q: [EXCERPT])
    assert [r["id"] for r in with_text["results"]] == [r["id"] for r in plain["results"]]


def test_small_talk_is_not_written_to_the_query_log(monkeypatch):
    from fastapi.testclient import TestClient
    from backend import app as app_module
    monkeypatch.setattr(app_module, "log_query", lambda *a, **kw: pytest.fail("logged"))
    r = TestClient(app_module.app).post("/chat", json={"message": "hello"})
    assert r.status_code == 200 and r.json()["query_id"] is None and r.json()["answer"]["mode"] == "smalltalk"
