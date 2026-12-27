"""Handbook text as a source of the chat, when no figure is a clearly good match ("What is lift?")."""
import json

import pytest

from backend import retrieval
from backend.answer import LLMFailure
from backend.chat import chat_turn

FIGURE = {"id": 7, "figure_id": "6-10", "caption": "Figure 6-10. The elevator.", "passage": "The elevator moves.", "score": 0.66}
TEXT = {"id": retrieval.TEXT_ID + 3, "kind": "text", "figure_id": None, "caption": "Lift", "passage": "Lift opposes weight.", "score": 0.77}


def ask(found, sentences, kind="question"):
    """chat_turn with this search result; sentences = the LLM's answer, or an exception. Also the prompts."""
    prompts = []

    def llm(messages, settings):
        prompts.append(messages)
        if messages[0]["content"].startswith("You are a technical training assistant for aviation learners. You explain"):
            if isinstance(sentences, Exception):
                raise sentences
            return json.dumps({"sentences": sentences, "follow_ups": []})
        return json.dumps({"type": kind, "reply": "No passage answers this.", "suggestions": []})
    return chat_turn("What is lift?", [], llm=llm, settings={}, retrieve_fn=lambda q, k: dict(found)), prompts


NOTHING = {"results": [], "reason": retrieval.NO_ANSWER, "text": [TEXT]}
WEAK = {"results": [FIGURE], "reason": None, "confidence": "low", "text": [TEXT]}
# The LLM sees short numbers, the texts first: 1 = TEXT, 2 = FIGURE.
CITED = [{"text": "Lift opposes weight. [1]", "citations": [1]}]


def test_a_text_passage_answers_when_no_figure_matches():
    turn, prompts = ask(NOTHING, CITED)
    assert turn["answer"]["mode"] == "llm" and turn["reason"] is None and turn["confidence"] == "high"
    assert turn["answer"]["sentences"] == [{"text": "Lift opposes weight.", "citations": [TEXT["id"]]}]
    assert [r["id"] for r in turn["results"]] == [TEXT["id"]] and "plain handbook text" in prompts[0][0]["content"]


def test_the_cited_text_comes_before_a_weak_figure():
    turn, _ = ask(WEAK, CITED)
    assert [r["id"] for r in turn["results"]] == [TEXT["id"], 7]


def test_an_uncited_text_is_not_shown():
    turn, _ = ask(WEAK, [{"text": "The elevator moves.", "citations": [2]}])
    assert [r["id"] for r in turn["results"]] == [7] and turn["confidence"] == "low"


@pytest.mark.parametrize("answer", [[], LLMFailure("timeout"), [{"text": "Lift is 40 units.", "citations": [1]}], [{"text": "Lift opposes weight.", "citations": [9]}],
                                    [{"text": "Lift opposes weight.", "citations": []}]])
def test_without_a_valid_cited_sentence_the_question_stays_unanswered(answer):
    turn, _ = ask(NOTHING, answer)
    assert turn["answer"]["mode"] == "no_answer" and turn["results"] == [] and turn["reason"] == retrieval.NO_ANSWER


def test_without_the_llm_a_weak_figure_is_quoted_as_before():
    turn, _ = ask(WEAK, LLMFailure("timeout"))
    assert turn["answer"]["mode"] == "extractive" and [r["id"] for r in turn["results"]] == [7]


@pytest.mark.parametrize("found, score, used", [
    ({"results": [FIGURE], "reason": None, "confidence": "high"}, 0.9, None),
    ({"results": [FIGURE], "reason": None, "confidence": "low"}, 0.69, []),
    ({"results": [FIGURE], "reason": None, "confidence": "low"}, 0.71, ["Lift"]),
    ({"results": [], "reason": retrieval.NO_ANSWER}, 0.66, ["Lift"])])
def test_when_the_text_is_given_to_the_chat(monkeypatch, found, score, used):
    monkeypatch.setattr(retrieval, "retrieve", lambda q, k: found)
    monkeypatch.setattr(retrieval, "text_sources", lambda q: [dict(TEXT, score=score)])
    text = retrieval.retrieve_with_text("What is lift?").get("text")
    assert text == used if used is None else [t["caption"] for t in text] == used


def test_real_handbooks_define_lift(monkeypatch):
    """The real database: the reported question finds the "Lift" passages with their page."""
    try:
        with retrieval.connect(retrieval.connection_string()) as conn:
            if not conn.execute("SELECT count(*) FROM searchable_chunks").fetchone()[0]:
                pytest.skip("no handbook in the database")
    except (retrieval.psycopg.OperationalError, SystemExit):
        pytest.skip("PostgreSQL is not running")
    best = retrieval.retrieve_with_text("What is lift?")["text"][0]
    monkeypatch.setenv("EMBEDDING_MODEL", "text-embedding-3-small")      # another model for the figures: same text
    assert retrieval.text_sources("What is lift?")[0]["id"] == best["id"]
    assert best["caption"] == "Lift" and "aerodynamic force" in best["passage"] and "-" in best["printed_page"]
    assert best["image_url"] is None and retrieval.image_path_for(best["id"]) is None
    assert retrieval.page_image_path_for(2 * retrieval.TEXT_ID) is None
