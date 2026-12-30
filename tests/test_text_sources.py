"""Handbook text as a source of the chat, when no figure is a clearly good match ("What is lift?")."""
import json

import pytest

from backend import retrieval
from backend.answer import LLMFailure
from backend import chat
from backend.chat import chat_turn

FIGURE = {"id": 7, "figure_id": "6-10", "caption": "Figure 6-10. The elevator.", "passage": "The elevator moves.", "score": 0.66}
TEXT = {"id": retrieval.TEXT_ID + 3, "kind": "text", "figure_id": None, "caption": "Lift", "passage": "Lift opposes weight.", "score": 0.77}


def ask(found, sentences, kind="question"):
    """chat_turn with this search result; sentences = the LLM's answer, or an exception. Also the prompts."""
    prompts = []

    def llm(messages, settings):
        prompts.append(messages)
        if messages[0]["content"] == chat.ANSWER_PROMPT.read_text(encoding="utf-8"):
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
    assert [r["id"] for r in turn["results"]] == [TEXT["id"]] and "excerpt of handbook text" in prompts[0][0]["content"]


def test_the_cited_text_comes_before_a_weak_figure():
    turn, _ = ask(WEAK, CITED)
    assert [r["id"] for r in turn["results"]] == [TEXT["id"], 7]


def test_a_cited_figure_is_shown_first_even_when_the_text_is_cited_before_it():
    turn, _ = ask(WEAK, [{"text": "Lift opposes weight.", "citations": [1]},
                         {"text": "The elevator moves.", "citations": [2]}])
    assert [r["id"] for r in turn["results"]] == [7, TEXT["id"]]


def test_a_good_figure_stays_in_large_when_only_the_text_is_cited():
    turn, _ = ask(dict(WEAK, confidence="high"), CITED)
    assert [r["id"] for r in turn["results"]] == [7, TEXT["id"]]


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
    ({"results": [FIGURE], "reason": None, "confidence": "high"}, 0.9, ["Lift"]),     # 0.05 or more above the figure
    ({"results": [FIGURE], "reason": None, "confidence": "high"}, 0.83, None),
    ({"results": [FIGURE], "reason": None, "confidence": "low"}, 0.69, []),
    ({"results": [FIGURE], "reason": None, "confidence": "low"}, 0.71, ["Lift"]),
    ({"results": [], "reason": retrieval.NO_ANSWER}, 0.66, ["Lift"])])
def test_when_the_text_is_given_to_the_chat(monkeypatch, found, score, used):
    monkeypatch.setattr(retrieval, "retrieve", lambda q, k: found)
    monkeypatch.setattr(retrieval, "text_sources", lambda q: [dict(TEXT, score=score)])
    monkeypatch.setattr(retrieval, "figure_score_like_text", lambda q, ids: 0.8)
    monkeypatch.setattr(retrieval, "named_sections", lambda q: set())
    text = retrieval.retrieve_with_text("What is lift?").get("text")
    assert text == used if used is None else [t["caption"] for t in text] == used


def ask_twice(first, second, texts=(TEXT,)):
    """chat_turn with a good figure match: the LLM's first answer, then the one with the handbook text."""
    calls = []

    def llm(messages, settings):
        if messages[0]["content"] != chat.ANSWER_PROMPT.read_text(encoding="utf-8"):
            return json.dumps({"type": "question", "reply": None, "suggestions": []})
        calls.append(messages)
        reply = [first, second][len(calls) - 1]
        if isinstance(reply, Exception):
            raise reply
        return json.dumps({"sentences": reply, "follow_ups": []})
    found = {"results": [FIGURE], "reason": None, "confidence": "high", "more_text": lambda: list(texts)}
    return chat_turn("What is lift?", [], llm=llm, settings={}, retrieve_fn=lambda q, k: dict(found)), len(calls)


@pytest.mark.parametrize("first", [[], [{"text": "The passages do not contain this.", "citations": [7]}],
                                   [{"text": "The passages provided do not contain this.", "citations": [7]}],
                                   [{"text": "The elevator moves 40 degrees.", "citations": [7]}]])
def test_a_good_figure_match_without_an_answer_tries_the_text(first):
    turn, calls = ask_twice(first, CITED)
    assert calls == 2 and turn["answer"]["mode"] == "llm"
    assert turn["answer"]["sentences"] == [{"text": "Lift opposes weight.", "citations": [TEXT["id"]]}]
    assert [r["id"] for r in turn["results"]] == [TEXT["id"], 7]


def test_the_text_is_not_tried_when_the_figures_answer():
    turn, calls = ask_twice([{"text": "The elevator moves.", "citations": [7]}], AssertionError("asked again"))
    assert calls == 1 and [r["id"] for r in turn["results"]] == [7]


@pytest.mark.parametrize("second, texts, calls", [([], [TEXT], 2), (LLMFailure("timeout"), [TEXT], 2),
                                                  ([{"text": "Lift is 40 units.", "citations": [1]}], [TEXT], 2), (None, [], 1)])
def test_when_the_text_does_not_help_the_figure_is_quoted_as_before(second, texts, calls):
    turn, asked = ask_twice([], second, texts)
    assert asked == calls and turn["answer"]["mode"] == "extractive"
    assert turn["answer"]["fallback_reason"] == "no_valid_sentences" and [r["id"] for r in turn["results"]] == [7]


@pytest.mark.parametrize("score, given", [(0.69, []), (0.71, ["Lift"])])
def test_only_a_clearly_good_text_is_offered_after_a_good_figure_match(monkeypatch, score, given):
    monkeypatch.setattr(retrieval, "retrieve", lambda q, k: {"results": [FIGURE], "reason": None, "confidence": "high"})
    monkeypatch.setattr(retrieval, "text_sources", lambda q: [dict(TEXT, score=score)])
    monkeypatch.setattr(retrieval, "figure_score_like_text", lambda q, ids: 0.7)
    monkeypatch.setattr(retrieval, "named_sections", lambda q: set())
    assert [t["caption"] for t in retrieval.retrieve_with_text("What is lift?")["more_text"]()] == given


@pytest.mark.parametrize("headings, chapter, heading", [
    (["Pilot Certifications", "Sport Pilot", "Privileges:"], "1", "Sport Pilot, Privileges"),
    (["Forces", "Lift"], "5", "Lift"), (["Privileges:"], "1", "Privileges:"), (["Lift"], "G", "Glossary, Lift"), ([], "1", "Handbook text")])
def test_a_text_passage_says_what_it_is_about(headings, chapter, heading):
    assert retrieval._heading(headings, chapter) == heading


@pytest.mark.parametrize("passage, figure_score, given", [
    ("Night flying is different.", 0.75, "text"), ("A sport pilot's certificate.", 0.75, "more_text"),
    ("Night flying is different.", 0.80, "more_text")])
def test_the_section_named_in_the_question_comes_first_and_once(monkeypatch, passage, figure_score, given):
    """At once when no figure mentions the section and a text (0.77) is nearer than the figures, else only after
    the figures gave no answer."""
    named = dict(TEXT, id=TEXT["id"] + 1, caption="Sport Pilot, Privileges", score=0.5)
    figure = dict(FIGURE, passage=passage)
    monkeypatch.setattr(retrieval, "retrieve", lambda q, k: {"results": [figure], "reason": None, "confidence": "high"})
    monkeypatch.setattr(retrieval, "named_sections", lambda q: {"sport pilot"})
    monkeypatch.setattr(retrieval, "text_sources", lambda q: [dict(TEXT), dict(named)])
    monkeypatch.setattr(retrieval, "figure_score_like_text", lambda q, ids: figure_score)
    monkeypatch.setattr(retrieval, "named_text_sources", lambda q: [named])
    found = retrieval.retrieve_with_text("Can a sport pilot fly at night?")
    assert ("text" in found) == (given == "text") and ("more_text" in found) == (given == "more_text")
    texts = found["text"] if given == "text" else found["more_text"]()
    assert [t["caption"] for t in texts] == ["Sport Pilot, Privileges", "Lift"]


def test_real_handbooks_find_the_named_section():
    try:
        with retrieval.connect(retrieval.connection_string()) as conn:
            if not conn.execute("SELECT count(*) FROM searchable_chunks WHERE 'Sport Pilot' = ANY(heading_path)").fetchone()[0]:
                pytest.skip("no handbook in the database")
    except (retrieval.psycopg.OperationalError, SystemExit):
        pytest.skip("PostgreSQL is not running")
    assert retrieval.named_sections("Can a SPORT pilot fly at night?") == {"sport pilot"}
    found = retrieval.named_text_sources("Can a SPORT pilot fly at night?")
    assert {t["caption"] for t in found} == {"Sport Pilot", "Sport Pilot, Privileges", "Sport Pilot, Limitations"}
    assert retrieval.named_text_sources("Can the pilot fly at night?") == []      # "The Pilot" is a heading of one word
    assert retrieval.named_text_sources("Is transport pilotage taught?") == []    # whole words only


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
