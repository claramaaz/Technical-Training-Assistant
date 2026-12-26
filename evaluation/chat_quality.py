"""Chat answers before and after a change: text, tokens and response time (FR-009, BR-004, NFR-001).

Usage (from the repository root, database running, LLM and embedding keys in .env):
    python evaluation/chat_quality.py run <run_name> [C01,C02,...]   # calls the LLM, with pauses
    python evaluation/chat_quality.py new <run_name>     # the 8 questions of chat_quality_new8.csv only
                                                         # (written by an AI before the fix of 23 Dec)
    python evaluation/chat_quality.py sheet <before_run> <after_run> [<other_run>]

run: the 15 messages of evaluation/chat_quality.csv (column "after": the message is asked after the
question with that id and its answer; ALL = after all the first questions) and the no-answer
questions of evaluation/questions.csv. With a list of ids, only those messages (and all the no-answer
questions) are asked: a small sample, because of the daily quota. Writes evaluation/runs/<run_name>/results.json; it never
overwrites a run. Tokens are the ones the LLM API reports ("usage"), for every call of a turn
(rewrite + answer). sheet: puts the answers side by side in evaluation/chat_quality_judge.md, with
empty lines for a person's judgement. The script does not judge anything.
"""
import csv
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from backend import answer, retrieval  # noqa: E402
from backend.chat import chat_turn  # noqa: E402

RUNS = ROOT / "evaluation" / "runs"
MESSAGES = ROOT / "evaluation" / "chat_quality.csv"
QUESTIONS = ROOT / "evaluation" / "questions.csv"
SHEET = ROOT / "evaluation" / "chat_quality_judge.md"
PAUSE_SECONDS = 30


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def record_usage(calls):
    """Wrap the HTTP call of the answer layer to keep what the API says each request cost."""
    post = answer.httpx.post

    def counted(url, **kwargs):
        response = post(url, **kwargs)
        if "/chat/completions" in url:
            usage = response.json().get("usage") if response.status_code == 200 else None
            messages = (kwargs.get("json") or {}).get("messages") or [{}]
            calls.append({"status": response.status_code,
                          "request": messages[-1].get("content", ""),   # the passages the model was given
                          "prompt": (usage or {}).get("prompt_tokens", 0),
                          "completion": (usage or {}).get("completion_tokens", 0)})
        return response
    answer.httpx.post = counted


def exchange(message, turn):
    """What the page sends back as history for one turn."""
    text = " ".join(s["text"] for s in turn["answer"]["sentences"])
    return [{"role": "user", "content": message}, {"role": "assistant", "content": text or "No answer."}]


def one_turn(item_id, message, history, calls):
    calls.clear()
    start = time.perf_counter()
    turn = chat_turn(message, history)
    seconds = round(time.perf_counter() - start, 2)
    pages = {r["id"]: f"{r['handbook_id']} p. {r['printed_page']}" for r in turn["results"]}
    pages.update({e["id"]: f"{e['handbook_id']} p. {e['printed_page']}" for e in turn.get("excerpts", [])})
    return turn, {
        "id": item_id, "message": message, "searched": turn["question"], "mode": turn["answer"]["mode"],
        "fallback_reason": turn["answer"]["fallback_reason"],
        "sentences": [{"text": s["text"], "pages": [pages.get(c, "?") for c in s["citations"]]}
                      for s in turn["answer"]["sentences"]],
        "seconds": seconds, "calls": list(calls),
        "tokens": sum(c["prompt"] + c["completion"] for c in calls),
    }


def run(name, ids=None, messages=MESSAGES, no_answer=True):
    out = RUNS / name
    if out.exists():
        sys.exit(f"{out} already exists: a run is never overwritten")
    calls = []
    record_usage(calls)
    retrieval.QUERY_CACHE = None          # every search really calls the embedding API (fair timing)
    retrieval.retrieve("warm up")         # load the index and the model before timing
    firsts, rows = {}, []

    def ask(item_id, message, history):
        turn, row = one_turn(item_id, message, history, calls)
        rows.append(row)
        print(f"  {item_id}: {row['mode']} {row['fallback_reason'] or ''} {row['tokens']} tokens "
              f"{row['seconds']} s", flush=True)
        if calls:
            time.sleep(PAUSE_SECONDS)
        return turn

    for item in read_csv(messages):
        if ids and item["id"] not in ids:
            continue
        if item["after"] == "ALL":
            history = [m for pair in firsts.values() for m in pair]
        else:
            history = firsts.get(item["after"], [])
        turn = ask(item["id"], item["message"], history)
        if not item["after"]:
            firsts[item["id"]] = exchange(item["message"], turn)
    for q in read_csv(QUESTIONS) if no_answer else []:
        if q["type"] == "no-answer":
            ask(q["id"], q["question"], [])
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "backend"], cwd=ROOT, capture_output=True,
                                text=True).stdout.strip())
    out.mkdir(parents=True)
    meta = {"date_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "commit": commit,
            "backend_has_uncommitted_changes": dirty, "model": answer.load_settings()["LLM_MODEL"],
            "embedding_model": retrieval.text_model()}
    (out / "results.json").write_text(json.dumps({"meta": meta, "rows": rows}, indent=1), encoding="utf-8")


def sheet(names):
    if SHEET.exists():
        sys.exit(f"{SHEET} already exists: it may hold judgements")
    runs = {n: json.loads((RUNS / n / "results.json").read_text(encoding="utf-8"))["rows"] for n in names}
    lines = ["# Chat answers to judge", "",
             "Judged by a person. For each message: which answer is best, and is every sentence supported "
             "by its cited page?"]
    by_id = {n: {r["id"]: r for r in rows} for n, rows in runs.items()}
    common = [r for r in runs[names[0]] if all(r["id"] in by_id[n] for n in names)]
    for row in common:
        lines += ["", f"## {row['id']} - {row['message']}"]
        for name in names:
            r = by_id[name][row["id"]]
            lines += ["", f"### {name} ({r['mode']}, {r['tokens']} tokens, {r['seconds']} s)", ""]
            lines += [f"- {s['text']} _({'; '.join(s['pages'])})_" for s in r["sentences"]] or ["- (no answer)"]
        lines += ["", "Best answer: ", "Unsupported sentences: ", "Comment: "]
    SHEET.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))


if __name__ == "__main__":
    if len(sys.argv) in (3, 4) and sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3].split(",") if len(sys.argv) == 4 else None)
    elif len(sys.argv) == 3 and sys.argv[1] == "new":
        run(sys.argv[2], messages=ROOT / "evaluation" / "chat_quality_new8.csv", no_answer=False)
    elif len(sys.argv) >= 4 and sys.argv[1] == "sheet":
        sheet(sys.argv[2:])
    else:
        sys.exit(__doc__)
