-- 014: review and correction of figures by an Admin (UC-04; FR-003, BR-003).
--  - figures.hidden: a removed figure is kept as a hidden record, never deleted, so the history stays
--    complete and the admin can restore it (UC-04 A2). The searchable_* views leave it out, so it is
--    excluded from every later search (the image and text vector views join searchable_figures).
--  - figure_reviews: who did what and when on a figure (UC-04 step 5): confirmed, corrected (with the
--    old and new values), removed, restored, or a note when the admin cannot decide yet (A1).
--  - figure_flags.resolution: also "removed" (the report was closed because the figure was removed).
ALTER TABLE figures ADD COLUMN hidden boolean NOT NULL DEFAULT false;

-- Same columns as in 001 (CREATE OR REPLACE VIEW must keep them), only the WHERE changes.
CREATE OR REPLACE VIEW searchable_figures AS
SELECT f.id, f.document_id, f.figure_number, f.chapter, f.caption, f.pdf_page, f.printed_page, f.status,
       f.needs_review, f.rotation, f.bbox, f.caption_bbox, f.image_path, f.thumbnail_path, f.search_text,
       f.embedding, d.title AS handbook
FROM figures f
JOIN documents d ON d.id = f.document_id
WHERE d.searchable AND NOT f.hidden;

CREATE OR REPLACE VIEW searchable_figure_refs AS
SELECT r.*, f.document_id
FROM figure_refs r
JOIN figures f   ON f.id = r.figure_id
JOIN documents d ON d.id = f.document_id
WHERE d.searchable AND NOT f.hidden;

CREATE TABLE figure_reviews (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    figure_id   bigint      NOT NULL REFERENCES figures(id) ON DELETE CASCADE,
    admin_id    bigint      REFERENCES users(id) ON DELETE SET NULL,
    action      text        NOT NULL,
    changes     jsonb,                              -- corrected: {"caption": ["old", "new"], ...}
    note        text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT figure_reviews_action_valid CHECK (action IN ('confirmed', 'corrected', 'removed', 'restored', 'note')),
    CONSTRAINT figure_reviews_note_valid   CHECK (note IS NULL OR (btrim(note) <> '' AND char_length(note) <= 1000))
);
CREATE INDEX figure_reviews_figure ON figure_reviews (figure_id, created_at DESC);

ALTER TABLE figure_flags DROP CONSTRAINT figure_flags_resolution_valid;
ALTER TABLE figure_flags ADD CONSTRAINT figure_flags_resolution_valid
    CHECK (resolution IS NULL OR resolution IN ('dismissed', 'corrected', 'removed'));
