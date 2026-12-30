-- 017: what each figure shows, in words, for the chat model that cannot see the drawing.
-- Written by a model that reads images (ingestion/describe_figures.py), so it can be wrong: it starts as
-- "pending" and only an Admin makes it "approved" (corrected first if needed) or "rejected" in the QA page.
-- BR-004: search and chat read ONLY the view, that is only descriptions a person approved, and only of
-- figures that can be shown (licence known, handbook loaded, figure not removed).
CREATE TABLE figure_descriptions (
    figure_id   bigint      PRIMARY KEY REFERENCES figures(id) ON DELETE CASCADE,
    description text        NOT NULL,
    model       text        NOT NULL,                 -- the model that wrote the first version
    prompt      text        NOT NULL,                 -- file name in backend/prompts, without .txt
    status      text        NOT NULL DEFAULT 'pending',
    reviewed_by bigint      REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT figure_descriptions_text_valid   CHECK (btrim(description) <> '' AND char_length(description) <= 6000),
    CONSTRAINT figure_descriptions_status_valid CHECK (status IN ('pending', 'approved', 'rejected')),
    CONSTRAINT figure_descriptions_reviewed     CHECK (status = 'pending' OR reviewed_at IS NOT NULL)
);

CREATE VIEW searchable_figure_descriptions AS
SELECT s.figure_id AS id, s.description, f.document_id
FROM figure_descriptions s
JOIN searchable_figures f ON f.id = s.figure_id
WHERE s.status = 'approved';

-- The history of a figure also says who approved or rejected its description.
ALTER TABLE figure_reviews DROP CONSTRAINT figure_reviews_action_valid;
ALTER TABLE figure_reviews ADD CONSTRAINT figure_reviews_action_valid CHECK (action IN
    ('confirmed', 'corrected', 'removed', 'restored', 'note', 'description_approved', 'description_rejected'));
