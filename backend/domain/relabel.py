"""Switch the active reference sample batch and re-score unsigned plates atomically."""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.calibration import MIN_REFERENCE_ROWS, batch_samples, digest_of, lock_switch
from domain.evaluations import regrade_current_unsigned
from domain.tactile_model import fit


def activate(conn, ref, _actor):
    lock_switch(conn)
    batch = conn.execute("SELECT * FROM reference_batches WHERE ref=%s FOR UPDATE", (ref,)).fetchone()
    if batch is None:
        raise DomainError(404, "Reference sample batch not found")
    if batch["status"] != "staged":
        raise DomainError(409, f"Reference sample batch is already {batch['status']}")
    samples = batch_samples(conn, batch["id"])
    if len(samples) < MIN_REFERENCE_ROWS:
        raise DomainError(409, "At least twelve approved reference readings are required")
    digest = digest_of(samples)
    bundle = fit(samples)
    rescored = regrade_current_unsigned(conn, samples, digest, bundle)
    conn.execute("UPDATE reference_batches SET status='replaced' WHERE status='active'")
    report = {"limits": bundle["limits"], "explained_variance": bundle["explained_variance"],
              "training_rows": len(samples)}
    active = conn.execute(
        "UPDATE reference_batches SET status='active', training_digest=%s, report=%s, activated_at=now() "
        "WHERE id=%s RETURNING *",
        (digest, Jsonb(report), batch["id"]),
    ).fetchone()
    return {**active, "rescored_traces": rescored}
