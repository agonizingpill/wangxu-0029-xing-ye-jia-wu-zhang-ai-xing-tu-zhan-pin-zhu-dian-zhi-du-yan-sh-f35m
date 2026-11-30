"""Seed the East Pier planetarium exhibit and synthetic approved reading summaries."""
from hashlib import sha256
import json
from random import Random


def seed(conn):
    conn.execute(
        "INSERT INTO tactile_exhibits (code,title) VALUES ('ORION-DEMO','东码头猎户触读盘') ON CONFLICT DO NOTHING"
    )
    conn.execute(
        "INSERT INTO exhibit_versions (exhibit_code,version,plate_serial,revised_by) "
        "VALUES ('ORION-DEMO',1,'PLATE-ORION-01','admin') ON CONFLICT DO NOTHING"
    )
    generator = Random(2907)
    readings = [(f"TOUCH-REF-{index:02}", generator.gauss(610, 60), generator.gauss(2.2, .35),
                 generator.uniform(.12, .62), generator.uniform(65, 160)) for index in range(1, 31)]
    rows = [{"code": code, "median_dwell": dwell, "p90_drift": drift,
             "mean_retries": retries, "dwell_range": span}
            for code, dwell, drift, retries, span in readings]
    digest = sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    conn.execute(
        "INSERT INTO reference_batches (ref,status,training_digest,activated_at) "
        "VALUES ('REF-BASELINE','active',%s,now()) ON CONFLICT (ref) DO NOTHING", (digest,),
    )
    baseline = conn.execute("SELECT id FROM reference_batches WHERE ref='REF-BASELINE'").fetchone()
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO reference_trace_examples (batch_id,code,median_dwell,p90_drift,mean_retries,dwell_range) "
            "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            [(baseline["id"], *reading) for reading in readings],
        )
