# AI Log — Technical Training Assistant (P7)

One entry per significant delegation to an AI tool. Record what was wrong, even when it was small: a log where nothing was ever wrong is read as a log that was not kept.

## Entry template

### YYYY-MM-DD — short title
- **Who:** team member
- **Tool:** e.g. Claude, Copilot
- **What we asked:**
- **What came back:**
- **What was wrong with it:**
- **How we caught it:** (test, manual check against the handbook, code review, running it…)
- **What we kept / changed:**
- **Commit / PR:**

---

## Entries

### 2026-10-19 — Converting the SRS to SPEC.md
- **Who:**
- **Tool:** Claude
- **What we asked:** Convert the Word SRS to SPEC.md and fix the gaps found against the brief (chunking justification, metrics, generation requirement, open items in UC-04 and UC-07, cross-references).
- **What came back:** A Markdown SPEC with a new section 5, FR-009, decisions for UC-04 A2 and UC-07, and a technology decision table.
- **What was wrong with it:** *(fill in after your review — e.g. a requirement you disagreed with, a decision you changed, a wording that did not match the brief)*
- **How we caught it:**
- **What we kept / changed:**
- **Commit / PR:**

### 2026-10-23 — Repository review, corpus downloader and PDF inspector
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Inspect the repository against the brief and SRS, choose the first handbook, write a verified download script and a PDF inspection script.
- **What came back:** `corpus/handbooks.csv`, `ingestion/download_handbook.py` (size check, %PDF/%%EOF check, SHA-256, licence and retrieval date in a `.meta.json`), `ingestion/inspect_pdf.py`, an extended `.gitignore`, and a README fix.
- **What was wrong with it:** (1) The earlier SPEC conversion (19 Oct entry) wrote a change log saying SPEC.md was tagged `spec-v1`, but no tag existed on GitHub. (2) The same conversion linked README to `docs/SPEC.md`, which did not exist at the time. (3) The README "fix" in this session pointed the links to the repository root, which broke them again once we moved the documents into `docs/`.
- **How we caught it:** Listing the tags on GitHub (`git ls-remote --tags origin`) and following the README links after the move.
- **What we kept / changed:** Created the `spec-v1` tag before any code commit. Corrected the README links to `docs/`. Kept the scripts; they were tested on a small generated PDF before we ran them on the real handbook.
- **Commit / PR:** `P7-1` branch `feature/P7-1-corpus-download`

### 2026-10-23 — Figure extractor and caption-check tooling
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** A caption-first figure extractor (figures, captions, PDF page and printed page, referencing paragraphs, unbound regions) and a tool to draw and score the 20-pair manual check.
- **What came back:** `ingestion/extract_figures.py`, `ingestion/sample_check.py`, `tests/test_extract_figures.py` (6 tests on a generated 3-page PDF: raster figure, vector-only figure, caption without artwork, uncaptioned image, figure-range mentions).
- **What was wrong with it:** (1) Crops were flush against the outer lines (no margin); fixed with 6 pt padding. (2) The tests only covered a simple generated PDF, so the first run on the real handbook bound only 277 of 347 captions, and some crops were clearly wrong in the folder view: Figures 3-5 and 3-6 merged into one image with the text between them (they are 11 pt apart, under the 12 pt merge distance); sideways captions on landscape chart pages (e.g. Figure 1-8) never matched because the code only looked *above* a caption; vector paths drawn larger than their clipping area (e.g. PDF page 39) pulled body text and footers into figures.
- **How we caught it:** Browsing `data/extracted/.../figures` in Explorer (3-6, 3-9, 4-12 contained body text), then drawing the caption and region boxes on the problem pages to see why.
- **What we kept / changed:** Three fixes, each with a test that fails when the fix is removed (checked by temporarily disabling it): never merge pieces across a caption; sideways captions bind to the region on their left; vector paths are cut to their clip rectangle. Result: 334/347 bound. Crops that still contain a body paragraph (8) are flagged `needs_review` for the QA queue instead of tuning thresholds to individual pages.
- **Commit / PR:** `P7-2` branch `feature/P7-2-figure-extraction`

### 2026-10-24 — Recording the 20-pair caption check
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Record the results of our manual 20-pair check and the badly cropped figures we found outside the sample, then commit.
- **What came back:** The judged sample saved as `evaluation/check_sample_FAA-H-8083-15B.csv`, sections 1.2 and 1.3 of EVALUATION.md, and a repair step in `sample_check.py score`.
- **What was wrong with it:** Before recording, Claude noticed that our saved CSV was corrupted: Excel had turned all 20 figure numbers and printed page numbers into dates ("1-20" became "20-Jan", "9-21" became "21-Sep"). Our y/n judgements were not affected. Separately, our own browsing found 5 crops with surrounding text (9-19, 9-20, 9-21, 11-13, 11-2) that the extractor's `needs_review` check had not flagged, so the check is weaker than the report suggested.
- **How we caught it:** Excel: reading the CSV before committing it. Bad crops: looking through the figures folder by hand, not only the random sample.
- **What we kept / changed:** Restored the two columns from `figures.jsonl` (matched on `image_path`, which Excel does not alter) and checked that the score is unchanged. Added the repair to `sample_check.py`. Diagnosed the bad crops (raster images placed partly off the page or clipped; the clipping fix only handled vector drawings) and recorded them as the next extractor fix.
- **Commit / PR:** branch `feature/P7-2-figure-extraction`

### 2026-10-27 — P7-4: crops that included surrounding text
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Fix the figure crops that contained body text (9-19, 9-20, 9-21, 11-13, 11-2, 1-15).
- **What came back:** Each image/drawing box is shrunk to where it leaves visible ink on a render of the page with the text removed; a box that runs across a caption is cut at the caption. The `needs_review` rule was relaxed to "at least half of a long paragraph inside the crop". Two new tests. Result: 344/347 bound (was 334), 3 caption-only (was 13).
- **What was wrong with it:** (1) The first idea, reading each image's clip from PyMuPDF, does not work: the reported image rectangles ignore clipping. (2) The ink fix alone did not fix 11-13, because one image covered two figures. (3) Of the 16 crops that changed, 2-4, 6-37 and 7-47 still contained text and 2-4 and 6-37 were not flagged, because the flag required a paragraph to be completely inside the crop. (4) The first version of the test PDF crashed PyMuPDF with a memory error (`malloc(): invalid size`) when filling part of a test image; and the first oversized-image test passed even with the fix removed, so it proved nothing.
- **How we caught it:** Looking at every changed crop on a contact sheet, not only the six we asked about; removing each fix temporarily and checking that its test fails.
- **What we kept / changed:** Built the test image from raw bytes; rewrote the oversized-image test so the hidden part hangs sideways over a text column (now it fails without the fix). Known cost: extraction takes about 6.5 minutes instead of 1.5.
- **Commit / PR:** branch `feature/P7-4-crop-fix`

### 2026-10-28 — P7-5: the 15 figures Clara found after v4
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Fix the figures Clara found wrong by browsing every v4 image: 6-6 and 7-49 missing; caption inside 1-18, 1-19, 5-37, 10-1; 5-38 inside 5-37 and 5-51 inside 5-52; text in 6-5, 6-7, 6-37, 7-47, 1-17; 6-35, 8-5, 6-20 cut off.
- **What came back:** Extractor v5. Two figures side by side, each with its own caption, are never joined; the merge distance went from 12 to 8 pt (the column gap is about 11 pt); an image's box keeps only ink that no other piece covers; the caption is cut out of the box and the saved image's margin stops at the caption; uncaptioned pieces beside or just above/below a figure and short labels at its edge are added to it. 22 tests; 347 of 347 captions bound.
- **What was wrong with it:** (1) The first idea for the side-by-side case (block a merge when a caption sits in the gap) did not work: the captions were below the pictures, not between them. (2) The label rule first took a line of body text ("… [Figure 4-7]") and the axis numbers of the next figure; the chart-and-legend case (9-36) was split. (3) Excluding other images' ink made the run take about 7 s per page (45 minutes per handbook) until it was rewritten as one coverage count per page. (4) A containment test failed on rounding noise (79.99999 vs 80). (5) Three of the new tests passed even with their fix removed. (6) The label fix made 4-9 lose its second panel (two panels 47 pt apart, joined before only through their axis labels); found on the contact sheet of the final run and fixed by adding neighbours a second time after the labels. (7) After Clara ran v5 her figures folder held 691 images: the old v4 folder was still there, and the extractor saved each new image as `1-1_p22.png` because `1-1.png` already existed (the suffix was meant only for a figure number printed twice). Now each run empties figures/ and unbound/ first, and the suffix is decided from the captions; a test runs the extractor twice into one folder.
- **How we caught it:** Clara's own review of the images, not the counts; drawing each problem page with its boxes; contact sheets of every crop that changed (37); timing each stage; removing each fix on purpose and re-running the tests.
- **What we kept / changed:** All fixes kept, each now guarded by a test that fails without it. Labels must be closer to this figure than to any other picture, and prose that mentions a figure is never a label. A 1 pt tolerance on containment.
- **Commit / PR:** branch `feature/P7-4-crop-fix`

### 2026-10-28 (afternoon) — upright sideways figures; 4-11, 7-47, 7-1/7-3
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Should figures be stored upright? Fix 4-11 (cropped) and 7-47 (maybe cropped). All other figures were judged good.
- **What came back:** The 12 sideways figures (landscape charts, caption reading bottom to top) are now saved upright, with the turn recorded as `rotation` in figures.jsonl. Text labels are recognised by their small font (8–9 pt; body text 10–11 pt, headings 12 pt). Ink belongs to the smallest piece covering it, and an image placed partly off the page or across both columns loses every contest. Two captions side by side define a column boundary that no merge crosses. A caption and its figure must overlap by at least 30 % of the narrower one. The saved image's margin stops at other figures as well as at the caption.
- **What was wrong with it:** (1) The first ink rule ("only ink no other piece covers") had cut the sky strip off 7-47, because a huge invisible image also covered it. (2) The first label fix took a 12 pt heading ("Slow-Speed Flight") into 4-11; two attempts based on distance and on the page's middle line broke 4-8, 4-9 and 8-5 instead, until the font size was used. (3) Re-running showed a new error in 7-3 (it took 7-1's panel through a 3 pt strip and a caption overlapping by 2 pt), and then a one-line sliver of 7-3 on the edge of 7-1. (4) Two rules added for 7-3 turned out to change nothing and were removed.
- **How we caught it:** Clara's review of 4-11 and 7-47; before/after contact sheets of the 13 crops that changed; drawing page 163 with its boxes; removing each rule on purpose (every remaining rule now has a test that fails without it).
- **What we kept / changed:** 22 tests. Counts unchanged (347/347, 3 flagged); 13 crops changed since the morning run, each checked.
- **Commit / PR:** branch `feature/P7-4-crop-fix`

### 2026-10-28 (evening) — Chunking: measurement, 200-word cap, chunker
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Measure paragraph and section lengths in FAA-H-8083-15B to choose the chunk size cap (SPEC 5.1), then write the chunker.
- **What came back:** `ingestion/chunk_text.py` (`measure` and `chunk` commands): 1,080 chunks, cap 200 words chosen by us from the measurement (median chunk 138.5 words; 15 paragraphs longer than the cap kept whole), with heading path, chapter, PDF and printed pages and the figures each chunk mentions. SPEC 5.1 updated (v1.1). A test file with one example test and a list of cases for us to write.
- **What was wrong with it:** (1) The first measurement found only 150 sections for 371 pages: it read whole text blocks, but in this PDF a heading often shares a block with the paragraph after it; reading line by line gives 577. (2) The table of contents and the Index were counted as paragraphs (one "paragraph" of 1,866 words). (3) Heading paths leaked across chapters (an Appendix A chunk was labelled with the last heading of chapter 11). (4) The chunker crashed instead of explaining when it found no text. (5) The example test passed even when the paragraph-joining rule was removed, because both halves still landed in the same chunk; it now checks the joined sentence.
- **How we caught it:** Comparing the section count with the size of the handbook; reading the longest paragraphs and a random sample of chunks; checking the heading path of the first and last chunk of every chapter; checking that 99.6 % of the body text ends up in chunks; removing the joining rule on purpose.
- **What we kept / changed:** All fixes kept. Tests: per brief 11.3 we write the chunker tests ourselves from the SPEC rules (one example given). Note: the 22 extractor tests were drafted by Claude from failure cases we found and checked by removing each fix; we reviewed them and can explain each one.
- **Commit / PR:** branch for the chunking ticket

### 2026-10-30 — P7-16: embedding baseline (bge-small-en-v1.5), no database
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Explain, then (after approval) build a database-free baseline: embed the 1,080 chunks with BAAI/bge-small-en-v1.5 and measure Hit@1, Hit@5 and MRR on evaluation/questions.csv.
- **What came back:** `evaluation/baseline_retrieval.py` with `embed` and `evaluate` commands (handbook id and model name are arguments). Vectors are normalized, chunks are embedded from `embed_text` in chunks.jsonl order, saved as `chunk_embeddings_<model>.npy` (in data/, not committed). A chunk is relevant if it cites the expected figure (primary) or covers the expected printed page (secondary); reported separately, with and without BGE's query prefix, with a per-question listing. `sentence-transformers>=3` added to requirements.txt and installed in .venv (6.2.0, torch 2.15 CPU). Results in `evaluation/baseline_results_BAAI_bge-small-en-v1.5.txt`.
- **Results (23 answerable questions, figure rule, with prefix):** Hit@1 0.609, Hit@5 0.783, MRR@5 0.688 (MRR over the full ranking 0.701). Page rule: 0.478 / 0.696 / 0.567. Without the prefix the figure rule gives 0.565 / 0.783 / 0.667. Questions that cannot hit: 0 under the figure rule; 1 under the page rule (Q001: no chunk covers page 1-3). Longest chunk 405 tokens, under the 512 limit.
- **What was wrong with it / limits:** (1) Misses are mostly far down the ranking: Q020 rank 466, Q018 rank 52, Q008 rank 18, Q016 rank 10, Q011 rank 9. (2) The two no-answer questions score 0.585 and 0.648 at best, and the lowest answerable top-1 score is 0.631 (Q018), so a single score threshold would not separate them. (3) With 23 questions one question moves a metric by about 4 points; the prefix difference (0.609 vs 0.565 Hit@1) is one question. (4) This is a text-only proxy for the figure metrics of SPEC 5.3, which are defined on figures judged by people; figure documents are not included. (5) Tests were added afterwards (see the follow-up below). (6) Embedding 1,080 chunks took about 7 minutes on CPU, and the first pip install of torch took over 10 minutes.
- **How we caught it:** Checked that every question's figure is cited by at least one chunk before the run; compared token lengths with the model limit; read the per-question top-1 chunk and heading for each miss.
- **What we kept / changed:** Everything kept. Nothing committed or pushed yet.
- **Commit / PR:** branch `feature/P7-16-embedding-baseline` (not committed)
- **Follow-up (same day): tests and write-up.** Added `tests/test_baseline_retrieval.py` (14 tests for `is_relevant`, `first_hit_rank` and `summarize`, on small made-up chunks and rankings with answers worked out by hand) and a "Baseline v1" section (3.1) in `docs/EVALUATION.md` with the setup, relevance rule, results table, worst misses, no-answer scores and the 23-question caveat. Mutation check: 16 deliberate breaks (5 in `is_relevant`, 4 in `first_hit_rank`, 7 in `summarize`, e.g. rank counted from 0, ranking order ignored, rank 5 excluded from the top 5, MRR divided by hits instead of questions); every one made a test fail, and the file was restored byte for byte afterwards. Problems on the way: (1) my restore step rewrote the file with Windows line endings (8,305 to 8,494 bytes); noticed because `diff` showed every line changed, and fixed by copying the saved original back. (2) In the first draft of the EVALUATION table I filled the "where the answer is" column from an unlabeled list and had Q011's cell wrong (it is Turns > Steep Turns > Unusual Attitude Recovery Protection, pp. 7-56 to 7-58) and Q018's heading cut short; both were checked against chunks.jsonl and corrected. The explanations of why each question missed are our reading of the returned chunks, not tested.

### 2026-10-31 — P7-16: figure documents (SPEC 5.1) vs the chunk baseline
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Plan, then (after approval) build one search document per figure (heading + caption + referencing paragraphs), embed it with the same BGE model, and measure figure-level Hit@1, Hit@5 and MRR on the 23 answerable questions; compare with the chunk baseline (EVALUATION 3.1). Reuse the tested scoring functions. If a figure has no referencing paragraph and its page has chunks with different headings, leave the heading empty. Keep an ablation. Mutation-check the tests. Note the different candidate pools and that the questions were written while viewing each figure.
- **What came back:** `evaluation/figure_retrieval.py` (`embed` and `evaluate`, same arguments as the baseline). Each document carries `figure_mentions = [figure_number]` and `printed_pages`, so `first_hit_rank`, `summarize` and `table` from `baseline_retrieval.py` are used unchanged. Four document variants (full, caption + paragraphs, heading + caption, caption). `tests/test_figure_retrieval.py` (32 tests for `unique_heading`, `heading_for`, `document_text`, `build_documents`). EVALUATION.md section 3.2. Results in `evaluation/figure_results_BAAI_bge-small-en-v1.5.txt`.
- **Results (figure rule, with prefix):** chunks 0.609 / 0.783 / 0.688 (Hit@1 / Hit@5 / MRR@5) → figure documents 0.652 / 0.870 / 0.743. Without the prefix: 0.565 / 0.783 / 0.667 → 0.696 / 0.870 / 0.762. Ablation: caption + referencing paragraphs is the best variant (0.696 / 0.913 / 0.775); adding the heading lowers Hit@1 in both comparisons. Q006 got worse (rank 1 → 107); 8 questions improved.
- **What was wrong with it / limits:** (1) The first heading lookup (whole referencing paragraph found in a chunk) left 104 of 347 figures without a heading; the cause is that in figures.jsonl the heading is often glued to the front of the paragraph. We saw it in the empty-heading count, checked one case (Figure 1-1), and added a second try with the last 100 characters (16 left without). The first full run and embedding used the 104 version and had to be redone. (2) The first mutation run for the mutation script gave "NOT FOUND" for two mutations (the shell turned `\\n` into a newline) and, once, 29 "KILLED" while the test file itself was failing (a test string was 98 characters instead of more than 100); the result was only trusted after the unmutated tests passed. (3) The first test version let two mutations survive (no whitespace squash on the chunk; page-fallback joiner), a third one after the tail change (tail only, without trying the whole paragraph first); each got a test. An `if found: break` I had added turned out to be an equivalent mutation (no test could fail) and was removed. (4) First `embed` was started with the system Python (no sentence-transformers); the project's .venv was needed. (5) 2 documents are over the 512-token limit and are cut off. (6) Not like-for-like with 3.1: 347 figures vs 1,080 chunks, and the questions were written while looking at each figure's caption and paragraph, which may favour figure documents; both are written in 3.2. With 23 questions all differences are one to three questions.
- **How we caught it:** Counting figures without a heading; printing the first referencing paragraph of a figure without a heading; comparing per-question ranks with the chunk baseline; mutation check of the new functions: 29 deliberate breaks (4 in `unique_heading`, 12 in `heading_for`, 6 in `document_text`, 7 in `build_documents`), every one made a test fail in the final run; the script restored `figure_retrieval.py` and `cmp` showed it identical to the saved copy.
- **What we kept / changed:** Everything kept, as the SPEC 5.1 composition (full document) is the reported main row, with the ablation next to it. No decision yet on whether to drop the heading. Nothing committed.
- **Commit / PR:** branch `feature/P7-16-figure-documents` (not committed)

### 2026-10-31 — P7-20: thin end-to-end search slice (API + one page), no database
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Plan, then (after approval) build a thin search slice on the existing files of FAA-H-8083-15B and the baseline v2 figure documents: `retrieve(query, k)` with a no-answer rule, a FastAPI app (`/search`, `/figures/{id}/image`, `/health`), one plain HTML+JS page, tests with a mutation check. All data access behind one function so the pgvector work can replace it. The page must show the text "No adequate answer found in the handbook" clearly and nothing else in that case.
- **What came back (each file in plain English):**
  - `backend/retrieval.py`: `load_index()` is the only function that reads files (figures, chunks, the saved embeddings, the handbook name); `retrieve()` turns the question into a vector with the same model and query prefix as the evaluation, takes the k closest figure documents by dot product, and returns them, or returns no results with the reason `no_adequate_answer` when the best score is under `THRESHOLD`. It imports `build_documents`, `load_jsonl`, `paths`, `QUERY_PREFIX` and `load_model` from `evaluation/`, so the document text is the one that was evaluated; `evaluation/` is unchanged.
  - `backend/app.py`: FastAPI. `/health` says ok; `/search?q=` (q required, not blank, at most 500 characters; optional k 1 to 20) returns what `retrieve` returns; `/figures/{id}/image` sends the PNG of a figure, taking the file path from the index and never from the URL; `/` serves the page.
  - `frontend/index.html`: search box and result cards (image, caption, passage, "Instrument Flying Handbook, page 3-4"); on a narrow phone screen it is one column. When the answer is "no adequate answer" it shows only a red box with the text "No adequate answer found in the handbook". Handbook text is inserted as text, never as HTML.
  - `tests/conftest.py`, `tests/test_retrieval.py`, `tests/test_app.py`: 24 tests (see below). `requirements.txt`: `fastapi` (the web framework that defines the endpoints), `uvicorn` (the server that runs it), `httpx` (the HTTP client FastAPI's test client needs, so tests call the API without a server).
- **THRESHOLD = 0.65 is NOT validated.** It was chosen by reading the scores of the same 23 answerable and 2 no-answer questions (Q001 to Q025) that the tests then check, so the tests passing says nothing about how it works on new questions. It rests on two no-answer questions (best scores 0.580 and 0.626) and the margins are tiny: the lowest correct top-1 score is 0.653 (Q017), 0.003 above the line, and Q018 (0.605, already a miss at rank 8) is below it. Wrong top-1 results score high too (Q006 0.748, Q020 0.767), so a threshold cannot catch wrong answers. It must be re-set on a separate question set with many more no-answer questions. The constant is marked provisional in the code and tested only at its boundary, not as a quality claim.
- **Tests:** 3 known questions return the expected figure first with the right printed page, handbook and caption (Q003 to 3-9, Q021 to 5-40, Q019 to 11-18, chosen for margin: top-1 score 0.84 to 0.91); the two no-answer questions return empty results with the reason; boundary tests on a made-up index (just under the threshold rejected, equal accepted; best-first order; k respected; the decision uses the best score); API status codes (200 health, search and image; 422 for missing, empty or blank q and k = 0; 404 for unknown and traversal-style ids; 200 with the reason for a no-answer question; the page contains the no-answer text). Last full run before adding the 24th test: 23 passed in about 4 minutes (most of it loading torch and the model; the data-only tests take seconds).
- **Mutation check (9 deliberate one-line breaks, each followed by a byte-for-byte restore check):** killed: threshold `<` to `<=`; `<` to `>`; threshold applied to the last of the top k instead of the best; ranking ascending; k ignored; unknown image id no longer a 404; blank q accepted; printed page replaced by the PDF page. **One survived the first time:** building the image path from the URL id instead of the index. The traversal tests did not catch it because the route does not accept "/" and ".png" is appended, so no file is found anyway; the check only matters for a file that exists on disk but is not in the index. We added a test for exactly that case (3-9 removed from the index while figures/3-9.png exists) and the same mutation is now killed. A tenth idea (passage from the last instead of the first referencing paragraph) was not tested: no test checks the passage text.
- **What was wrong with it / limits:** (1) My first attempt to write the files with shell here-documents failed with a quoting error and wrote nothing; I used the file-writing tool instead. (2) The first draft of the mutation script passed two `-k` filters to pytest, of which only the last counts; fixed before the run. (3) No test checks the passage text or the six figures with no referencing paragraph (empty passage; the page then shows the caption and source only). (4) The first request loads the model and the data (several seconds), later ones are fast. (5) The page was not opened in a browser or on a phone yet; only the API and the served HTML text were tested. (6) SPEC 2.5 says React for the frontend; this slice is plain HTML+JS as asked, and the SPEC is not changed. (7) The image endpoint serves PNGs in full size; the thumbnails of NFR-001 are not done.
- **How we caught it:** Reading the scores of the earlier evaluation before choosing the threshold (which also showed how thin the margin is); the mutation check found the weak image test.
- **What we kept / changed:** Everything kept. Nothing committed or pushed.
- **Commit / PR:** branch `feature/P7-20-search-api` (not committed)

### 2026-11-01 — P7-20 fix: the API sent the server's file path to the browser
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Stop returning `image_path` in the results of `retrieve()` (the browser only needs `image_url`), after searching `frontend/` and `tests/` for every use; keep `load_index` and `image_path_for` as they are; mutation-check our own tests in `tests/test_retrieval_own.py`; run the whole suite.
- **The problem:** `GET /search` returned `image_path`, the path of the PNG file on the server's disk, to every browser. That leaks the server's folder layout (and with it the user name and the location of the data), and nothing in the page used it. **It was found by a line-by-line code review before the defence, not by the tests**: no test looked at which keys the results contain, and the page ignores the extra key, so everything passed.
- **What changed:** One line removed from `backend/retrieval.py` (`retrieve()` no longer puts `image_path` in a result). `image_path` is still used inside `load_index` and `image_path_for` to find the file. Searching the repo found no other use of it in a result: the frontend uses `image_url` only, and the tests only put `image_path` in made-up index documents. New test `test_results_do_not_contain_the_server_file_path` in `tests/test_retrieval.py` (no `image_path` key, the file name does not appear anywhere in a result, `image_url` starts with `/figures/`).
- **Mutation check:** (a) our `tests/test_retrieval_own.py` (2 tests, at scores 0.64 and 0.66): threshold `<` to `>` KILLED; a wrong printed page returned from `retrieve()` KILLED; threshold `<` to `<=` **SURVIVED** (no test at exactly 0.65, so the boundary is not covered by that file); printed page changed in `load_index` (PDF page instead of printed page) **SURVIVED** (that file uses a made-up index and never calls `load_index`). (b) The `<=` survivor is KILLED by `test_score_equal_to_threshold_is_accepted` in `tests/test_retrieval.py` (checked). For the `load_index` survivor we did not repeat the break against the real-index tests; they pass in the full suite but we have not shown that they would catch it. (c) Putting the `image_path` line back: KILLED by the new test. Each break was undone and `backend/retrieval.py` was compared byte for byte with the saved copy (CRLF kept).
- **Full suite:** 103 passed in about 3 minutes (the 100 of before, plus the new test and the 2 tests of `test_retrieval_own.py`).
- **What we kept / changed:** All kept. `tests/test_retrieval_own.py` is not changed. Nothing committed or pushed by this step.
- **Commit / PR:** branch `feature/P7-20-search-api` (not committed)

### 2026-11-01 — P7-14: Docker + pgvector; README command failed in PowerShell
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** P7-14 only: `docker-compose.yml` with the pgvector image, credentials in an untracked `.env`, a committed `.env.example`, a README section, check the image tag, run `docker compose up -d` and `CREATE EXTENSION vector;`.
- **What came back:** `docker-compose.yml` (`pgvector/pgvector:0.8.7-pg17`, named volume `p7_pgdata`, healthcheck, port bound to 127.0.0.1), `.env.example`, a README "Database" section, and one line `!.env.example` in `.gitignore`. The tag was checked on the Docker Hub API (it exists for amd64 and arm64). The container became healthy and `CREATE EXTENSION vector` gave version 0.8.7.
- **What was wrong with it:** (1) **The README command worked in bash but failed in PowerShell.** I wrote `docker compose exec db sh -c 'psql ... -c "CREATE EXTENSION IF NOT EXISTS vector;"'` and tested only the bash form. Windows PowerShell 5.1 strips the inner double quotes when it passes the argument to a program, so psql received only `CREATE` (`ERROR: syntax error at end of input`). The README is meant to be followed in PowerShell. **It was found by Clara when she ran the command, not by me.** (2) The first run failed because a PostgreSQL already installed on Windows (PID 8124) held port 5432, although we had said Postgres was not installed on Windows; the container now uses host port 5433. I did not touch that server. (3) `.gitignore` had `.env.*`, which would have ignored `.env.example` too, so it could not have been committed. (4) Docker Desktop was not running; my first attempt to start it from bash failed because the shell expanded `$env:LOCALAPPDATA` itself, and the wait loop kept running until I stopped it.
- **How we caught it:** (1) Clara running the README line in PowerShell. (2) The Docker error text and `Get-NetTCPConnection`. (3) `git status` did not list `.env.example`; `git check-ignore -v` showed the rule.
- **What we kept / changed:** README now uses `"CREATE EXTENSION IF NOT EXISTS vector;" | docker compose exec -T db sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB'` (the text goes through stdin, so no quoting is needed). I ran exactly this line in PowerShell: exit code 0, `CREATE EXTENSION` and the notice that the extension already exists (it had been created by my first manual test). It was not run on an empty database in PowerShell, only on one where the extension already existed, so the "creates it" case was shown earlier in bash only. The extension is not yet created by a migration; that is for P7-15 (Alembic).
- **Commit / PR:** branch `feature/P7-14-docker-pgvector` (not committed)

### 2026-11-01 — P7-15 step 1: schema as plain SQL + migrate.py (plan said Alembic; replaced)
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Design, then (after approval) create the tables documents, chunks, figures and figure_refs for pgvector, with the unknown-licence rule (BR-001), and run the migration on an empty database. The Jira ticket names Alembic.
- **Plan change.** My plan, written from the Jira ticket, used **Alembic and SQLAlchemy** (with psycopg and pgvector). Clara and Mia decided **not to use them**: they are not in the brief or the SRS, and the project rule is no unnecessary technologies (each one has to be explained at the defence). They are replaced by plain SQL files in `db/migrations/` and a short script, `ingestion/migrate.py`, that applies the numbered files in order with psycopg, records them in `schema_migrations` (file name and checksum) and is safe to re-run. The only new dependencies are `psycopg[binary]` (the PostgreSQL driver) and `pgvector` (lets psycopg send and read the `vector` type; first used by the loader). The Jira ticket and the branch name (`feature/P7-15-alembic-loader`) still say Alembic.
- **What came back:** `db/migrations/001_init.sql` (extension; tables documents, pages, figures with a generated `chapter` column, figure_refs, chunks; views `searchable_figures` and `searchable_chunks`), `ingestion/migrate.py`, two lines in `requirements.txt`, README lines. Run on a freshly created empty database: `applied 001_init.sql`; second run: `nothing to apply`; the extension `vector` 0.8.7 was created by the migration itself.
- **`pages` table.** The extracted files contain no page text. `pages.text` is therefore NULL for now. `pdf_index` and `printed_number` are available (the inspector's `data/inspect/<id>_pages.csv`, 371 rows, empty printed number on front matter), but the loader has not been written yet.
- **What was wrong with it:** (1) **`migrate.py` hung on its second run.** The cause was not my logic: connecting to `localhost` took 10 s or more, because Windows tries IPv6 first and the container listens on IPv4 only (`127.0.0.1`). The first run had worked by luck. It was only seen because the second command I ran did not return; `faulthandler` showed the wait was inside `psycopg.connect`. Fixed: default host `127.0.0.1`, `connect_timeout=10` (so a stall now becomes an error), and a README note. (2) My first attempt to write both files with one shell here-document failed with a quoting error and wrote nothing (the same failure as on 2026-10-31); I used the file-writing tool. (3) My plan's `searchable` rule would not have been visible to a reader of the table alone; it is a generated column plus two views, and **nothing forces search code to use the views**, so that has to be tested when the search queries are written. (4) I first wrote the `finally` branch of `migrate()` so that it could leave a failed transaction open before unlocking; it now rolls back first.
- **How we checked it:** A rolled-back transaction with three documents: unknown licence (loaded) is not visible in the view, known licence and loaded is, known licence but still `loading` is not; a blank licence `'  '` is refused by the CHECK; a 3-dimension vector is refused (`expected 384 dimensions, not 3`); the `chapter` of `4-12` is `4`. After the rollback the tables were empty. Editing an applied migration file is refused by `migrate.py` (tested on a temporary copy). **Not tested:** `migrate.py` has no automated test yet (it needs a database); a migration that fails half-way (it should roll back that file only) was not tried; no loader exists yet.
- **What we kept / changed:** All kept. No vector index (exact search is enough for 347 and 1,080 rows; an approximate index could change the ranking we measured). `unbound_regions` left out (QA-queue ticket). The Docker volume was deleted and recreated to get a truly empty database; it contained no tables, only the extension I had created by hand in P7-14.
- **Commit / PR:** branch `feature/P7-15-alembic-loader` (not committed)

### 2026-11-01 — P7-15 step 2: the loader (ingestion/load_db.py) and its tests
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** First a test that a migration failing halfway rolls back only that file; then a loader that reads the extracted files of one handbook, refuses files whose row counts disagree, loads in batches safely to re-run, checks the counts before setting 'loaded', has `--reset`, turns an empty or "unknown" licence into NULL, stores image paths as relative keys; tests on a separate database; run on FAA-H-8083-15B. `load_index()` in `retrieval.py` is NOT changed yet.
- **What came back (each file in plain English):**
  - `ingestion/load_db.py`: reads the handbook's files (handbooks.csv, the raw .meta.json, the pages CSV, figures.jsonl, chunks.jsonl, the two .npy files) and checks them before touching the database (vector rows = jsonl lines, 384 columns, retrieval date present). Then it writes the documents row with status 'loading', inserts pages, figures, references and chunks in batches of 200 (each batch committed; rows already there are skipped), compares the counts in the database with the files, and only then sets 'loaded'. On any error or mismatch it sets 'failed'. `--reset` first deletes the handbook's rows.
  - `tests/test_load_db.py` (33 tests) and `tests/test_migrate.py` (4 tests): a small made-up handbook (3 figures, 3 references, 4 chunks, 5 pages, random vectors) written to a temporary folder, loaded into a temporary database that is created and dropped by the test run (`tests/conftest.py` fixtures; skipped with a message if Postgres is not running). The real handbook and the real database are not used by the tests.
  - `tests/conftest.py`: three new fixtures (temporary database, empty database, connection with the real migration applied and tables emptied).
- **Real run (FAA-H-8083-15B):** loaded in about 18 s; 1 document, 371 pages, 347 figures, 401 references, 1,080 chunks; status loaded, searchable; the two views return 347 and 1,080 rows; all 347 image keys look like `FAA-H-8083-15B/figures/…png`, none absolute; vectors have 384 dimensions; running it again gave the same counts. Full test suite: 141 passed (about 2.5 minutes).
- **What was wrong with it:** (1) My first "failed load" test did not test the database at all: it put `None` in a paragraph text, which crashed `build_documents` while reading the files, before any database call (status was None, not 'failed'). Fixed by using a null `pdf_page`, which only the database refuses. (2) In the first stored-values test I looked for the figure mention on chunk c0002 but my made-up data put it on c0001 (test error). (3) The first mutation run found a real gap: no test failed a later batch, so keeping earlier batches was untested ("commit each batch" could be removed without any test failing). Added a test with a batch size of 1 and a bad third chunk. (4) My mutation script had two typing mistakes (a wrong search string, and `load_db.py` written with LF line endings while the script expected CRLF), so 5 mutations were first reported 'not found'; I fixed the script and ran them again. (5) The batch size was bound as a default argument, so a test could not change it; it is now read when called. (6) The README of P7-14 and migrate.py use 127.0.0.1 because `localhost` stalls ~10 s on this PC (see the earlier entry); the tests use the same connection string.
- **Mutation check (25 deliberate one-line breaks, 20 in `load_db.py` and 5 in `migrate.py`, each followed by a byte-for-byte restore check):** 24 killed (e.g. ON CONFLICT removed, count check removed, 'failed' never set, "unknown" not treated as NULL, licence not stripped, absolute or '..' image path allowed, --reset ignored, vector row count or size not checked, reference position from 1, needs_review always false, image key without the handbook id, retrieval date not required, empty printed page kept as '', each batch not committed, migration checksum check removed, applied files re-applied, files applied in reverse order, line endings changing the checksum). **1 survived: 'no transaction per file' in `migrate.py`. It is an equivalent mutation:** the `finally` block of `migrate()` rolls the half-applied file back anyway, so no test can see the difference; the code with `conn.transaction()` is kept because it states the intention.
- **What we could NOT verify:**
  - **Resume trusts rows that already exist.** Rows are skipped, not updated. If figures.jsonl or chunks.jsonl changed after a first load and `--reset` is not used, old rows stay and the counts can still match, so the new content would not arrive. Only the licence and the document metadata are updated on a re-run. Tested (test_reset_deletes_the_old_rows_and_loads_again) but not prevented; there is no check of the file hash.
  - **A re-run makes the document unsearchable while it runs** (status goes back to 'loading'); not tested under load, and nothing stops a search at that moment because search does not read the database yet.
  - The loader was run once on the real handbook, on an empty tables, on this PC, with a Docker database on port 5433. A kill in the middle of the real run (the real resume case) was not tried; resuming is tested only with the small made-up handbook and with an error, not with a killed process.
  - `needs_review` is stored as true/false: the reason text of the extractor ("crop contains a body paragraph") is lost.
  - `pages.text` is NULL for all 371 pages (no page text exists in the extracted files). Page 371 has no printed number (empty in the inspector CSV).
  - The pages CSV comes from `data/inspect/` (the inspector output), not from `data/extracted/`; if it is missing the loader stops with a message.
  - The vectors in the database are the files' vectors; we compared dimensions and a self-distance (0.0), not that a database search returns the same ranking as `retrieve()` today. That check belongs to the next step (changing `load_index()`), which is not done.
  - The unknown-licence rule is enforced by the views; the tests prove the views hide such a document, but nothing prevents future code from reading the tables `figures` or `chunks` directly.
- **What we kept / changed:** Everything kept. Nothing committed or pushed. `retrieval.py` and the search API are unchanged.
- **Commit / PR:** branch `feature/P7-15-alembic-loader` (not committed)

### 2026-11-02 — P7-22: search reads from PostgreSQL (retrieval.py), equivalence with the file-based search
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Replace `load_index()` and `rank()` so that search reads from the database through the `searchable_figures` view only; keep `retrieve()`, `THRESHOLD`, `app.py` and the page unchanged; connection from the same environment variables as the loader (127.0.0.1); score = 1 - cosine distance; prove that the top-5 ids and scores equal the file-based ones for every question in `evaluation/questions.csv`; show Hit@1 / Hit@5 / MRR next to EVALUATION.md 3.2; add a test that a document with an unknown licence returns nothing from `retrieve()`.
- **Decision asked of Clara (and answered):** the passage shown in a result (first paragraph that cites the figure) exists only in the raw table `figure_refs`; `searchable_figures` has no such column and `search_text` cannot be split reliably. Clara chose a new view, so search still reads views only.
- **What came back (each change in plain English):**
  - `db/migrations/002_searchable_figure_refs.sql`: a new view `searchable_figure_refs` = the citing paragraphs, but only of documents that are searchable (known licence, fully loaded). Same rule as `searchable_figures`. Applied to the development database with `ingestion/migrate.py`.
  - `backend/retrieval.py`: `load_index()` now asks the database for a description of every searchable figure (number, caption, page, image key, first citing paragraph, handbook title) and keeps it in memory; it holds no vectors. `rank()` sends one SQL query: the figures ordered by `embedding <=> question`, score `1 - distance`, ties broken by id. The connection string comes from `ingestion/migrate.py` (`connection_string()`), i.e. `POSTGRES_*` from the environment or `.env`, host 127.0.0.1. `retrieve()`, `THRESHOLD`, `embed_query()` and `app.py` are not changed. `image_path_for()` changed by one word (`.documents.values()`), because documents are now a dictionary keyed by the database id.
  - **File-based version removed, not kept as a fallback.** Keeping it would need a second index type, a switch and numpy ranking inside `retrieval.py`, which is not small, and a silent fallback could hide a database that is down. Git history has it. The comparison script below recomputes the old ranking from the files on its own.
  - `evaluation/compare_db_files.py`: for each question, top 5 from the files (dot product) vs from the database; prints both and the Hit/MRR numbers.
  - Tests: `tests/test_retrieval_db.py` (new; a known-licence control, unknown licence "unknown"/"Unknown"/empty returns `{"results": [], "reason": "no_adequate_answer"}`, a licence removed AFTER the index was built still returns nothing, a `failed` document returns nothing, the SQL mentions only the two views, score = 1 - cosine, and the 25-question equivalence test); `tests/fake_index.py` + an autouse fixture in `conftest.py` so the boundary tests (scores exactly at/near 0.65) still use an in-memory index; `real_index` now loads from the database and skips with a message if PostgreSQL is not running.
- **Result:** all 25 questions give the same 5 figure ids in the same order; the largest score difference is 1.7e-07 (limit 1e-6). Database metrics over the 23 answerable questions: Hit@1 0.652 (15/23), Hit@5 0.870 (20/23), MRR@5 0.743 — identical to EVALUATION.md 3.2 (full document, with prefix). Also compared the complete `retrieve()` output of the old code (taken from git) with the new for the 25 questions: caption, passage, page, handbook, image URL equal; image paths of all 347 figures equal.
- **What was wrong / surprising:** (1) The "views only" rule could not be met as written: the passage is in `figure_refs` (see above), found by reading the loader and schema before coding. (2) My first plan for the test helper changed `Index`, which broke `tests/test_retrieval_own.py` (3 failures: `psycopg.ProgrammingError: missing "=" ...`, because the fake index was passed to the database ranking). The full run found it, not my targeted runs. Fixed by one shared fake index; both files now use it. (3) The existing boundary tests in `test_retrieval.py` had to be edited (they built `Index(docs, vectors, handbook)`), so "existing tests still pass" is true after this edit, not untouched.
- **What we could NOT verify / limits:** `load_index()` is cached for the life of the process: after loading a new handbook the server must be restarted, otherwise a result for a new figure raises a KeyError (500). Hiding is not affected: the ranking asks the view each time (tested). One new database connection per search (no pool): fine here, not measured under load. `Index.handbook` is one title for all results; with several handbooks loaded it would be wrong (as before). No vector index, so the search is an exact scan of 347 rows; timing was not measured. The equivalence was run on this PC with the model and files that exist here; the database vectors are the same files, so this proves the SQL and mapping, not the quality of the model. The threshold is still PROVISIONAL.
- **Commit / PR:** branch `feature/P7-22-search-from-db` (not committed)

### 2026-11-02 — P7-24: React search page (Vite + React) replaces the HTML prototype
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Build the React search page of SPEC 2.5 in `frontend/`: one box and a button, results with image, caption, passage, handbook and printed page, the red "No adequate answer found in the handbook" message, states for loading, error and empty query, phone and desktop width; Vite proxy in development; FastAPI serves `frontend/dist` at `/`. Plan shown and approved before any code.
- **What came back (each change in plain English):**
  - `frontend/package.json`, `vite.config.js`, `index.html`, `src/main.jsx`, `src/App.jsx`, `src/ResultCard.jsx`, `src/styles.css`: the page. `App.jsx` keeps one status (idle, empty, loading, error, no-answer, results) and calls `/search?q=...&k=5`; a newer search cancels an older one. Only 4 packages (react, react-dom, vite, the React plugin); `package-lock.json` is kept.
  - `backend/app.py`: `/` returns `frontend/dist/index.html`, `/assets` serves the built files; if there is no build, `/` answers 503 with the command to run. `/health`, `/search`, `/figures/{id}/image` unchanged.
  - `tests/test_app.py`: the old page test (it looked for text of the old HTML) is replaced by one test with a fake `dist` folder, plus one for the 503 case.
  - `.gitignore` (`dist/`), README (dev and build commands, Known limitations), old `frontend/index.html` removed in the last step.
- **What was wrong / surprising:** an older `uvicorn` of this project was still running on port 8000 with the previous, file-based code (its answers contained an absolute `image_path`). My first proxy check went to that old process. I could not stop it (the stop was refused), so the new code was checked on port 8001.
- **What we could NOT verify / limits:** the page was not opened in a browser and not tested at 360 px (only built, and its files and the API behind it checked with curl and pytest); the loading, error and empty-query states are not covered by an automated test (no frontend test tool was added); the low-confidence notice of FR-002 is not built (TODO in README).
- **Commit / PR:** branch `feature/P7-24-react-search` (not committed)

### 2026-11-04 — P7-18: the inspector's gap list for FAA-H-8083-25C was misleading
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Ingest the second handbook (FAA-H-8083-25C) with the existing pipeline and compare the figure count with the handbook's own list of figures, chapter by chapter.
- **What came back:** `ingestion/inspect_pdf.py` printed "Numbering gaps" such as "ch.6: missing [25 ... 34] ...", "ch.10: missing [12 ... 21] ..." next to 494 captions, which looks like about 90 missing figures. Claude then wrote a second comparison (captions against the "Figure X-Y" references in the body text), which showed one more long gap in chapter 4 (4-9 to 4-51).
- **What was wrong / surprising:**
  - The long gaps are **not** missing figures. Two captions are mis-numbered **in the handbook itself**: "Figure 6-48" is printed on page 7-40 (the text calls it 7-48, deicing boots) and "Figure 10-31" is printed on page 11-26 (the text calls it 11-31, crosswind chart). A gap list that looks at the highest number turns each of them into a run of 20+ "missing" figures. The chapter-4 run came from one stray sentence that says "Figure 4-51" (PDF page 137), which does not exist.
  - Two different causes produce the long runs, and the two comparisons see different ones. The inspector (captions only) shows the chapter 6 and chapter 10 runs, caused by the two mis-numbered captions. The comparison against the body text shows the chapter 4 run, caused by a reference to a figure that does not exist, and the numbers 7-48, 10-32 and 11-31, which are mentioned in the text but have no caption under that number. Neither list says by itself which case it is; the printed-page prefix did.
  - The real extraction misses were 8 figures whose caption shares one text block with a neighbour's caption (1-1, 1-22, 5-8, 5-40, 7-8, 9-4, 14-2, 17-24). The gap list showed them as short gaps ("ch.1: missing [1, 22]") that are easy to overlook among the long ones. The inspector reads captions block by block, like the extractor did, so its caption count (494) is also 8 short. It was not changed.
- **What we kept / changed:** The extractor was fixed (see docs/EVALUATION.md section 1.4). The inspector's gap list is kept, but it must not be read as a count of missing figures. The check that works: for each gap, look at the printed-page prefix of the nearest captions and at the text references.
- **What we could NOT verify:** that no other figure hides behind a mis-numbered caption. Only 2 of 494 captions have a number whose chapter differs from the page's chapter, but a mis-numbering inside the same chapter would not show.
- **Commit / PR:** branch `feature/P7-18-second-handbook` (not committed)

### 2026-11-04 — P7-18: Claude copied the sample CSV to the Desktop without being asked
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Draw 20 random figure-caption pairs of FAA-H-8083-25C for a manual check (`ingestion/sample_check.py draw`, seed 7).
- **What came back:** The script wrote `check_sample.csv` and `check_sample.html` in `data/extracted/FAA-H-8083-25C/`. In the next command Claude also copied the CSV to the Desktop (`Desktop/check_sample_FAA-H-8083-25C.csv`). Nobody asked for a copy, and the task already said where the file belongs (the project).
- **What was wrong:** an action outside the project folder that was not requested, done as a convenience. Claude noticed it in the same turn, deleted that one copy by name (nothing else on the Desktop was touched) and said so in its report to Clara.
- **What we kept / changed:** Only the files inside `data/extracted/FAA-H-8083-25C/`. Rule for next time: write only where the task says; give the path instead of copying.
- **Commit / PR:** branch `feature/P7-18-second-handbook` (not committed)

### 2026-11-05 - P7-18: manual sample check of FAA-H-8083-25C (AI pre-check, confirmed by Clara)
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Fill the 20-pair sample (`evaluation/check_sample_FAA-H-8083-25C.csv`) with the judgements: caption, page and image.
- **What came back:** Claude looked at all 20 images next to their captions and checked by script that each caption and printed page are on the stated PDF page. Result 20/20, 20/20, 20/20. Clara confirmed it and the note in the CSV says so ("AI pre-check by Claude, confirmed by Clara on 5 Nov").
- **What we could NOT verify:** the check is by an AI looking at pictures, then confirmed by a person; it is a spot check of 20 of 502 figures, not a proof. The 30 "body paragraph" flags and the 42 unbound regions are not covered.
- **Commit / PR:** branch `feature/P7-18-second-handbook` (not committed)

### 2026-11-05 - P7-25: every result showed the handbook of the first database row, and images were found by printed number
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Before starting the answer layer, read `backend/retrieval.py` with the second handbook (FAA-H-8083-25C) in mind.
- **What came back / how the bug was found:** Reading the code, not a failing test. `load_index_from()` stored one handbook name for the whole index (the handbook of the first row) and `retrieve()` put it on every result, so a 25C figure was shown as "Instrument Flying Handbook" (wrong provenance, BR-002). `image_url` and `image_path_for()` used the printed figure number ("3-1"), which now exists in both handbooks, so the first match was served.
- **Why the old tests missed it:** they all used ONE handbook (a fake index with a single `handbook` value, or the real database when only 15B was loaded), so "the handbook of the first row" and "the handbook of this figure" were always the same, and a printed number was always unique.
- **What we changed:** results now carry `id` (database id, the stable id), `handbook_id` and `handbook` (title) read per figure from the database; `image_url` is `/figures/{id}/image`; `image_path_for()` accepts only a database id; `Index` no longer has a single `handbook` field; the React list key uses `id`. `figure_id` stays the printed number for display. New tests in `tests/test_two_handbooks_own.py` (written first, 4 failed before the fix).
- **What we could NOT verify / still open:** three older tests fail, and they fail on the unchanged code too: `test_search_answerable_question`, `test_known_question_returns_expected_figure_first[Q003]` and `test_database_ranking_equals_the_file_ranking_for_every_question` (22 questions differ). The evaluation questions were written for 15B only; now that 25C is loaded, 25C figures compete (Q003 returns 17-7). The evaluation has to be redone for two handbooks. Also, for "four forces acting on an airplane" the top result is 15B figure 4-3 (0.812); 25C figure 3-1 (page 3-3) is rank 5 (0.687). That is the ranking, not the provenance bug. **Update (same day):** fixed without changing any expected value: `retrieve()` and `rank()` got an optional `handbooks` filter, and these 15B-only checks now use `handbooks=["FAA-H-8083-15B"]`; full suite 180 passed (EVALUATION.md 3.3).
- **Commit / PR:** branch `feature/P7-25-answer-layer`

### 2026-11-05 - P7-25 / P7-27: answer layer (Groq, citations, numeric guard)
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** `backend/answer.py` with `generate_answer(query, results)`, a versioned system prompt, `GET /answer`, a numeric guard (BR-004) and an extractive fallback, tested with a fake LLM.
- **What came back:** `backend/answer.py`, `backend/prompts/answer_system_v1.txt`, the `/answer` route, `tests/test_answer.py` (16 tests, no network) and the four `LLM_*` names (no values) in `.env.example`. The passage id is the database figure id. Before this, Claude first made the suite green by adding an optional `handbooks` filter to `retrieve()` / `rank()` (filter on `document_id`, not on the title column of the view) and by running the 15B-only checks with it.
- **What we could NOT verify:** the numeric guard checks digits only; a number written as a word ("four") is not checked. A sentence can still be wrong in meaning while every number and citation is valid. The prompt-injection test uses a fake LLM, so it proves that the output format is enforced by code, not that a real model resists the injection.
- **Real call (5 Nov, 20:40):** one request to Groq, model `openai/gpt-oss-120b`, mode `llm`, no fallback, 1.15 s. Question "what are the four forces acting on an airplane"; answer "The four forces acting on an aircraft are lift, weight, thrust, and drag. [55]". Id 55 = FAA-H-8083-15B figure 4-3, page 4-3; the cited passage says exactly this. Checked by Clara and Claude against the passage. One call on one question shows the pipeline works, not that answers are reliable: the reliability test on the evaluation set is P7-26.
- **Commit / PR:** branch `feature/P7-25-answer-layer`

### 2026-11-06 - P7-28: query log (FR-007)
- **Who:** Clara
- **Tool:** Claude
- **What we asked:** Log every question asked to `/search` and `/answer` with its time, latency and outcome (answered / no answer / error), in a table that the admin analytics page can read later (FR-007, UC-02 postconditions, UC-09).
- **What came back:** migration `db/migrations/003_query_log.sql` (table `query_log`, check constraints on endpoint, outcome and latency; only the error class name is stored, never the message), `backend/query_log.py` (`log_query()`; a failure to write the log never breaks the search), the two routes in `backend/app.py` timed and logged, and `tests/test_query_log.py` (10 tests with a fake retrieval and a fake LLM, on the temporary test database).
- **What was wrong, and how it was caught:**
  1. The first version forgot the existing tests: `tests/test_app.py` calls `/search` on the real database, so every test run would have written test questions into the real `query_log` and distorted the analytics. Caught by Claude when re-reading the change before handing it over, not by a failing test. Fix: `query_log.ENABLED`, switched off for all tests by `tests/conftest.py` and switched back on only in `tests/test_query_log.py`, pointed at the temporary database.
  2. The command Claude gave to read the log (`psql -U $env:POSTGRES_USER ...` in PowerShell) was wrong: those variables are in `.env`, not in the PowerShell session, so they would have been empty. Caught when Claude checked `docker-compose.yml` and `.env.example` before answering a question from Clara. Fix: run psql inside the container (`docker compose exec db sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB'`), where the variables exist.
- **Checked by hand (Clara, 6 Nov):** `python -m pytest -q` -> 190 passed. Server started, three questions asked in the browser; `query_log` shows "how to make bread" = `no_answer`, 0 results, 180 ms; "four forces acting on an aircraft" = `answered`, 5 results, 517 ms.
- **Found thanks to the log:** the first question after starting the server took 30,573 ms (the embedding model is loaded on the first question, not at start-up). That breaks NFR-001 (< 5 s) after every cold start. Not fixed in this change; to do: load the model at start-up.
- **What we could NOT verify:** no user is recorded yet (login does not exist; a later migration adds it). For a `no_answer`, `top_score` is empty because `retrieve()` does not return the score in that case. The error path was tested with fakes only.
- **Commit / PR:** branch `feature/P7-28-query-log`

### 2026-11-06 - P7-47: stored page images for "View source" (UC-07)
- **Who:** Clara
- **Tool:** Claude (code), Claude Code (running it on the local database)
- **What we asked:** Follow the SPEC as written: UC-07 step 3 says the system shows "an image of the original handbook page, rendered and stored at ingestion", with a link to the FAA PDF at that page. Data and API side only; the "View source" screen is Mia's (P7-39).
- **What came back:** migration `004_page_images.sql` (`pages.image_path`, view `searchable_pages`), `ingestion/render_pages.py` (resumable), `page_image_url` and `source_pdf_url` on every search result, `GET /figures/{id}/page-image`, `tests/test_page_images.py` (6 tests).
- **What was wrong, and how it was caught:** Claude first proposed dropping the stored image and keeping only the PDF link (our decision of 4 Nov), which contradicts the SPEC (tag `spec-v1`) that the brief says we are assessed against. Clara caught it by re-reading UC-07 in the SPEC. Fix: follow the SPEC; the PDF link is kept as the second half of step 3.
- **Checked:** 199 passed; 371/371 and 522/522 pages rendered; first result for "four forces acting on an aircraft" gives `/figures/55/page-image` and `...FAA-H-8083-15B.pdf#page=80`, HTTP 200.
- **What we could NOT verify:** that the page image shown is the right page for every figure (checked on one figure only); the `#page=N` link was not opened in a browser; the "View source" screen does not exist yet.
- **Commit / PR:** branch `feature/P7-47-page-images`


### 2026-11-06 - P7-17: evaluation run on the live search (`evaluation/run_eval.py`)
- **Who:** Clara
- **Tool:** Claude (writing the script and tests), Claude Code (running it on the local database)
- **What we asked:** A script that asks every question of `evaluation/questions.csv` to the live search, keeps the 5 returned figures, prepares the human relevance judgements of SPEC 5.3, and reports Hit@1, Hit@5, MRR@5, no-answer accuracy and the answerable questions refused by the threshold.
- **What came back:** `evaluation/run_eval.py` (`run` and `score`), `tests/test_run_eval.py` (9 tests, a fake index with two handbooks that both have a figure 3-1, so a figure from the wrong handbook must not count as a hit), the run `evaluation/runs/2026-11-06-25q/` and `evaluation/judgements.csv`.
- **How we checked it:** the "own" scope gives exactly the numbers of the offline baseline in EVALUATION.md 3.2 (0.652 / 0.870 / 0.743), computed earlier by a different script from the `.npy` files. Full suite 199 passed.
- **What was wrong, and how it was caught:** Claude Code's summary of the run said Q018 was "refused by the threshold" as if a correct answer had been lost. Reading `summary.md` showed that Q018's expected figure is not in the top 5 in either scope, so the refusal hid nothing. Corrected in EVALUATION.md 3.4.
- **What we could NOT verify:** the human metrics are empty (146 of 166 pairs not judged yet). The threshold is not validated (2 no-answer questions only).
- **Commit / PR:** branch `feature/P7-17-run-eval`

### 2026-11-06 - P7-48: low-confidence match (FR-002, FR-007)
- **Who:** Clara
- **Tool:** Claude (code), Claude Code (running the tests on the local database)
- **What we asked:** The third case of FR-002 ("match, low-confidence match or no match") so the interface can show a low-confidence notice (UC-02 A3, brief section 12), and the `low_confidence` outcome of FR-007 in the query log.
- **What came back:** a second threshold `LOW_CONFIDENCE_BELOW = 0.70` in `backend/retrieval.py`, marked PROVISIONAL (to be set on the 50-question run); `"confidence": "high" | "low"` on `/search` and `/answer` when figures are returned; migration `005_low_confidence_outcome.sql`; `tests/test_low_confidence.py` (10 tests).
- **What was wrong, and how it was caught:** the first version added `"confidence": None` to every `/answer` response. The existing test `test_answer_route_no_answer_does_not_call_the_llm` compares the whole response and failed (1 failed, 207 passed). Caught by running the full suite with Claude Code. Fix: the code, not the test: `confidence` is only present when figures are returned, the same rule as `/search`, so the no-answer response is unchanged for the interface.
- **Checked:** 217 passed (Clara, 6 Nov).
- **What we could NOT verify:** the value 0.70 is not justified yet; it only lets the notice be built. It must be set from the scores of the 50-question run and recorded in EVALUATION.md.
- **Commit / PR:** branch `feature/P7-48-low-confidence`

### 2026-11-06 - P7-49: compressed thumbnails (NFR-001)
- **Who:** Clara
- **Tool:** Claude (code), Claude Code (running the tests and the thumbnail script on the local database)
- **What we asked:** NFR-001 asks for a first results page in under 5 s on a 3G connection, with figures first shown as compressed thumbnails and the full-size image loaded on request. The full PNGs are about 200 KB each.
- **What came back:** `ingestion/make_thumbnails.py` (WebP, at most 480 px, quality 70, resumable, fills `figures.thumbnail_path`); a `thumbnail_url` field on every search result in `backend/retrieval.py` (None when no thumbnail exists; `image_url` is unchanged); the route `GET /figures/{id}/thumbnail` in `backend/app.py`; `tests/test_thumbnails.py`; `pillow>=10` in `requirements.txt`.
- **Results:** 849 thumbnails made (347 for FAA-H-8083-15B, 502 for FAA-H-8083-25C), none missing. 4.8 MB of thumbnails against 73.6 MB of full images for the 15B, and 7.2 MB against 104.5 MB for the 25C (about 15 times smaller).
- **What was wrong, and how it was caught:** Pillow was not in `requirements.txt`, so the tests could not even start on this branch (the new script imports it). Claude Code stopped at the first step and reported it. Fix: we added `pillow>=10` and installed the requirements again.
- **Checked:** full suite 221 passed (Clara, 6 Nov). The question "four forces acting on an aircraft" returns figure 4-3 with `thumbnail_url` `/figures/55/thumbnail`; the route answers HTTP 200 with a WebP image of 7.5 KB.
- **What we could NOT verify:** the real load time on a 3G connection (NFR-001) is not measured yet; it needs the interface to show the thumbnails first (Mia, P7-34) and a throttled-network test. The server warm-up took 28 s, then 82 s, then 90 s over three runs; we have not found out why (the PC was busy with other processes), to be re-measured on an idle machine.
- **Commit / PR:** branch `feature/P7-49-thumbnails`

### 2026-11-11 - P7-30: joint retrieval over text and images (five modes)
- **Who:** Clara
- **Tool:** Claude (design, code, tests), Claude Code (running the migration, the image embeddings and the evaluation runs on the local database)
- **What we asked:** Brief section 4 asks for "joint retrieval over text and images" and SRS UC-02 step 3 for a search of "the stored text and figures together". We asked for a way to do this that can be switched on and off, so it can be measured against the 50-question baseline.
- **What came back:** `RETRIEVAL_MODE` in `backend/retrieval.py` with five modes (text, image, joint, passages, hybrid); CLIP image embeddings (`ingestion/embed_images.py`, migration `006_figure_image_embeddings.sql`); a chunk-to-figure ranking; Reciprocal Rank Fusion; `run_eval.py` takes the mode as an argument; tests `test_joint_retrieval.py`, `test_embed_images.py`, `test_chunk_ranking_db.py`.
- **How we checked it:** the `text` run reproduces the 3.5 baseline exactly (0.643 / 0.833 / 0.720), so the existing search was not changed. Full suite 260 passed. Results in EVALUATION.md 3.7.
- **What was wrong, and how it was caught:**
  - Claude proposed CLIP image embeddings as the "image" part of joint retrieval. Measured, it was the worst option: image alone Hit@1 0.071, text + image 0.167 instead of 0.643. CLIP does not understand labelled technical drawings. Kept in the code and reported as a negative result; the live search stays in `text` mode.
  - Two of Claude's own test expectations were wrong (an RRF ordering computed by hand, and the index of the chunk that cites a figure in the test handbook). Caught by running the tests before the code was copied to the project; the tests were corrected, not the code.
  - The tool Claude uses to write files on Clara's PC reported a file as written while the old version was still on disk (the summary header still named CLIP for the passages run). Caught by Clara's Claude Code output and by comparing the file content (grep, then md5) with Claude's copy. Since then every write is checked by md5.
- **What we could NOT verify:** no human judgement yet, so all differences between modes use the automatic rule only. Whether this satisfies "joint retrieval over text and images" is a question for the supervisor.
- **Commit / PR:** branch `feature/P7-30-joint-retrieval` (commits e4120d5, c41a9f4)

### 2026-11-11 - P7-33: query reformulation experiment (deliberate improvement, attempt 1)
- **Who:** Clara
- **Tool:** Claude (diagnosis, code, tests, EVALUATION.md text), Claude Code (running the two evaluation runs; Groq for the rewrites), ChatGPT (Clara asked it to review the plan; it asked for a separate branch and a fixed prompt)
- **What we asked:** Symptom questions are the weak case (Hit@1 5/12). We asked whether rewriting the question in handbook words before the search would help, as a controlled experiment: the hypothesis and the prompts fixed before the run, the same 50 questions, results by question type.
- **What came back:** `backend/reformulate.py`, prompts `reformulate_v1.txt` (strict) and `reformulate_v2.txt` (with topics), mode `reformulated`, `reformulations.csv` in each run, metrics by question type in every summary, `tests/test_reformulate.py`. The prompts were committed (5d006e6) before the run.
- **How we checked it:** full suite 283 passed. Two runs, 50 LLM calls each, no failure. Results in EVALUATION.md 4.1.
- **What was wrong, and how it was caught:**
  - The hypothesis did not hold: symptom Hit@5 0.583 -> 0.667 with v1 (one question) and no gain with v2; topic questions slightly worse. Not adopted.
  - The strict prompt says "do not name a cause", but the v1 rewrite of Q033 says "adverse yaw", the answer. Found by reading `reformulations.csv`. The LLM does not always follow its rules; this is why every rewrite must be checked by a person (`check` column).
  - While preparing the experiment, Claude found that `backend/answer.py` still loaded prompt v1 although EVALUATION.md 3.6 says v2 is kept. Fixed in its own commit (3f46231).
- **What we could NOT verify:** the human check of the 100 rewrites is not done; the two reasons given in 4.1 for the failure (RRF weight of the original list, truncated citing paragraphs) are hypotheses.
- **Commit / PR:** branch `feature/P7-33-query-reformulation` (commits 3f46231, 5d006e6, c81f14f)




### 2026-11-11 - P7-34: React search page (low-confidence notice, figure after text, design pass)
- **Who:** Mia
- **Tool:** Claude (code; it read the repository on Mia's PC and wrote the three files there)
- **What we asked:** take over Clara's search page (P7-24): show a visible notice when `/search` returns `"confidence": "low"` (P7-48, FR-002, UC-02 A3), show the text first and load the figure after it behind a placeholder (UC-02 A4, NFR-001), keep caption, handbook and printed page always visible (BR-002), and a design pass.
- **What came back:** changes to `frontend/src/App.jsx` (reads `confidence`, amber notice), `ResultCard.jsx` (figure number, handbook and page first, then caption and passage; the image request starts one frame after the text is painted (`requestAnimationFrame`), behind a fixed-size placeholder; uses `thumbnail_url` when present, with a link to the full-size image; a message if the image fails while the caption and page stay visible) and `styles.css` (colour tokens, cards, notice, placeholder, safety note).
- **What was wrong, and how it was caught:**
  - `git status`, as seen by Claude, listed about 68 modified files Mia had not touched. They were only Windows line endings (CRLF), seen differently by Claude's shell; `git diff --ignore-cr-at-eol` showed no real change. Caught before committing, so nothing unrelated went into the commit.
  - Claude wrote temporary `.new` copies of the three files and could not delete them from Mia's PC. Caught in `git status`; deleted by hand, never committed.
  - Claude could not run `npm run build` on Mia's PC (npm was blocked from its side), so the build was checked on a separate copy outside her PC. It passed there.
  - `docs/LOCAL_DATA.md` (Clara's restore guide) checked the figures with `select handbook_id ...`, but the column is `document_id`. Caught when the command failed; told Clara, who corrected it.
  - Merging `main` (with P7-35) into this branch gave a conflict in `docs/AI_LOG.md`, because both branches added an entry at the end. Expected; resolved by keeping both entries. `App.jsx` merged automatically and keeps both the low-confidence notice and the P7-35 401 check.
- **How we checked it:** after restoring Clara's database dump and figures (docs/LOCAL_DATA.md) and merging `main` (P7-35): full suite 305 passed (Mia, 11 Nov). In the browser, logged in as a Learner: "What are the four forces acting on an aircraft?" returns Figure 4-3 (Instrument Flying Handbook, page 4-3) with the badge, handbook, page, caption and passage above the image, the thumbnail, and an "Open full-size figure" link; "best pizza in Beirut" shows the no-answer message. With Chrome's 3G throttling and the cache disabled, the text appears first and the figure replaces the "Loading figure…" placeholder . Low-confidence notice: [not triggered by any of the questions tried].
- **What we could NOT verify:** [if the notice was not triggered: whether the notice appears in practice, since it depends on `LOW_CONFIDENCE_BELOW`, still a provisional value (P7-48)]. NFR-001 asks for the first results page in under 5 s on 3G; the 3G test above is one manual try in Chrome, not a measurement on a real phone.
- **Commit / PR:** branch `feature/P7-34-react-search-page` (commit c0932a7, then a merge of `main`)
### 2026-11-11 - P7-35: login with JWT, Learner/Admin roles checked on the server
- **Who:** Mia
- **Tool:** Claude (design, code, tests; it read the repository on Mia's PC and ran the tests in a separate copy)
- **What we asked:** FR-004 / UC-05 / BR-003: login, two roles, checked on the server, with a test showing a 403. Clara asked for the React login in the same ticket and for pytest to stay green.
- **What came back:** migration `007_users.sql`; `backend/auth.py` (bcrypt hashes, JWT, `current_user` -> 401, `require_admin` -> 403); `POST /login`, `POST /logout`, `GET /me`, `GET /admin/ping` in `backend/app.py`; `/search`, `/answer` and `/figures/*` now need a login; `ingestion/create_user.py`; React `AuthGate.jsx` (login page, session bar); `tests/test_auth.py` (19 tests), `tests/test_create_user.py` (3); conftest.py runs the older API tests as a logged-in Learner.
- **What was wrong, and how it was caught:**
  - The first plan returned the token for the page to send as `Authorization: Bearer`. That would have broken every figure: the page loads them with `<img src="/figures/...">`, and an `<img>` cannot send a header. Caught while reading `ResultCard.jsx` before writing the frontend. Changed to an httpOnly cookie (sent automatically, unreadable by JavaScript); Bearer still accepted for scripts and tests.
  - `create_user.py` refused every password in Git Bash ("password must be 8 to 72 bytes long") although Mia typed 8+ characters: Git Bash does not pass hidden input to Python's `getpass`, so the script received an empty password. Caught by running it. Workaround: `winpty python ingestion/create_user.py ...`. Not fixed in the code yet.
  - Two forgery tests signed tokens with short keys, and PyJWT warned that they were too weak. Caught from the pytest warnings; keys made longer.
  - Claude could not delete files on Mia's PC, so three temporary `.new` copies from P7-34 stayed in `frontend/src/`. Caught in `git status`; deleted by hand.
- **How we checked it:** 22 passed (Mia, 11 Nov, on her PC with the local database). Claude also broke the role check and the `/search` protection on purpose in its copy: the tests failed both times, so they really test the checks. Checked live in the browser: logged out -> 401, Learner on `/admin/ping` -> 403, Admin -> 200 (backend log screenshot in the PR).
- **What we could NOT verify:** the full test suite with the real figure data (32 tests skipped without it; Mia's local database has no handbook data yet). The frontend build was checked by Claude outside Mia's PC, because npm was blocked there.
- **Known limitations:** the role is read from the token, so a role change applies only after expiry (8 h); no limit on login attempts; Admins land on the search page until the admin screens exist (UC-05 step 4).
- **Commit / PR:** branch `feature/P7-35-jwt-roles`


### 2026-11-11 - P7-36: admin layout (Ingestion, QA queue, Coverage, Analytics, empty for now)
- **Who:** Mia
- **Tool:** Claude (design and code; it wrote the files on Mia's PC)
- **What we asked:** the admin skeleton of week 5 (brief section 9) with the four pages of brief section 6; the pages may be empty.
- **What came back:** `frontend/src/admin/adminPages.js` (each page described once: purpose, requirement, what it will do, empty-state text), `AdminArea.jsx` (asks the server `GET /admin/ping` before showing anything; 403 -> "Admin role required", 401 -> back to login), `admin.css`, `useHashRoute.js` (addresses like `#/admin/coverage`), and `AuthGate.jsx` (admin menu for Admins only; after login an Admin lands on the admin overview and a Learner on search, UC-05 step 4). No backend change.
- **Design decisions:** the pages are empty but explain themselves (brief section 6: someone who did not build the system must be able to run it). Addresses use `#` because `/admin/...` would clash with the backend's `/admin/ping` through the Vite proxy, and `#` needs no routing library or server change.
- **What was wrong, and how it was caught:**
  - When the backend was stopped, the login page said "The server answered with an error (500)" instead of "Could not reach the server": in development the Vite proxy answers 500 itself, so the page's "server unreachable" message never shows. Caught when Mia tested with the backend off by mistake; found by reading the backend window, which showed it had shut down. Not fixed yet (it only affects development).
- **How we checked it:** the frontend builds (checked by Claude outside Mia's PC, as npm is blocked from its side). In the browser: [Admin lands on the overview with the menu; each page opens; a Learner sees no menu and gets "The admin pages are only for Admin accounts" at #/admin/coverage; the menu scrolls on a phone-sized screen].
- **What we could NOT verify:** there are no automated tests for the React pages in this project; the checks above are manual.
- **Commit / PR:** branch `feature/P7-36-admin-layout`


### 2026-11-12 - LLM refusal on a weak match becomes "no answer" (FR-002 fix)
- **Who:** Clara
- **Tool:** Claude (diagnosis, code, tests; it wrote the files on Clara's PC and ran the tests that need no database in a separate copy)
- **What we asked:** why "what is the salary of an airline pilot" shows a figure instead of "no answer", and whether the system prompt had to change.
- **What came back:** the prompt was not the cause: rule 8 already makes the LLM return no sentence, but `generate_answer` turned that refusal into the extractive answer (the defect noted in EVALUATION 3.6 for Q046/Q047). Change in `backend/answer.py` (refusal + low confidence -> `no_answer`), `backend/app.py` (`/answer` returns no figure in that case and logs it as `no_answer`), `evaluation/prompt_eval.py` (passes the confidence, lists answerable questions refused by the rule); 6 new tests, 3 fake functions in older tests adapted to the new argument.
- **What was wrong, and how it was caught:**
  - The first plan was "LLM refusal = no answer" in every case. Before writing the code, Claude compared the 10 Nov prompt run with the 11 Nov ranking: the LLM also refuses Q036 and Q011, whose expected figure is in the top 5 (Q036 ranked 1). The rule was limited to low-confidence matches (EVALUATION 3.8).
  - Clara first thought the system prompt had to be rewritten; reading the prompt and the code showed the prompt already asked for the refusal and the code ignored it.
- **How we checked it:** full suite 313 passed (Clara, 12 Nov, local database). Re-measured on the 50 questions (`2026-11-12-refusal`): no-answer questions 8/8 (before 6/8); answerable questions turned into no answer: Q031, Q032, both checked in `ranked.csv` to have no expected figure in the top 5.
- **What we could NOT verify:** one LLM run only; the 0.70 threshold is provisional and chosen on the same set; not visible in the app until the search page calls `/answer`.
- **Commit / PR:** branch `fix/llm-refusal-no-answer`


### 2026-11-12 - P7-38: "Wrong figure" button (stores the flag, adds the figure to the QA queue)
- **Who:** Mia
- **Tool:** Claude (design, code, tests; it wrote the files on Mia's PC and ran the API tests in a separate copy)
- **What we asked:** UC-03 / FR-003: a learner reports a returned figure as wrong, with an optional reason; the report is stored with the figure, the question, the user and the time, and the figure appears in the admin QA queue; no duplicate when the same learner reports the same figure for the same question (A1).
- **What came back:** migration `008_figure_flags.sql` (unique index on figure + user + lower(trimmed question)); `backend/flags.py`; `POST /flags` (201 reported, 200 already reported, 404 unknown figure) and `GET /admin/flags` (Admins only) in `backend/app.py`; `WrongFigure.jsx` under each result; the report uses the question that produced the results, not the text being typed; `QaQueue.jsx` lists the open reports; `tests/test_flags.py` (24 tests).
- **What was wrong, and how it was caught:**
  - Claude first wanted to start the branch from `main` while P7-34 (which rewrote `ResultCard.jsx`) was not merged: the button would have been built on the old card and the two PRs would have conflicted. Caught before writing code; Clara merged P7-34 first.
  - `git pull` failed because `.gitignore` had a local change (`dumps/`), so the first P7-38 branch was created from the old `main`. Caught by reading the error and the `git log`; the local line was dropped (Clara's `main` adds the same line), the branch deleted and recreated.
  - Claude could not run the 7 database tests (no PostgreSQL in its sandbox); they were run on Mia's PC.
- **How we checked it:** `test_flags.py` 24 passed and the full suite 329 passed (Mia, 12 Nov). In the browser: as a Learner, "Wrong figure" with a reason shows the confirmation; reporting the same figure again for the same question shows "already reported"; as an Admin, the QA queue lists the report with figure 5-2, handbook, page, question, reason, reporter and time, and counts 1 open report.
- **Known limitations:** if the session expired, the learner is sent to the login page and must report again (UC-03 A2 not fully implemented); reloading a handbook (`load_db.py --reset`) deletes its figures and their reports; admins cannot correct or close a report yet (UC-04).
- **Commit / PR:** branch `feature/P7-38-wrong-figure`


### 2026-11-13 - P7-51 / P7-52: cumulative RAG chat with follow-up questions (POST /chat)
- **Who:** Clara
- **Tool:** Claude (transcription of the 13 Nov supervisor meeting, design, code, tests; it wrote the files on Clara's PC and ran the tests that need no database in a separate Linux copy)
- **What we asked:** the supervisor's 13 Nov requests: a chatbot that answers from our RAG database (question -> vector database -> passages -> LLM -> answer), cumulative (each question sent with the conversation, so follow-ups depending on the previous question and answer work), a clear explanation based only on our documents, figures and sources always shown, 3 suggested follow-up questions.
- **What came back:** `backend/chat.py` (4 steps: follow-up rewritten into a standalone question with the conversation, retrieval, answer with the conversation + passages, up to 3 follow-ups; cited figures moved first); prompts `chat_rewrite_v1.txt` and `chat_answer_v3.txt` (v2 rules kept, 3 to 7 sentences, conversation used only to understand the question); `POST /chat` in `backend/app.py`; `complete()` split out of `call_llm()` in `backend/answer.py` (same request, reused by the chat); migration `009_chat_query_log.sql` (endpoint `chat`, column `rewritten_query`) and `log_query(..., rewritten_query=)`; `tests/test_chat.py` (20 tests, fake LLM and fake retrieval).
- **What was wrong, and how it was caught:**
  - The automatic transcript of the meeting (French / English / Lebanese Arabic) was noisy; Clara's own notes differed on two points (embedding model, ingestion page). Both were written down as TO CONFIRM (Jira P7-57, `claude/meeting_13nov.md`) instead of being guessed.
  - Clara understood that `gpt-oss-120b` could be the embedding model; it is a chat model (our answer model on Groq), not an embedding model. Kept bge-small until the supervisor confirms (P7-57).
  - A history sent by the browser could contain fake "assistant" messages or instructions: it is JSON-encoded in the user message, never in the system prompt, roles other than user/assistant are refused (422), and the prompt says the conversation is never a source of facts. Tested.
- **How we checked it:** `tests/test_chat.py`, `test_answer.py`, `test_app.py`, `test_query_log.py`: 49 passed, 18 skipped (the skipped ones need PostgreSQL or the real data) in Claude's copy, 13 Nov. NOT yet run: the full suite on Clara's PC with the database (migration 009, query log), and a real conversation with Groq.
- **What we could NOT verify yet:** answer quality of prompt v3 and of the rewrite on real questions (P7-55: the 50 questions through /chat + 10 follow-up pairs); no chat page yet (P7-56).
- **Commit / PR:** branch `feature/P7-51-chat`


### 2026-11-13 - P7-57: API embedding models (Gemini, OpenAI) next to bge-small, chosen by measurement
- **Who:** Clara
- **Tool:** Claude (design, code, tests; it wrote the files on Clara's PC and ran the tests that need no database in a separate Linux copy)
- **What we asked:** the supervisor (13 Nov) asked for a small hosted embedding model, "OpenAI or Gemini, check which one suits your data best", the same model at ingestion and at search time.
- **What came back:** `backend/embedding.py` (EMBEDDING_MODEL: bge-small local, `gemini-embedding-001` or `text-embedding-3-small`, both 768 dimensions; Gemini task types RETRIEVAL_DOCUMENT / RETRIEVAL_QUERY; batches of 100; retries on 429/5xx; key only in a header); migration `010_text_embeddings.sql` (one row per item and model + searchable views, so the models can be compared on the same data without reloading); `ingestion/embed_text.py` (embeds the SAME text bge embedded, resumable); `backend/retrieval.py` reads the vectors of the configured model and uses thresholds per model (`thresholds()`; API models must be calibrated, RETRIEVAL_THRESHOLD / RETRIEVAL_LOW_CONFIDENCE meanwhile); `run_eval.py` writes the model and thresholds in the summary; `tests/conftest.py` forces bge in tests so no test calls an API; `tests/test_embedding.py` (15 tests, fake HTTP).
- **What was wrong, and how it was caught:**
  - Clara proposed `gpt-oss-120b` as the embedding model after the meeting; it is a chat model (our Groq answer model), not an embedding model. Checked before writing code.
  - Reusing the bge thresholds (0.65 / 0.70) for Gemini would have been wrong: cosine scores are on a different scale for each model. The code refuses an uncalibrated API model instead of guessing.
- **How we checked it:** test_embedding + test_chat + test_answer + test_app + retrieval / low-confidence / warm-up / run_eval / joint tests: 116 passed, 16 skipped (need PostgreSQL or real data) in Claude's copy, 13 Nov. NOT yet: a real Gemini run, the 50-question comparison, the thresholds.
- **Commit / PR:** branch `feature/P7-57-embeddings`


### 2026-11-13 - Gemini thresholds (EVALUATION 4.2) and P7-54: handbook upload by the Admin + background ingestion
- **Who:** Clara
- **Tool:** Claude (analysis of the run, code, tests; it wrote the files on Clara's PC and ran the tests that need no database in a separate Linux copy)
- **What we asked:** (1) choose the Gemini thresholds from the 50-question run and write the bge vs Gemini comparison; (2) the supervisor's request that the Admin uploads the handbooks from the web interface (UC-01, BR-001, BR-003).
- **What came back:** (1) `MODEL_THRESHOLDS["gemini-embedding-001"] = (0.64, 0.66)` in `backend/retrieval.py`, EVALUATION 4.2 (method, own/all tables, thresholds, limits, decision). (2) `backend/ingest_jobs.py` (form and file checks, PDF stored with its meta.json: source URL, licence, retrieval date, sha256; one job at a time in a background thread; each step = the same script as by hand, in its own process; report from the extractor; jobs cut by a restart marked failed; search index reloaded when a job is done), migration `011_ingestion_jobs.sql`, routes `POST /admin/documents` (202 + job id), `GET /admin/documents`, `GET /admin/ingestion-jobs/{id}` (Admin only), `load_db.py` reads title/URL/licence from the meta.json of an uploaded handbook, `python-multipart` added to requirements, `tests/test_ingest_jobs.py` (fake step runner, no real PDF).
- **What was wrong, and how it was caught:**
  - Reusing bge's thresholds for Gemini would have refused correct answers: Gemini's scores are compressed (0.56-0.82). Chosen from the run's scores instead, and written down as provisional (same 50 questions).
  - Migration numbers: 011 was announced for Mia's feedback table (P7-53); it is now used here, Mia takes the next free number.
- **How we checked it:** in Claude's copy: test_ingest_jobs + test_app + test_chat + test_embedding: 62 passed, 14 skipped (database tests). NOT yet: the database tests and the full suite on Clara's PC, the run with the Gemini thresholds, a real upload of a third handbook.
- **Known limitations:** a handbook whose load step already ran cannot be re-uploaded from the page (409) until it is removed by hand; no progress inside a step (only step i of n); the upload page itself is Mia's ticket P7-40.
- **Commit / PR:** branch `feature/P7-51-chat`


### 2026-11-13 - /chat returns the query id (for P7-53) and the chat evaluation script (P7-55)
- **Who:** Clara
- **Tool:** Claude (code, tests, draft of the 10 follow-up pairs; it wrote the files on Clara's PC and ran the tests that need no database in a separate Linux copy)
- **What we asked:** (1) Mia's good / bad buttons (P7-53) need to know which answer is rated; (2) measure the chat, and especially whether the cumulative history makes follow-up questions work.
- **What came back:** (1) `log_query` returns the new `query_log.id` (None when not written) and `POST /chat` returns it as `query_id`; tests in `test_chat.py` and `test_query_log.py`. (2) `evaluation/chat_eval.py`: part A = the 50 questions as the first message of a chat (answer modes, no-answer, first figure shown in score order vs cited-first order); part B = `evaluation/chat_followups.csv`, 10 pairs "first question -> follow-up with a pronoun", each follow-up searched with the history (real chat) and without it (search box); `tests/test_chat_eval.py`.
- **What was wrong, and how it was caught:** the 10 follow-up pairs were drafted by Claude, not by the team; marked "Claude draft (to review)" in the file. Their expected figures are not new judgements: each one is the expected figure of an existing question of the 50 (column `source_question`). They are a small extra set for the chat only, not part of the 50-question evaluation set.
- **How we checked it:** test_chat_eval + test_chat: 24 passed in Claude's copy. NOT yet: the real run (about 80 Groq calls) and the database test of the query id.
- **Commit / PR:** branch `feature/P7-51-chat`


### 2026-11-13 - Free-tier quotas: retry on Groq 429, bge fallback and cache for Gemini, slower chat evaluation
- **Who:** Clara
- **Tool:** Claude (diagnosis from the traceback and the published limits, code, tests)
- **What happened:** the first chat evaluation run stopped at Q048 with `EmbeddingError: HTTP 429` from Gemini, and 17 of the first 47 answers were "extractive". Diagnosis: free-tier quotas, not a code defect. Gemini free tier: about 1,000 embedding requests per day, and the day had already used 849 figure embeddings + about 150 questions. Groq free tier for gpt-oss-120b: 30 requests and 8,000 tokens per minute, 200,000 tokens per day; with 4 s between questions the run asked about 15 answers a minute (about 37,000 tokens), so Groq refused calls with 429 and the answer fell back to the extractive passages.
- **What came back:** `answer.complete()` waits for Groq's Retry-After (at most 20 s) and retries twice on 429; `retrieval.retrieve()` uses the stored bge-small vectors and bge's thresholds for that one search when the Gemini call fails (result marked `embedding_fallback`), so a demo does not stop when the quota is reached; question vectors of the API model cached in `data/cache/query_embeddings.jsonl` (not in Git; disabled in tests); `chat_eval.py` waits 20 s between questions, records a failed question as "error" and goes on, and can run part A or B alone (different days). Tests added in `test_embedding.py`, `test_answer.py`, `test_chat_eval.py`.
- **How we checked it:** 84 passed, 9 skipped in Claude's copy (13 Nov). The full chat run must wait for the quotas to reset.
- **Open question for the supervisor:** the free tiers limit the demo (about 3 chat answers a minute with Groq). Paid tiers cost cents (Groq pay-as-you-go, Gemini Tier 1) but need a card: TO CONFIRM WITH SUPERVISOR.
- **Commit / PR:** branch `feature/P7-51-chat`


### 2026-11-14 - SPEC 1.3 (P7-58) and re-embedding / re-indexing (P7-32)
- **Who:** Clara
- **Tool:** Claude (drafting, code, tests; it wrote the files on Clara's PC and ran the tests that need no database in a separate Linux copy)
- **What we asked:** (1) record the decisions of the 13 Nov supervisor meeting in the SPEC; (2) FR-008 / UC-10 re-indexing and the re-embedding of a corrected figure (UC-04), keeping the previous index when it fails.
- **What came back:** (1) SPEC 1.3: change log row (chat, rating, web upload, Gemini chosen by measurement, CLIP divergence marked TO CONFIRM WITH SUPERVISOR), 2.5 embedding and language model rows, FR-001, FR-009 (cumulative chat), new FR-010 (rate an answer), UC-01 and UC-02 main flows; version 1.1 in the header corrected (the log already had 1.2). (2) `ingestion/reindex.py` (bge + configured API model, from the stored `figures.search_text`; every vector computed before one write transaction), routes `POST /admin/reindex` (background job, shown with the ingestion jobs) and `POST /admin/figures/{id}/reembed` (for Mia's QA correction, P7-41; 503 when the embedding API fails, nothing written), `tests/test_reindex.py`.
- **What was wrong, and how it was caught:** the SPEC change-log table was broken by an empty line before row 1.2 (Markdown showed it as a second table); fixed. Chunks are not re-embedded by `reindex.py` (not corrected by the admin, not used by the live text mode): written in its docstring.
- **How we checked it:** test_reindex + test_ingest_jobs + test_app + test_chat: 57 passed, 14 skipped (database tests) in Claude's copy, 14 Nov. NOT yet: full suite on Clara's PC and a real re-index (uses about 350-500 Gemini requests per handbook, free tier about 1,000 a day).
- **Commit / PR:** branch `feature/P7-51-chat`


### 14 Nov, caption-binding sample on extractor v6
- **What Claude did:** drew the 50-figure sample (`sample_check.py draw`, seed 11) and, after Clara judged it, ran `score` and wrote section 1.2 (re-check) of EVALUATION.md.
- **What Claude did NOT do:** the y/n judgements (caption, page, image) were made by Clara by comparing each image with the PDF.
- **Result:** 50/50 on caption, page and image completeness (Wilson 95 %: about 93-100 %). Judged file: `evaluation/check_sample_FAA-H-8083-15B_v6_n50.csv`.
- **Commit / PR:** branch `feature/P7-51-chat`

### 14 Nov, provenance check of returned figures
- **What Claude did:** wrote `evaluation/provenance_check.py` (samples 30 first-ranked figures of a run, shows the cited PDF page, script pre-check, merge of the human answers) and section 3.10 of EVALUATION.md.
- **What Claude did NOT do:** the y/n judgements, made by Clara on the page images.
- **Result:** 30/30 (pre-check also 30/30). **How we checked it:** script run on Clara's PC; every page image path verified to exist; no unit test yet for this script.
- **Commit / PR:** branch `feature/P7-51-chat`

### 4 Dec, human judgements merged and scored
- **What Claude did:** merged Clara's exported judgements (`make_judge_page.py merge`), re-scored the runs 2026-11-11-text, 2026-11-13-gemini and 2026-11-13-gemini-t, and wrote the human-judgement table in EVALUATION 4.2.
- **What Claude did NOT do:** the 2/1/0 scores; all 397 were given by Clara on the judging page (Claude declined to score them).
- **How we checked it:** after the merge, 0 pairs left without a score in judgements.csv; 170 new scores for Q026-Q044.

### 5 Dec, P7 fix after review of PR #37: re-score overwrote evidence files
- **What Claude did wrong (4 Dec):** `run_eval.py score` rewrote the whole `summary.md` of each run, and took the "Model" and "thresholds" header lines from the CURRENT settings (.env), not from the run. So `runs/2026-11-11-text/summary.md` said gemini-embedding-001 with thresholds (0.64, 0.66) instead of BAAI/bge-small-en-v1.5 with 0.65, and `runs/2026-11-13-gemini/summary.md` said (0.64, 0.66) instead of (0.0, 0.0). Run folders are evidence (CLAUDE.md) and were committed in f2397df without the header change being noticed.
- **How it was caught:** Mia's review of PR #37, comparing the red and green lines of `runs/2026-11-11-text/summary.md`.
- **Fix:** the 3 summary.md files restored exactly as on main (`git diff origin/main -- evaluation/runs` empty for them). `score` no longer writes summary.md: it writes a new file, `runs/<run>/human_scores.md`, refuses to overwrite it without `--force`, and reads the model and thresholds from the run's own meta.txt or summary.md, stopping if neither has them (never from .env). New runs now save model and thresholds in meta.txt. Three tests in `tests/test_run_eval.py` on a temporary run folder: summary.md byte for byte unchanged, the run's model named (not a fake "current" model), metrics counted by hand on the fake index, refusal without --force, stop when no model is recorded.
- **How we checked it:** `score` re-run on 2026-11-11-text, 2026-11-13-gemini and 2026-11-13-gemini-t: human Hit@1 / Hit@5 / MRR@5 equal to EVALUATION 4.2 (own 0.667/0.881/0.743 and 0.929/0.952/0.940; all 0.643/0.833/0.722 and 0.833/0.952/0.885), so EVALUATION was not changed. pytest: 331 passed (88 skipped) in Claude's Linux check, 1 failure unrelated to this change (test_load_db, `C:/data/x.png` is not an absolute path on Linux); to be re-run on Clara's Windows PC.
- **Commit / PR:** branch `eval/P7-human-judgements`, PR #37


### 2026-11-18 - FlightWise design, chat page, View source, good / bad buttons, Sources panel, Analytics (P7-56, P7-39, P7-53, P7-40, P7-43)
- **Who:** Mia
- **Tool:** Claude (design, code, tests; it wrote the files in a separate Linux copy, ran the tests that need no real data there with a temporary PostgreSQL + pgvector, and took screenshots of the built pages with mocked API answers and two real figures of FAA-H-8083-25C)
- **What we asked:** Clara's design brief (name "FlightWise", subtitle "Technical Training Assistant", open-book-wing logo in one colour, navy / white / light grey, Inter, works on a phone, NFR-001) and Mia's tickets: learner chat page (P7-56), View source window (P7-39, UC-07), good / bad buttons (P7-53, FR-010), admin Sources panel (P7-40, UC-01, UC-10) and Analytics page (P7-43, FR-007, UC-09).
- **What came back:** public landing page + ONE login page (no sign-up: the role comes from the account); learner = the chat only (answer with cited sentences, the cited figure first with the handbook's own caption, handbook and printed page, other figures folded away, 3 follow-ups, good / bad, no-answer and low-confidence messages); View source window (enlarged figure, caption, handbook, page, stored page image, FAA PDF link, Wrong figure); admin sidebar (Chat, Sources, QA queue, Coverage, Analytics; a sideways menu on a phone). Backend: migration 012 `answer_ratings` (one rating per user and answer, can be changed), `POST /ratings`, `backend/analytics.py` + `GET /admin/analytics?from=&to=` (Admins only). Inter is self-hosted (`@fontsource-variable/inter`), no call to an outside font server. The old search page (`App.jsx`, `ResultCard.jsx`, `OtherFigures.jsx`, `ViewSource.jsx`, `styles.css`, `auth.css`, `answer.css`) is replaced by the chat; `GET /answer` and `GET /search` stay on the server.
- **What was wrong, and how it was caught:** (1) the first figure layout printed "Figure 5-2." twice: the stored caption already starts with the handbook's label; seen on the real 25C data, fixed with `chat/caption.jsx` (the label is set in bold, never repeated). (2) The new foreign key from `answer_ratings` to `query_log` broke `TRUNCATE query_log` in two test fixtures; caught by the test run, fixed with `TRUNCATE ... CASCADE`. (3) Screenshots showed the period buttons wrapping and the Good / Bad buttons splitting on a phone; fixed in the CSS.
- **How we checked it:** in Claude's copy: test_ratings + test_analytics (new) and the whole suite: 425 passed; the 17 errors and 2 failures need the real data or are Windows paths (`C:/data/x.png`), and fail the same way without these changes. `vite build` passes. Screenshots at phone (iPhone 13) and desktop width of every page. NOT yet: the full suite on Mia's PC, and the pages against the real server and database (needs `python ingestion/migrate.py` for migration 012).
- **Commit / PR:** branch `feature/P7-56-flightwise-ui`

### 2026-11-18 - Dismiss a "Wrong figure" report (UC-04)
- **Who:** Mia
- **Tool:** Claude (code, tests)
- **What we asked:** test reports made while trying the page should not stay in the QA queue; an Admin must be able to close a report after checking that the figure is right.
- **What came back:** migration 013 (`resolved_at`, `resolved_by`, `resolution` on `figure_flags`; a report is never deleted), `flags.dismiss_flag()`, `POST /admin/flags/{id}/dismiss` (Admins only, optionally all open reports of the same figure), "Dismiss report" buttons on the QA queue page. Checked in the code first: a report never removed a figure from the answers (the search reads `searchable_figures`, which does not look at `figure_flags`), so dismissing changes only the queue; a test now states it.
- **How we checked it:** test_flags + test_migrate + test_ratings + test_analytics + test_query_log: 76 passed in Claude's copy (temporary PostgreSQL + pgvector); `vite build` passes; the dismiss flow clicked through in a browser with mocked API answers. NOT yet: on Mia's PC with the real database (`python ingestion/migrate.py` for 013).
- **Commit / PR:** branch `feature/P7-56-flightwise-ui`

### 2026-11-18 - Coverage page (FR-006, UC-08)
- **Who:** Mia
- **Tool:** Claude (code, tests)
- **What we asked:** build the Coverage tab from UC-08.
- **What came back:** `backend/coverage.py`, `GET /admin/coverage` and `GET /admin/coverage/{handbook}/chapters/{chapter}` (Admins only); `admin/Coverage.jsx`: per handbook the totals and a table per chapter (pages processed, figures extracted, captions bound, figures to review, figures reported by learners), "No figures" on a chapter with pages and no figure, and a chapter opens on its figures, problem figures first, with a link to the QA queue. A chapter is the part before "-" of the printed page number (the `figures.chapter` column already uses this rule); pages without a printed number are "Front matter".
- **What was wrong, and how it was caught:** regions without a caption are not loaded into the database (only in `data/extracted/<id>/report.json` and `unbound.jsonl`), so they are shown per handbook, not per chapter; written in the module docstring.
- **How we checked it:** tests/test_coverage.py: 15 passed in Claude's copy (temporary PostgreSQL + pgvector, the made-up handbook of test_load_db.py); `vite build` passes; screenshot at desktop and phone width with numbers shaped like 15B and 25C. NOT yet: with the real database on Mia's PC.
- **Commit / PR:** branch `feature/P7-56-flightwise-ui`

### 2026-11-18 - QA queue: review and correct figures (UC-04, FR-003)
- **Who:** Mia
- **Tool:** Claude (code, tests, browser check)
- **What we asked:** the "Coming next (UC-04)" items of the QA page: filter by reason, handbook and status; compare a figure with the original page; correct caption, page or reference, edit tags, or remove; see who changed what and when.
- **What came back:** migration 014 (`figures.hidden`, the `searchable_figures` and `searchable_figure_refs` views leave hidden figures out; `figure_reviews` history table; resolution "removed" for reports); `backend/qa.py`; `GET /admin/qa`, `GET /admin/figures/{id}`, `POST /admin/figures/{id}/review` (confirm, correct, remove, restore, note), `GET /admin/figures/{id}/image|thumbnail|page-image` (Admins only, removed figures included); new QA page: one item per figure (several reports of a figure are one item), Open / Resolved / Removed tabs, reason and handbook filters, review window with the stored figure next to the original page, the data, the questions that triggered the reports, a note, the actions and the history (old and new value of each corrected field). A correction updates the figure's searchable text and re-embeds it in the same transaction (if the embedding fails nothing is saved, 503), then the search reloads its figure list: later searches use it (UC-04 step 6). The "tag" of a figure is its figure number (SPEC UC-01 step 8: figure number and chapter); the chapter column follows it.
- **What was wrong, and how it was caught:** (1) with a real mouse click, "Correct…" opened the form and submitted it at once: React reused the same button element for "Save correction" in the same place, and the browser took the click as a submit; caught in the browser check (a script that clicks by coordinates), fixed with a key per button. (2) Figures matched with LOW SEARCH CONFIDENCE (FR-003, UC-04 preconditions) cannot be listed: the query log keeps the best score of a question but not which figure it was. To discuss with Clara (log the top figure id in query_log).
- **Known limitation:** reloading a handbook with `load_db.py --reset` deletes its figures, so its corrections and their history go too (the extracted files are not changed by a correction).
- **How we checked it:** tests/test_qa.py: 25 passed; whole suite in Claude's copy: 473 passed, the 17 errors and 2 failures are the same real-data and Windows-path tests as before. `vite build` passes; the page clicked through with mocked API answers (list, review window, correction, history).
- **Commit / PR:** branch `feature/P7-56-flightwise-ui`

### 2026-12-23 - Upload without handbooks.csv and re-index timeout (UC-01, FR-001, BR-001; UC-10, FR-008)
- **Who:** Clara
- **Tool:** Claude Code (diagnosis, code, tests, local run)
- **What we asked:** fix the admin upload that stops at "load database" on Azure, and the re-index that fails with Neon's idle-in-transaction timeout.
- **What came back:** `ingestion/load_db.py` reads `corpus/handbooks.csv` only if it exists (an admin upload has title, URL and licence in its `.meta.json`); a missing title, URL or retrieval date is still refused (BR-001). `ingestion/reindex.py` reads the figures and closes the connection, computes every vector, then writes them in one transaction on a new connection. `render_pages.py` and `make_thumbnails.py` were checked and not changed (only very short pauses between two statements).
- **What was wrong, and how it was caught:** the loader required the CSV before looking at the upload's own information; the re-index kept the transaction opened by its first SELECT during the embedding calls.
- **How we checked it:** 7 new tests (test_load_db, test_reindex); full pytest: 502 passed. On the local database: one full upload of a 30-page excerpt of FAA-H-8083-15B as TEST-UPLOAD with `handbooks.csv` renamed for the run (9/9 steps, searchable, 34 figures); the old re-index failed with `idle_in_transaction_session_timeout=1000`, the new one passed; TEST-UPLOAD deleted afterwards. NOT yet: upload and re-index on Azure with Neon. Still open: files under `data/` are probably lost when the Azure app restarts.
- **Commit / PR:** branch `fix/upload-reindex`

### 2026-12-23 - Chat answer quality and natural conversation (FR-009, BR-002, BR-004, NFR-001)
- **Who:** Clara
- **Tool:** Claude Code (diagnosis, code, prompts, tests, measurement script)
- **What we asked:** more helpful answers that are still only from the handbooks, styles on request, greetings, 10 exchanges of history, a budget of about 3,000 tokens a turn, and no break of the current page.
- **What came back:** prompts `chat_answer_v4` and `chat_rewrite_v2` (old versions kept), `backend/chat_style.py` (word rules, no LLM call), history shortened within a token budget, optional text excerpts with handbook and page (`CHAT_TEXT_EXCERPTS`, off by default until the page shows them), SPEC change log 1.5.
- **Team decision, not confirmed by the supervisor:** image embeddings stay out of the live search (EVALUATION 3.7).
- **What was wrong, and how it was caught:** the answer model saw only each figure's caption and first citing paragraph, often cut at 600 characters (read in the database). With excerpts on, the first question took 72.64 s because bge-small was loaded then (seen in the measurement; `warm_up()` now loads it).
- **How we checked it:** tests/test_chat_quality.py and test_chat.py, full pytest: 520 passed; a small sample only: 6 answerable messages and 8 no-answer questions, before and after (EVALUATION, last section). This is not a full evaluation. The answers are NOT yet judged by a person: `evaluation/chat_quality_judge.md`.
- **Commit / PR:** branch `feat/chat-quality`

### 2026-12-23 - Re-ingest of a loaded handbook, backend (UC-01 A5, T20; FR-001, UC-04, BR-003)
- **Who:** Clara
- **Tool:** Claude Code (design, code, tests, local run)
- **What we asked:** when a handbook is already loaded, offer cancel or re-ingest; a failed re-ingest must keep the old data; warn what happens to the admin's figure corrections; keep the current page working.
- **What came back:** `POST /admin/documents` still answers 409 (now with `code: "already_loaded"` and the number of corrected and removed figures); the same form with `reingest=true` replaces the handbook. The new PDF is processed under the staging id `<id>.reingest`; `ingestion/reingest.py` then swaps the files (old ones renamed `.old-<date>`, not deleted) and replaces the rows in one transaction.
- **Our choice (not in the SRS):** admin work is kept. Figures are updated in place by figure number; a corrected figure keeps its corrected fields, a removed one stays removed, a figure missing from the new PDF is hidden with a history note and can be restored.
- **What was wrong, and how it was caught:** the first version left the old "already loaded" check in `save_upload` (NameError, caught by the tests). `load_db.py --reset` could not be used: it deletes the figures and, by cascade, their reports and history.
- **How we checked it:** tests/test_reingest.py (11 tests, one for the API vectors with fake values); full pytest: 534 passed. On the local database, one temporary 30-page handbook with the bge model: upload, correction of one figure, re-ingest (same figure ids, correction kept), then a re-ingest with a simulated database loss (rows and files unchanged); the temporary handbook was deleted from the database afterwards. Later the same day, the same 30-page test was run once on the local database with gemini-embedding-001: load, correction, 409 warning, re-ingest (35 of 36 vectors rewritten, the corrected figure's vector kept), simulated database loss (vectors, rows and files unchanged), test data deleted. NOT checked: on Azure / Neon, or with a really different edition of a PDF.
- **Known limitations:** the old files use disk space until someone removes them; vectors of the chunks for the API model and CLIP image vectors (both unused by the live search) must be recomputed after a re-ingest.
- **Commit / PR:** branch `feat/t20-fr003-t29`

### 2026-12-23 - Low-confidence figures in the QA queue, backend (FR-003, UC-04, FR-002)
- **Who:** Clara
- **Tool:** Claude Code (code, migration, tests)
- **What we asked:** record which figure was returned with low confidence and return these figures in the admin QA queue API.
- **What came back:** migration 015 (`query_log.low_confidence_figure_id`); `GET /admin/qa` lists these figures in "open", with the new reason `low_confidence` and `low_confidence_count`; `GET /admin/figures/{id}` adds `low_confidence_queries` (last 10 questions and scores).
- **Our choice (not in the SRS):** only the first figure of a low-confidence result is recorded. An item leaves "open" when an admin confirms, corrects, removes or restores the figure, and comes back if a new low-confidence question returns it.
- **How we checked it:** 2 new tests in tests/test_qa.py; full pytest: 532 passed; migration 015 applied to the local database. NOT applied on Neon.
- **Known limitations:** questions asked before migration 015 have no figure recorded. The current QA page lists these items but shows no chip for this reason (frontend, not changed).
- **Commit / PR:** branch `feat/t20-fr003-t29`

### 2026-12-23 - Search time on the server (T29, NFR-001)
- **Who:** Clara
- **Tool:** Claude Code (measurement, code, test)
- **What we asked:** measure where the time goes for the first results (search, embedding call, server) and change only a safe backend thing if the measurement shows it helps.
- **What came back:** the embedding call is the largest part of `/search`; `backend/embedding.py` now reuses one HTTP connection (120 s keep-alive). Thresholds and ranking unchanged.
- **How we checked it:** timings before and after on the local database with the real Gemini API (EVALUATION, "Search time"): `/search` median 662 ms -> 477 ms (8 questions each); 1 new test; full pytest passed. NOT measured on Azure / Neon.
- **Commit / PR:** branch `feat/t20-fr003-t29`

### 2026-12-23 - Chat prompt v5 and re-check of the blocked pitot errors (FR-009, BR-002, BR-004)
- **Who:** Clara
- **Tool:** Claude Code (text check against the handbook pages, prompt, measurement, sentence-by-sentence check)
- **What we asked:** fix answers that move a pitot blockage to the altimeter / VSI and drop the drain-hole condition, with a general rule, natural answers, and no pitot-specific text in the prompt.
- **What came back:** `chat_answer_v5` (v4 kept); the measurement script also saves the passages sent to the model.
- **What was wrong, and how it was caught:** v5 did not fix the errors reliably: the drain-hole condition is still missing in several sentences, one sentence still extends a static blockage effect to a pitot blockage, and there is one invented mechanism (details in EVALUATION.md). Caught by reading every sentence against the passages sent.
- **How we checked it:** full pytest passed; rerun of the same 6 messages and 8 no-answer questions, excerpts off and on. This is a re-check on the same questions used to find the problem, checked by AI, not an independent human evaluation. No human judgement yet.
- **Commit / PR:** branch `feat/chat-quality`

### 2026-12-23 - Chat: whole paragraphs for the model, prompt v6 (FR-009, BR-002, BR-004)
- **Who:** Clara
- **Tool:** Claude Code (code, prompt, measurement, sentence-by-sentence check); the 8 new questions were written by Claude chat before the fix, not by a human
- **What we asked:** no cut sentence or lost condition in the text given to the model; fix factual errors with general rules; no change to retrieval, ranking or thresholds; at most two rounds.
- **What came back:** `backend/passages.py`, excerpts cut between paragraphs, `chat_answer_v6` (v5 kept), `evaluation/chat_quality_new8.csv`.
- **What was wrong, and how it was caught:** errors remain (listed in EVALUATION.md, last section), and v6 is worse than v5 on two answers. Four questions of round 2 hit the Groq limit of 100 requests a day and were run again. Excerpts on not measured.
- **How we checked it:** tests/test_passages.py, full pytest passed; answers checked by AI against the passages sent. No human judgement yet.
- **Commit / PR:** branch `feat/chat-quality`

### 2026-12-27 - Upload failing on a handbook with picture-less or repeated figure numbers (FR-001, UC-01)
- **Who:** Clara
- **Tool:** Claude Code (diagnosis, code, tests, check runs)
- **What we asked:** find why the upload of FAA-H-8083-1B failed at "load database" after about 14 minutes, fix it so it does not fail again, and show the admin the figures that are left out.
- **What came back:** `ingestion/load_db.py` now skips a caption without a picture and keeps only the first figure of a number used twice (our choice); both lists are written in the extraction report and shown on the admin Sources page. 3 new tests in tests/test_load_db.py.
- **What was wrong, and how it was caught:** the first fix handled only the missing pictures; loading the real handbook into a throwaway database then failed on repeated figure numbers, fixed in a second step. In one end-to-end run the re-upload also failed on a network error of the embedding API; the next run passed, no code change.
- **How we checked it:** full pytest: 544 passed; upload and re-upload of FAA-H-8083-1B on a throwaway database (144 figures loaded); Sources page checked on screen with a prepared job. The checks were run by AI, no independent human check yet.
- **Known limitations:** 2 figures without a picture and 7 with a number already used cannot be consulted. Only FAA-H-8083-1B was tried. Jobs run before this change show no list.
- **Commit / PR:** branch `fix/loader-figure-without-image`

### 2026-12-28 - Branch integration: the two chats put together (FR-009, FR-002, BR-004)
- **Who:** Clara
- **Tool:** Claude Code (merge of `sit` into a branch made from `feat/chat-quality`, conflicts, tests)
- **What we asked:** merge both branches; keep 3 exchanges (cheaper); combine the two ways of answering; use the handbook text if it costs little; answer greetings and off-topic messages as on `sit`.
- **What came back:** `backend/chat.py` with the guard and text passages of `sit` and the whole paragraphs, style requests, token limits and prompt v6 of `feat/chat-quality`; the older excerpt option removed; tests updated.
- **What was wrong, and how it was caught:** the first full pytest run after the merge had 63 failures (old argument, old prompt recognised by the fake model, old history limit, `data/` missing in the new folder).
- **How we checked it:** full pytest 678 passed; frontend build succeeded. No call to the real model and no human judgement of the combined answers yet.
- **After trying it on the site (same day):** a cited or well-matched figure is shown in large even when the answer cites only text; a figure reported with "Wrong figure" is no longer shown to that learner until an Admin decides (and the QA queue says so); the style instructions for "more detail" and "simpler words" were made stricter. A second Claude Code chat wrote the "Wrong figure" part in the same folder.
- **What was wrong, and how it was caught:** Clara saw on the site that figures went to "Other figures found"; two chats edited the same folder at the same time, noticed in `git diff` before any commit.
- **How we checked it after these changes:** full pytest 681 passed, frontend build succeeded, Clara tried the chat and the QA queue on her computer. The answers were not judged one by one.
- **Commit / PR:** branch `integration`; no PR yet

### 2026-12-28 - "Bad answers" list in the QA queue (UC-04, FR-010)
- **Who:** Clara
- **Tool:** Claude Code (migration 019, routes, page, two tests)
- **What we asked:** list the answers rated bad in the QA queue (supervisor request, reported by Clara), with question, date, main figure, a link to correct it and a "Handled" button.
- **What came back:** `019_bad_answers.sql`, `backend/ratings.py`, `GET /admin/bad-answers`, `BadAnswers.jsx`, `tests/test_bad_answers.py`.
- **What was wrong, and how it was caught:** nothing found by the tests. Clara tried the page: the list did not show the rated answer and the new tab wrapped to a second line; both were added or fixed.
- **How we checked it:** full pytest passed; frontend build succeeded; migration applied to the local database.
- **Commit / PR:** branch `integration`

### 2026-12-28 - Upload fix merged into integration; answer model changed (FR-001, FR-009)
- **Who:** Clara
- **Tool:** Claude Code (merge of `feat/chat-quality`, check of the new answer model)
- **What we asked:** bring the upload fix into `integration` and check the chat with the answer model Clara set in `.env` (no longer Groq `gpt-oss-120b`; search still uses Gemini).
- **What was wrong, and how it was caught:** Git placed the two lines of the upload fix in the wrong component of the redesigned Sources page; seen when reading the merged file and moved back.
- **How we checked it:** full pytest 687 passed; frontend build succeeded; a greeting and a few questions answered with citations, 2 to 4 s after the server warm-up. No evaluation and no human judgement with the new model. SPEC and the report still name Groq.
- **Commit / PR:** branch `integration`

### 2026-12-28 - Small human check of the chat with gpt-4.1-mini (FR-009, BR-004)
- **Who:** Clara
- **Tool:** Claude Code (judging page, counting, documents)
- **What we asked:** prepare the 14 answers of run `2026-12-28-chat-quality-gpt41mini` for a human judgement, then record the result.
- **What came back:** a local HTML page with the sentences and the passages given to the model; `evaluation/chat_quality_judgements_gpt41mini.csv`; sections in EVALUATION.md, SPEC 1.11 and the README.
- **What was wrong, and how it was caught:** the judgement found 2 of 19 sentences not supported. The AI saw a passage number in the text of one of them and first called it visible to the learner; reading `AnswerText.jsx` showed the page removes it.
- **How we checked it:** Clara judged all 33 items; the AI gave no suggested judgement and only counted them.
- **Commit / PR:** branch `integration`

### 2026-12-30 - Slow chat answers on the live site: database connections reused (NFR-001)
- **Who:** Mia
- **Tool:** Claude Code (measurement, code, tests, deployment)
- **What we asked:** Mia tried the new version on Azure: about 20 s per answer on the screen. Find the cause and fix it.
- **What came back:** `backend/dbpool.py` (connections kept open while the server runs), used by the chat, search, login and admin modules; `tests/test_dbpool.py` (9 tests); the processor-only PyTorch line in `requirements.txt`. Search, prompts, answer checks and database schema not changed.
- **What was wrong, and how it was caught:** not the size of the server and not the answer model (2 to 3 s). Timing each step from Mia's computer against Neon showed about 16 to 18 s spent opening 4 or 5 new connections per answer: the application is in Denmark, the database in Ohio. It was not visible in our tests, because the local database is on the same computer. The first version of the new tests failed: their empty test database had no pgvector extension.
- **How we checked it:** same questions from Mia's computer: 21.7 to 25.4 s before, 3.3 to 4.5 s after. On the live site (`query_log`): 12.3 to 15.6 s before; 3.8 to 4.8 s after (5 questions), 10.4 s for the first question after the restart. Full pytest: 693 passed, 1 skipped, 2 failed because the test folder had no `data/`; both pass with the images. One user at a time; not measured with several users.
- **Commit / PR:** branch `exp/db-pool`, PR #48

### 2026-12-30 - Final report, presentation and tests on the live site (brief 11.2)
- **Who:** Clara
- **Tool:** Claude Code
- **What we asked:** list what was left before submission; prepare a test sheet for the live site; complete the final report and the presentation with our test results, Mia's deployment texts and the current counts; package the source code.
- **What came back:** a use-case test sheet; the report completed (Table 7, latency, limitations, deployment, roles, Figure 1, Gantt chart, View source screenshot); counts and the weekly commit chart of the presentation updated; the source zip built from `main` with `git archive`. The tests on the live site were run by Clara, not by the AI.
- **What was wrong, and how it was caught:** (1) The AI gave Clara a new list of tests without using the test sheet prepared earlier; Clara asked about the sheet. (2) The first update of the report left "687 tests" in one paragraph, kept the yellow highlight of the placeholders and numbered the deployment steps twice; caught by the AI's search and page rendering of the exported PDF. (3) The weekly commit chart of the presentation stopped in mid-December and gave 7 commits for a week that had 9; caught by comparing it with `git log`.
- **How we checked it:** numbers compared with the repository, GitHub and the screenshots of the live site; full pytest; Clara read the changed pages of the report.
