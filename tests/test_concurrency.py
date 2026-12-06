"""Two extract calls must overlap. A blocking endpoint would run them one after another."""

import time

import anyio
import httpx
from invoice_extractor.api import app
from invoice_extractor.schema import InvoiceExtraction
from tests.conftest import tiny_png


def test_two_extracts_run_at_the_same_time(monkeypatch):
    starts: list[float] = []

    def slow(*_args, **_kwargs):
        starts.append(time.perf_counter())
        time.sleep(0.4)
        return InvoiceExtraction()

    monkeypatch.setattr("invoice_extractor.api.extract_bytes", slow)
    png = tiny_png()

    async def both() -> float:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:

            async def once() -> None:
                response = await client.post(
                    "/v1/extract",
                    files={"file": ("blank.png", png, "image/png")},
                )
                assert response.status_code == 200

            started = time.perf_counter()
            async with anyio.create_task_group() as group:
                group.start_soon(once)
                group.start_soon(once)
            return time.perf_counter() - started

    elapsed = anyio.run(both)
    assert len(starts) == 2
    # Serialized sleeps would start about 0.4s apart and finish after 0.8s.
    assert abs(starts[0] - starts[1]) < 0.25
    assert elapsed < 0.7
