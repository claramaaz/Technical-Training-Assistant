"""What the learner asks for, apart from the topic (FR-009). Simple word rules, no LLM call: they cost
no tokens of the free tier and give the same result every time (our choice).

smalltalk(message)   -> a fixed reply for a greeting, thanks or "who are you", else None.
style_of(message)    -> "simple", "steps", "summary", "compare", "example", "detail" or None.
style_only(message)  -> True for "give me more detail": a request with no topic of its own.
"""
import re

GREETING = "Hello! Ask me about a topic in the FAA handbooks and I will explain it, with the figure and page."
THANKS = "You're welcome! Ask me another question whenever you like."
ABOUT = ("I am FlightWise, a study assistant. I explain topics from the FAA handbooks loaded here "
         "and show you the figure and the page, so you can check them yourself.")

# The WHOLE message must be one of these: "hi, what is lift?" is a question and is searched.
SMALLTALK = {
    GREETING: ("hi", "hello", "hey", "hi there", "hello there", "good morning", "good afternoon",
               "good evening", "how are you"),
    THANKS: ("thanks", "thank you", "thanks a lot", "thank you very much", "thank you so much", "ok thanks",
             "great thanks", "bye", "goodbye"),
    ABOUT: ("who are you", "what are you", "what can you do", "what do you do"),
}

STYLES = (   # the first pattern that matches wins: "explain it more simply" is "simple", not "detail"
    ("simple", r"\b(simpler|simple|plain)( (words|terms|english|language))?\b|\bsimply\b|\beasier\b"),
    ("steps", r"\bstep[ -]by[ -]step\b|\b(as|in) steps\b"),
    ("summary", r"\b(summari[sz]e|summary|in short|briefly|shorter|recap)\b"),
    ("compare", r"\b(compare|comparison|difference between|different from|versus|vs)\b"),
    ("example", r"\b(an |some )?examples?\b"),
    ("detail", r"\b(more detail(s|ed)?|in (more )?detail|detailed|details|elaborate|tell me more|"
               r"explain( (it|this|that))? more|go deeper|longer)\b"),
)
# words that carry no topic
FILLER = set("please can could would will you me it that this again the a an in with of to explain give say "
             "tell make put answer one some more now and as your do so ok okay bit little".split())


def words_of(text):
    return " ".join(re.sub(r"[^a-z' ]", " ", text.lower()).split())


def smalltalk(message):
    said = words_of(message)
    return next((reply for reply, phrases in SMALLTALK.items() if said in phrases), None)


def style_of(message):
    text = message.lower()
    return next((name for name, pattern in STYLES if re.search(pattern, text)), None)


def style_only(message):
    """"compare" is never "only a style": it needs to know what to compare, so it is rewritten."""
    name = style_of(message)
    if name in (None, "compare"):
        return False
    rest = message.lower()
    for _name, pattern in STYLES:
        rest = re.sub(pattern, " ", rest)
    return all(word in FILLER for word in words_of(rest).split())
