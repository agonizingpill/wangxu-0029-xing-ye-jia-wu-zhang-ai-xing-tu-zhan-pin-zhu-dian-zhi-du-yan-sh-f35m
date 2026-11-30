CREATE TABLE reference_batches (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ref text NOT NULL UNIQUE,
    status text NOT NULL DEFAULT 'staged' CHECK (status IN ('staged','active','replaced')),
    training_digest text CHECK(length(training_digest)=64),
    report jsonb CHECK(jsonb_typeof(report)='object'),
    staged_by text REFERENCES users(username),
    staged_at timestamptz NOT NULL DEFAULT now(),
    activated_at timestamptz
);
CREATE UNIQUE INDEX reference_batches_one_active ON reference_batches(status) WHERE status='active';
ALTER TABLE reference_trace_examples DROP CONSTRAINT reference_trace_examples_pkey;
ALTER TABLE reference_trace_examples ADD COLUMN batch_id bigint REFERENCES reference_batches(id);
CREATE UNIQUE INDEX reference_trace_examples_batch_code ON reference_trace_examples(batch_id, code);
ALTER TABLE access_declarations ADD COLUMN batch_id bigint REFERENCES reference_batches(id);
