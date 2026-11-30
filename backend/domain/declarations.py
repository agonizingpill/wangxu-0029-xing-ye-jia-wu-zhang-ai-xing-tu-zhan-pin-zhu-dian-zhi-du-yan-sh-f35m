"""Freeze independent passing evidence for every card of a physical plate."""
from pydantic import BaseModel
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.calibration import active_batch, batch_samples, lock_switch
from domain.exhibits import Ref, current_mutable


class DeclarationInput(BaseModel):
    declaration_ref: Ref


def declaration(conn, code, version):
    row = conn.execute(
        "SELECT * FROM access_declarations WHERE exhibit_code=%s AND version=%s", (code, version),
    ).fetchone()
    if row is None:
        raise DomainError(404, "No accessibility declaration for this version")
    return row


def certify(conn, code, version, body, actor):
    lock_switch(conn)
    current_mutable(conn, code, version)
    batch = active_batch(conn)
    rows = conn.execute(
        "SELECT c.code AS card, array_agg(t.id ORDER BY t.id) FILTER "
        "(WHERE s.eligible AND s.training_digest=%s) AS passing "
        "FROM route_cards c LEFT JOIN reader_traces t "
        "ON (c.exhibit_code,c.version,c.code)=(t.exhibit_code,t.version,t.card_code) "
        "LEFT JOIN trace_evaluations s ON s.trace_id=t.id "
        "WHERE c.exhibit_code=%s AND c.version=%s GROUP BY c.code ORDER BY c.code",
        (batch["training_digest"], code, version),
    ).fetchall()
    if not rows:
        raise DomainError(409, "The exhibit needs reference cards before declaration")
    for row in rows:
        if len(row["passing"] or []) < 2:
            raise DomainError(
                409, f"Card {row['card']} needs two independent complete blind readings "
                "under the active reference batch"
            )
    evidence = [{"card": row["card"], "trace_ids": row["passing"][:2]} for row in rows]
    conn.execute(
        "INSERT INTO access_declarations (exhibit_code,version,declaration_ref,route_evidence,issued_by,batch_id) "
        "VALUES (%s,%s,%s,%s,%s,%s)", (code, version, body.declaration_ref, Jsonb(evidence), actor, batch["id"]),
    )
    return declaration(conn, code, version)


def evidence(conn, code, version):
    signed = declaration(conn, code, version)
    batch = None
    if signed["batch_id"] is not None:
        row = conn.execute("SELECT * FROM reference_batches WHERE id=%s", (signed["batch_id"],)).fetchone()
        if row is not None:
            batch = {**row, "samples": batch_samples(conn, row["id"])}
    trace_ids = [trace_id for card in signed["route_evidence"] for trace_id in card["trace_ids"]]
    trials = []
    if trace_ids:
        trials = conn.execute(
            "SELECT t.id, t.card_code, t.reader_ref, t.trial_ref, t.blindfolded, t.recorded_by, "
            "e.training_digest, e.report, e.eligible FROM reader_traces t "
            "LEFT JOIN trace_evaluations e ON e.trace_id=t.id "
            "WHERE t.id = ANY(%s) ORDER BY t.id",
            (trace_ids,),
        ).fetchall()
    return {"declaration": signed, "reference_batch": batch, "trials": trials}
