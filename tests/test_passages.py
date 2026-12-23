"""Whole sentences for the answer model (FR-009, BR-004). Made-up text, no database, no model."""
from backend import chat, passages

PARAGRAPH = ("If the valve stays open, air leaves the line. Under these circumstances, the gauge reading "
             "falls to zero. The gauge then stops working.")
CHUNKS = ["An introduction to gauges.\n\n" + PARAGRAPH + "\n\nThe next part is about pumps and their filters."]


def test_a_passage_cut_in_the_middle_gets_its_whole_paragraph_with_the_condition():
    cut = "air leaves the line. Under these circumstances, the gauge reading falls to zero. The gauge then st"
    assert passages.whole_passage(cut, CHUNKS) == PARAGRAPH


def test_a_heading_glued_in_front_of_the_passage_is_still_found():
    glued = "Blocked Line If the valve stays open, air leaves the line."
    assert passages.whole_passage(glued, CHUNKS) == PARAGRAPH


def test_text_changed_by_an_admin_is_not_replaced_by_the_handbook_text():
    corrected = "If the valve stays open, air leaves the line. The admin rewrote this second sentence."
    assert passages.whole_passage(corrected, CHUNKS) is None


def test_without_the_paragraph_the_cut_pieces_are_dropped():
    text = "of the previous sentence. A whole sentence here. " + "Filler words go on. " * 30 + "and this one is cu"
    out = passages.trim_to_sentences(text)
    assert out.startswith("A whole sentence here.") and out.endswith("Filler words go on.")


def test_a_short_label_without_punctuation_is_kept():
    assert passages.trim_to_sentences("The Four Forces") == "The Four Forces"


def test_a_long_match_leaves_out_whole_paragraphs_only():
    long = ["First part. " + "word " * 250 + "end of one.\n\nSecond part. " + "word " * 100 + "end of two."]
    passage = "First part. " + "word " * 250 + "end of one. Second part. " + "word " * 100 + "end of two."
    assert passages.whole_passage(passage, long).endswith("end of one.")


def test_the_chat_gives_the_model_the_whole_paragraph_and_the_page_keeps_the_stored_passage(monkeypatch):
    stored = "air leaves the line. Under these circumstances, the gauge reading falls to zero."
    result = {"id": 1, "handbook_id": "H", "caption": "Figure 1-1.", "passage": stored}
    monkeypatch.setattr(chat.passages, "complete_results", lambda rs: [dict(r, passage=PARAGRAPH) for r in rs])
    seen = []
    llm = lambda messages, settings: seen.append(messages[-1]["content"]) or \
        '{"sentences": [{"text": "It falls.", "citations": [1]}]}'
    turn = chat.chat_turn("why does it fall", [], llm=llm, settings={}, use_excerpts=False,
                          retrieve_fn=lambda q, k: {"results": [result], "reason": None, "confidence": "high"})
    assert "If the valve stays open" in seen[0] and turn["results"][0]["passage"] == stored
