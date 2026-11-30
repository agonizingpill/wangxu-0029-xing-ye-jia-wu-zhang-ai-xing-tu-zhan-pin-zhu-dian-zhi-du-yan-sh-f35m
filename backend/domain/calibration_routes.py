"""Stage and switch reference sample batches under conservator credentials."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.calibration import BatchInput, batch, batches, stage
from domain.relabel import activate

router = APIRouter(tags=["Reference sample batches"])


@router.post("/reference-batches", status_code=201)
def register(body: BatchInput, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return stage(conn, body, actor["username"])


@router.get("/reference-batches")
def listing(_actor=Depends(allow())):
    with transaction() as conn:
        return batches(conn)


@router.get("/reference-batches/{ref}")
def detail(ref: str, _actor=Depends(allow())):
    with transaction() as conn:
        return batch(conn, ref)


@router.post("/reference-batches/{ref}/activate")
def switch(ref: str, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return activate(conn, ref, actor["username"])
