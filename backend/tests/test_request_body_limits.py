import httpx
import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport

import app as backend_app
from app import LimitBodySizeMiddleware


class ChunkedBody(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]):
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk

    async def aclose(self):
        pass


@pytest.mark.asyncio
async def test_request_limits_count_chunked_bodies_and_allow_larger_uploads(
    monkeypatch,
):
    monkeypatch.setattr(backend_app, "MAX_REQUEST_BODY_SIZE", 5)
    monkeypatch.setattr(backend_app, "MAX_UPLOAD_REQUEST_BODY_SIZE", 8)

    app = FastAPI()
    app.add_middleware(LimitBodySizeMiddleware)

    @app.post("/ordinary")
    @app.post("/api/video/upload")
    async def read_body(request: Request):
        body = await request.body()
        return {
            "length": len(body),
            "content_length": request.headers.get("content-length"),
        }

    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        allowed = await client.post(
            "/api/video/upload", content=ChunkedBody([b"1234", b"56"])
        )
        assert allowed.status_code == 200
        assert allowed.json() == {"length": 6, "content_length": None}

        rejected = await client.post(
            "/ordinary", content=ChunkedBody([b"123", b"456"])
        )
        assert rejected.status_code == 413

        upload_too_large = await client.post(
            "/api/video/upload", content=ChunkedBody([b"1234", b"56789"])
        )
        assert upload_too_large.status_code == 413
