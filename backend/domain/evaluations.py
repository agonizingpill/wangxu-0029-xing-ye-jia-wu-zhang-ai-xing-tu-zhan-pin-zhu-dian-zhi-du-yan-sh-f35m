"""Combine measured trace quality with exact card coverage."""
from psycopg.types.json import Jsonb

from domain.calibration import lock_switch, snapshot
from domain.cards import card
from domain.exhibits import current_mutable
from domain.tactile_model import fit, score_trace
from domain.traces import trace


def assess(conn, attempt, samples, bundle=None):
    reference = card(conn, attempt["exhibit_code"], attempt["version"], attempt["card_code"])
    observations = attempt["contacts"]
    bundle = bundle or fit(samples)
    score = score_trace(bundle, observations)
    exact = [row["marker_code"] for row in observations] == [point["code"] for point in reference["points"]]
    score.update({"complete_route": exact, "blindfolded": attempt["blindfolded"], "training_rows": len(samples)})
    eligible = exact and attempt["blindfolded"] and score["within_reference"]
    return score, eligible


def store(conn, trace_id, digest, score, eligible):
    return conn.execute(
        "INSERT INTO trace_evaluations (trace_id,training_digest,report,eligible) VALUES (%s,%s,%s,%s) "
        "ON CONFLICT (trace_id) DO UPDATE SET training_digest=EXCLUDED.training_digest, "
        "report=EXCLUDED.report, eligible=EXCLUDED.eligible RETURNING *",
        (trace_id, digest, Jsonb(score), eligible),
    ).fetchone()


def evaluate(conn, trace_id):
    lock_switch(conn)
    attempt = trace(conn, trace_id)
    code, version = attempt["exhibit_code"], attempt["version"]
    current_mutable(conn, code, version)
    samples, digest = snapshot(conn)
    score, eligible = assess(conn, attempt, samples)
    return store(conn, trace_id, digest, score, eligible)


def regrade_current_unsigned(conn, samples, digest, bundle):
    """Re-score every trial on each exhibit's latest unsigned version under a new batch."""
    pending = conn.execute(
        "SELECT t.id FROM reader_traces t "
        "JOIN (SELECT exhibit_code, max(version) AS version FROM exhibit_versions GROUP BY exhibit_code) cur "
        "ON (cur.exhibit_code,cur.version)=(t.exhibit_code,t.version) "
        "WHERE NOT EXISTS (SELECT 1 FROM access_declarations d "
        "                  WHERE (d.exhibit_code,d.version)=(t.exhibit_code,t.version)) "
        "ORDER BY t.id"
    ).fetchall()
    for row in pending:
        attempt = trace(conn, row["id"])
        score, eligible = assess(conn, attempt, samples, bundle)
        store(conn, row["id"], digest, score, eligible)
    return len(pending)
