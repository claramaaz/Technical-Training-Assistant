"""Describe every figure once with a model that reads images, for a person to check.

Usage (from the repository root):
    python ingestion/describe_figures.py FAA-H-8083-15B              # figures not described yet
    python ingestion/describe_figures.py FAA-H-8083-15B --only 5-2   # some figures again
    python ingestion/describe_figures.py FAA-H-8083-15B --load       # put them in the database, to be checked

Why: the chat model only gets text. When the answer is in the drawing (PAPI lights, light gun signals, the
Vg diagram) it had nothing to answer from. The descriptions go to
data/extracted/<handbook>/figure_descriptions.jsonl, one figure per line; every line is written as soon
as it is ready, so a stopped run continues where it stopped.

BR-004: a description is written by a model and can be wrong. It is stored as "pending" and is not used as
a source of facts until an Admin approves it.

What was learnt on the first figures (27 Dec):
  - the model counted 5 PAPI lights instead of 4; asked to count first ("count_notes") it was right;
  - a second pass that checked the description made it worse, so there is none;
  - it reads values off curves wrongly, so sentences that estimate a value are removed (without_estimates).
Settings: LLM_BASE_URL and LLM_API_KEY; VISION_MODEL (default LLM_MODEL) must accept images.
"""
import argparse
import base64
import io
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ingestion"))
from migrate import read_env_file  # noqa: E402

PROMPT = ROOT / "backend" / "prompts" / "figure_description_v1.txt"
MAX_SIDE = 2048
WORKERS = 6
RETRIES = 6
ESTIMATE = re.compile(r"\b(?:about|approximately|around|near|nearly|roughly|close to|just (?:above|below|over|under))\s+"
                      r"(?:the\s+)?[-−]?\d", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def settings():
    env = read_env_file(ROOT / ".env")
    get = lambda name: (os.environ.get(name) or env.get(name) or "").strip()  # noqa: E731
    return {"url": get("LLM_BASE_URL"), "key": get("LLM_API_KEY"), "model": get("VISION_MODEL") or get("LLM_MODEL")}


def without_estimates(text):
    """The description without the sentences that estimate a value ("about 55 mph")."""
    return " ".join(s for s in SENTENCE.split(" ".join(text.split())) if not ESTIMATE.search(s))


def image_url(path):
    """The figure as a PNG data URL, enlarged twice (small lights and labels), at most MAX_SIDE pixels."""
    from PIL import Image
    image = Image.open(path).convert("RGB")
    scale = min(2, MAX_SIDE / max(image.size))
    image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def describe(path, caption, cfg, post=None, sleep=time.sleep):
    """The description of one figure. Raises RuntimeError (never with the key) when it cannot be made."""
    body = {"model": cfg["model"], "temperature": 0, "response_format": {"type": "json_object"}, "messages": [
        {"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
        {"role": "user", "content": [{"type": "text", "text": "Caption: " + caption},
                                     {"type": "image_url", "image_url": {"url": image_url(path), "detail": "high"}}]}]}
    error = ""
    for attempt in range(RETRIES):
        try:
            r = (post or httpx.post)(cfg["url"].rstrip("/") + "/chat/completions", json=body, timeout=90,
                                     headers={"Authorization": "Bearer " + cfg["key"]})
        except httpx.HTTPError as exc:
            error = type(exc).__name__
        else:
            if r.status_code == 200:
                try:
                    text = json.loads(r.json()["choices"][0]["message"]["content"])["description"]
                    text = without_estimates(str(text))
                except (KeyError, TypeError, ValueError):
                    text = ""
                if text:
                    return text
                error = "unusable reply"
            else:
                error = f"HTTP {r.status_code}"
                if r.status_code != 429 and r.status_code < 500:
                    break
        sleep(min(5 * 2 ** attempt, 60))
    raise RuntimeError(error)


def read_lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def load(conn, handbook_id, descriptions):
    """Store descriptions as "pending". One that a person already approved or rejected is never replaced.
    Returns how many rows were written."""
    written = 0
    with conn.transaction():
        for d in descriptions:
            written += conn.execute(
                """INSERT INTO figure_descriptions (figure_id, description, model, prompt)
                   SELECT id, %s, %s, %s FROM figures WHERE document_id = %s AND figure_number = %s
                   ON CONFLICT (figure_id) DO UPDATE SET description = EXCLUDED.description, model = EXCLUDED.model,
                       prompt = EXCLUDED.prompt, created_at = now()
                   WHERE figure_descriptions.status = 'pending'""",
                (d["description"], d["model"], d["prompt"], handbook_id, d["figure_number"])).rowcount
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("handbook_id")
    parser.add_argument("--only", nargs="*", help="these figure numbers, even when already described")
    parser.add_argument("--load", action="store_true", help="store the descriptions already made in the database")
    args = parser.parse_args()
    if args.load:
        import psycopg
        from migrate import connection_string
        made = read_lines(ROOT / "data" / "extracted" / args.handbook_id / "figure_descriptions.jsonl")
        with psycopg.connect(connection_string()) as conn:
            print(f"{args.handbook_id}: {load(conn, args.handbook_id, made)} descriptions stored, to be checked by an Admin")
        return
    cfg = settings()
    if not all(cfg.values()):
        sys.exit("LLM_BASE_URL, LLM_API_KEY and LLM_MODEL (or VISION_MODEL) must be set")
    folder = ROOT / "data" / "extracted" / args.handbook_id
    out = folder / "figure_descriptions.jsonl"
    known = {d["figure_number"]: d for d in read_lines(out)}
    todo = [f for f in read_lines(folder / "figures.jsonl") if f.get("image_path")
            and (f["figure_number"] in args.only if args.only else f["figure_number"] not in known)]
    lock, failed = threading.Lock(), []

    def one(f):
        try:
            text = describe(folder / f["image_path"], f["caption"], cfg)
        except RuntimeError as exc:
            failed.append(f"{f['figure_number']} ({exc})")
            return
        with lock, open(out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"figure_number": f["figure_number"], "description": text, "model": cfg["model"],
                                 "prompt": PROMPT.stem}, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, todo))
    latest = {d["figure_number"]: d for d in read_lines(out)}      # a figure done again: the last line counts
    print(f"{args.handbook_id}: {len(latest)} figures described, {len(failed)} failed: {', '.join(failed) or 'none'}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
