import asyncio
import importlib

import pytest
from fastapi import HTTPException

import app


class Upload:
    async def read(self):
        return b"img"


def post(text="", files=()):
    return asyncio.run(app.post_message(text=text, files=list(files), x_token=None))


def test_password_check(monkeypatch):
    monkeypatch.setattr(app, "PASSWORD", "s3cret")
    app.auth("s3cret")
    for wrong in (None, "", "nope"):
        with pytest.raises(HTTPException) as error:
            app.auth(wrong)
        assert error.value.status_code == 401


def test_exposing_the_server_requires_a_password(monkeypatch):
    monkeypatch.setenv("HOST", "0.0.0.0")
    with pytest.raises(SystemExit):
        importlib.reload(app)
    monkeypatch.delenv("HOST")
    importlib.reload(app)


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(app, "PASSWORD", "")
    monkeypatch.setattr(app.core, "start_task", lambda text, blobs: calls.append((text, blobs)) or True)
    return calls


def test_message_is_trimmed_and_started(started):
    assert post("  a gear  ") == {"ok": True}
    assert started == [("a gear", [])]


def test_image_only_message_gets_default_text(started):
    post(files=[Upload()])
    assert started == [("See the attached image.", [b"img"])]


def test_empty_message_is_rejected(started):
    with pytest.raises(HTTPException) as error:
        post("   ")
    assert error.value.status_code == 400
    assert started == []


def test_busy_agent_returns_409(monkeypatch):
    monkeypatch.setattr(app, "PASSWORD", "")
    monkeypatch.setattr(app.core, "start_task", lambda *a: False)
    with pytest.raises(HTTPException) as error:
        post("a gear")
    assert error.value.status_code == 409
