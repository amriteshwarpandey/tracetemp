from typing import Annotated

from fastapi import APIRouter, Header, Request
from starlette.concurrency import run_in_threadpool

from app.core.cache import rate_limit
from app.core.errors import Unprocessable
from app.ingestion import MAX_BODY, accept

router = APIRouter(tags=["ingestion"])


@router.post("/ingest", status_code=202)
async def ingest(
    request: Request,
    x_device: Annotated[str, Header(max_length=40)],
    x_signature: Annotated[str, Header(max_length=128)],
) -> dict:
    """Receive a signed batch of readings.

    `X-Signature` is the hex HMAC-SHA256 of the raw body, keyed with the device key. Sending a batch
    again is safe. The response has the server time, so a device can correct its clock.
    """
    body = bytearray()
    async for chunk in request.stream():  # stop reading early instead of buffering a huge body
        body += chunk
        if len(body) > MAX_BODY:
            raise Unprocessable("The message is too large.")

    def work() -> dict:
        rate_limit(f"ingest:{x_device}", 120)
        return accept(x_device, bytes(body), x_signature)

    return await run_in_threadpool(work)
