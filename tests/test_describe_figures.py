"""ingestion/describe_figures.py with a FAKE model: no network, no key."""
import json

import pytest
from PIL import Image

import describe_figures as D

CFG = {"url": "https://example.test/v1", "key": "secret-key-123", "model": "m"}


class Response:
    def __init__(self, status, content=""):
        self.status_code, self.content = status, content

    def json(self):
        return {"choices": [{"message": {"content": self.content}}]}


@pytest.fixture
def figure(tmp_path):
    Image.new("RGB", (40, 20), "white").save(tmp_path / "1-1.png")
    return tmp_path / "1-1.png"


def test_estimated_values_are_removed_and_printed_ones_kept():
    text = ("The axis runs from 0 to 240. The marker is at about 55 mph. High is more than 3.5 degrees. "
            "A line is near 10,000 ft. It is red.")
    assert D.without_estimates(text) == "The axis runs from 0 to 240. High is more than 3.5 degrees. It is red."


def test_a_busy_service_is_tried_again(figure):
    answers = [Response(429), Response(200, json.dumps({"count_notes": "4", "description": "Four white lights."}))]
    waits = []
    assert D.describe(figure, "PAPI", CFG, lambda *a, **k: answers.pop(0), waits.append) == "Four white lights."
    assert waits == [5]


def test_a_refused_request_is_not_repeated_and_the_key_is_not_in_the_error(figure):
    calls = []
    with pytest.raises(RuntimeError) as err:
        D.describe(figure, "PAPI", CFG, lambda *a, **k: calls.append(1) or Response(401), lambda s: None)
    assert len(calls) == 1 and "401" in str(err.value) and "secret" not in str(err.value)
