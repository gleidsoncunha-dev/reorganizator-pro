CREATE INDEX items_by_parent ON items (run_id, parent, name);

CREATE INDEX suggestions_by_target ON suggestions (classification_id, target) WHERE target IS NOT NULL;

CREATE INDEX operations_by_target ON operations (plan_id, target);

CREATE INDEX items_by_depth ON items (run_id, depth);
