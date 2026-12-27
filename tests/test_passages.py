"""ingestion/passages.py: complete passages instead of text cut at 600 characters. No PDF, no database."""
from passages import MAX_PASSAGE, find, improve, whole_sentences, with_continuation


def para(text, page=5):
    return {"text": text, "pages": [(page, f"1-{page}")]}


def test_whole_sentences_never_ends_in_the_middle_of_one():
    text = "Stop the turn early. Use 15 degrees plus half of the latitude."
    assert whole_sentences(text) == text
    assert whole_sentences(text, 40) == "Stop the turn early."
    assert whole_sentences("It turns. [Figure 5-20] Then the pilot must m", 45) == "It turns. [Figure 5-20]"
    assert whole_sentences("Fly at a safe speed, e.g. Vy is used. Then turn left", 45) == "Fly at a safe speed, e.g. Vy is used."


def test_steps_after_a_colon_are_kept_with_their_sub_headings_but_not_the_next_section():
    paras = [(("DME arc",), para("Follow these steps [Figure 9-17]:")), (("DME arc",), para("1. Track inbound.")),
             (("DME arc", "Step two"), para("Turn at 10.5 miles.")), (("Holding",), para("Another subject."))]
    assert with_continuation(paras, 0) == ("Follow these steps [Figure 9-17]: 1. Track inbound. "
                                           "Step two: Turn at 10.5 miles.")
    assert with_continuation(paras, 1) == "1. Track inbound."           # nothing announced: nothing added


def test_a_list_longer_than_the_limit_stops_at_a_whole_paragraph():
    paras = [(("A",), para("The rules are:"))] + [(("A",), para(f"Rule {i} " + "x" * 700 + ".")) for i in range(4)]
    text = with_continuation(paras, 0)
    assert len(text) <= MAX_PASSAGE and "Rule 1" in text and "Rule 2" not in text and text.endswith("x.")


def test_the_cut_citation_is_replaced_by_its_own_paragraph():
    whole = ("Because of this lead a turn should be stopped early [Figure 5-20]. " + "It is a long explanation. " * 25
             + "Stop the turn 15 degrees plus half of the latitude.")
    other = "Figure 5-20 is also mentioned here on the same page, in another paragraph about deviation."
    paras = [(("Compass",), para(other)), (("Compass",), para(whole))]
    ref = {"pdf_page": 5, "printed_page": "1-5", "text": whole[:600]}
    figures = [{"figure_number": "5-20", "referencing_paragraphs": [ref]}]
    assert improve(figures, paras) == {"citations": 1, "whole_paragraph": 1, "kept_old_text": 0}
    assert ref["text"].endswith("plus half of the latitude.")


def test_a_citation_that_is_not_in_the_body_text_keeps_its_whole_sentences():
    ref = {"pdf_page": 5, "printed_page": "1-5", "text": ("In a box, see Figure 5-1. " * 40)[:600]}
    assert find(ref, "5-1", []) is None
    improve([{"figure_number": "5-1", "referencing_paragraphs": [ref]}], [])
    assert ref["text"].endswith("see Figure 5-1.")
