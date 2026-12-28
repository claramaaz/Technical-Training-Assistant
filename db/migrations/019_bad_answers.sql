-- 019: "Bad answers" in the QA queue (UC-04, FR-010; asked by the supervisor, reported by Clara).
-- The queue shows each answer rated bad with its main figure; query_log did not keep it.
-- Our choice: the first figure of the result, the one shown in large. Older rows have none.
ALTER TABLE query_log ADD COLUMN main_figure_id bigint REFERENCES figures(id) ON DELETE SET NULL;
-- "Handled": the Admin looked at the answer and it leaves the list. A new rating opens it again.
ALTER TABLE answer_ratings ADD COLUMN handled_at timestamptz;
ALTER TABLE answer_ratings ADD COLUMN handled_by bigint REFERENCES users(id) ON DELETE SET NULL;
