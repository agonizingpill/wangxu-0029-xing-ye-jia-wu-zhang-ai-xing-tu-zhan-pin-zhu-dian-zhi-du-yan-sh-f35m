"""Maintain trusted training examples of manually checked tactile traces."""
from hashlib import sha256
import json

from pydantic import BaseModel, Field

from core.errors import DomainError
from domain.exhibits import Ref


FEATURES = ("median_dwell", "p90_drift", "mean_retries", "dwell_range")
COLUMNS = "code,median_dwell,p90_drift,mean_retries,dwell_range"
BASELINE_REF = "REF-BASELINE"
MIN_REFERENCE_ROWS = 12
# Serializes the reference batch switch against scoring and declaration signing.
SWITCH_LOCK = 884302


class ExampleInput(BaseModel):
    code: Ref
    median_dwell: float = Field(ge=150, le=3500)
    p90_drift: float = Field(ge=0, le=25)
    mean_retries: float = Field(ge=0, le=10)
    dwell_range: float = Field(ge=0, le=3350)


class BatchInput(BaseModel):
    ref: Ref
    samples: list[ExampleInput] = Field(min_length=MIN_REFERENCE_ROWS)


def digest_of(rows):
    return sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def lock_switch(conn):
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (SWITCH_LOCK,))


def active_batch(conn):
    row = conn.execute("SELECT * FROM reference_batches WHERE status='active'").fetchone()
    if row is None:
        raise DomainError(409, "No active reference sample batch")
    return row


def batch_samples(conn, batch_id):
    return conn.execute(
        f"SELECT {COLUMNS} FROM reference_trace_examples WHERE batch_id=%s ORDER BY code", (batch_id,),
    ).fetchall()


def snapshot(conn):
    batch = active_batch(conn)
    refs = batch_samples(conn, batch["id"])
    if len(refs) < MIN_REFERENCE_ROWS:
        raise DomainError(409, "At least twelve approved reference readings are required")
    return refs, batch["training_digest"]


def stage(conn, body, actor):
    codes = [sample.code for sample in body.samples]
    if len(set(codes)) != len(codes):
        raise DomainError(422, "Each reference reading should appear only once in a batch")
    batch = conn.execute(
        "INSERT INTO reference_batches (ref,staged_by) VALUES (%s,%s) RETURNING *", (body.ref, actor),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO reference_trace_examples (batch_id,code,median_dwell,p90_drift,mean_retries,dwell_range) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            [(batch["id"], sample.code, sample.median_dwell, sample.p90_drift,
              sample.mean_retries, sample.dwell_range) for sample in body.samples],
        )
    return {**batch, "samples": batch_samples(conn, batch["id"])}


def batches(conn):
    return conn.execute("SELECT * FROM reference_batches ORDER BY id").fetchall()


def batch(conn, ref):
    row = conn.execute("SELECT * FROM reference_batches WHERE ref=%s", (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "Reference sample batch not found")
    return {**row, "samples": batch_samples(conn, row["id"])}


def ensure_baseline_batch(conn):
    """Attach pre-batch reference readings and declarations to a baseline batch."""
    if conn.execute("SELECT 1 FROM reference_batches LIMIT 1").fetchone() is None:
        refs = conn.execute(f"SELECT {COLUMNS} FROM reference_trace_examples ORDER BY code").fetchall()
        if refs:
            baseline = conn.execute(
                "INSERT INTO reference_batches (ref,status,training_digest,activated_at) "
                "VALUES (%s,'active',%s,now()) RETURNING id",
                (BASELINE_REF, digest_of(refs)),
            ).fetchone()
            conn.execute("UPDATE reference_trace_examples SET batch_id=%s WHERE batch_id IS NULL", (baseline["id"],))
            conn.execute("UPDATE access_declarations SET batch_id=%s WHERE batch_id IS NULL", (baseline["id"],))
    column = conn.execute(
        "SELECT is_nullable FROM information_schema.columns "
        "WHERE table_name='reference_trace_examples' AND column_name='batch_id'"
    ).fetchone()
    unlinked = conn.execute("SELECT 1 FROM reference_trace_examples WHERE batch_id IS NULL LIMIT 1").fetchone()
    if column and column["is_nullable"] == "YES" and unlinked is None:
        conn.execute("ALTER TABLE reference_trace_examples ALTER COLUMN batch_id SET NOT NULL")
