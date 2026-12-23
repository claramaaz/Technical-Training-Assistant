-- 015: which figure was returned with low confidence (FR-003: the admin queue lists the figures flagged
-- by a user OR by low search confidence; FR-002). query_log kept the best score but not the figure.
-- Our choice: the first (best) figure of a low-confidence result, the one the learner sees first.
-- Rows written before this migration have no figure and stay out of the queue.
ALTER TABLE query_log ADD COLUMN low_confidence_figure_id bigint REFERENCES figures(id) ON DELETE SET NULL;
CREATE INDEX query_log_low_confidence_figure ON query_log (low_confidence_figure_id, asked_at)
    WHERE low_confidence_figure_id IS NOT NULL;
