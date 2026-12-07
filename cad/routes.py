"""HTTP endpoints."""
import hmac
import os
import queue
import re
import threading
import time
import uuid

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from . import agui, state, stt
from .agent import run_agent
from .config import MODELS, ROOT
from .state import clean, last_active, resets, stop_flags
from .tools import DEFAULT_COLOR, clean_params, execute_cadquery

router = APIRouter()
_claim = threading.Lock()


class ChatReq(BaseModel):
    session_id: str
    message: str


class RerunReq(BaseModel):
    session_id: str
    code: str
    params: dict[str, int | float]
    color: str = DEFAULT_COLOR
    finish: str = "satin"


def stream_run(sid: str, work):
    """Run work(emit) on a thread and stream what it emits to the browser as AG-UI events (server-sent events).
    Only one run per session at a time, because every run uses the same sandbox."""
    with _claim:
        free = sid not in state.busy
        if free:
            state.busy.add(sid)
    if not free:
        busy_error = agui.sse(agui.run_error("Still working on the last request. Try again in a moment."))
        return StreamingResponse(iter([busy_error]), media_type="text/event-stream")

    q, run_id, failed = queue.Queue(), uuid.uuid4().hex[:12], []

    def emit(kind, data):
        if kind == "error":
            failed.append(True)
        for event in agui.translate(kind, data):
            q.put(event)

    def runner():
        q.put(agui.run_started(sid, run_id))
        try:
            work(emit)
        except Exception as e:
            emit("error", f"{type(e).__name__}: {e}")
        finally:
            state.busy.discard(sid)
            if not failed:
                q.put(agui.run_finished(sid, run_id))
            q.put(None)

    threading.Thread(target=runner, daemon=True).start()

    def stream():
        while (item := q.get()) is not None:
            yield agui.sse(item)

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.post("/api/chat")
def chat(req: ChatReq):
    sid = clean(req.session_id)
    last_active[sid] = time.time()
    return stream_run(sid, lambda emit: run_agent(sid, req.message, emit))


@router.post("/api/rerun")
def rerun(req: RerunReq):
    """The user moved a slider: rebuild the same code with new values. No language model is involved."""
    sid = clean(req.session_id)
    if len(req.code) > 30_000:
        raise HTTPException(status_code=413, detail="Code too long")
    params = clean_params(req.params)
    last_active[sid] = time.time()

    def work(emit):
        result = execute_cadquery(sid, req.code, req.color, req.finish, emit, params, rerun=True)
        if result["ok"]:  # the agent is told on the user's next message
            state.param_notes[sid] = ("[The user moved the sliders. The current parameter values are "
                                      f"{params}. Treat these as the new baseline and pass them in params.]")

    return stream_run(sid, work)


@router.post("/api/stop")
def stop(req: ChatReq):
    stop_flags.add(clean(req.session_id))  # the run ends after the step that is in flight
    return {"ok": True}


@router.post("/api/reset")
def reset(req: ChatReq):
    sid = clean(req.session_id)
    resets[sid] = resets.get(sid, 0) + 1  # fresh LangGraph thread = fresh conversation
    state.param_notes.pop(sid, None)
    return {"ok": True}  # the sandbox stays warm for the next design


@router.get("/api/voice-token")
def voice_token(session_id: str):
    try:
        from livekit import api
        sid = clean(session_id)
        # A new room for every call: LiveKit only dispatches the agent when a room is first created.
        room = f"cad-{sid}-{uuid.uuid4().hex[:6]}"
        jwt = (api.AccessToken(os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"])
               .with_identity(f"user-{sid}")
               .with_grants(api.VideoGrants(room_join=True, room=room))
               .with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name="cad-agent")]))
               .to_jwt())
        return {"url": os.environ["LIVEKIT_URL"], "token": jwt}
    except Exception as e:
        return JSONResponse({"detail": f"Voice is not configured: {type(e).__name__}: {e}"}, status_code=503)


@router.post("/api/transcribe")
async def transcribe(request: Request):
    """The dictation button: audio recorded in the browser in, plain text out. The text goes into the message box;
    nothing is sent to the agent until the person presses Send."""
    audio = await request.body()
    if not audio:
        raise HTTPException(status_code=400, detail="No audio received")
    if len(audio) > stt.MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Recording too long")
    try:
        text = await run_in_threadpool(stt.transcribe, audio, request.headers.get("content-type", ""))
    except stt.NotConfigured as e:
        return JSONResponse({"detail": str(e)}, status_code=503)
    except Exception as e:
        return JSONResponse({"detail": f"Transcription failed: {type(e).__name__}"}, status_code=502)
    return {"text": text}


@router.put("/api/internal/upload/{sid}/{name}")
async def upload(sid: str, name: str, request: Request, x_upload_token: str = Header("")):
    """The voice worker runs on another machine; it sends the files it built here."""
    expected = os.getenv("UPLOAD_TOKEN", "")
    if not expected or not hmac.compare_digest(x_upload_token.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Bad upload token")
    if sid != clean(sid) or not re.fullmatch(r"[0-9a-f]{8}(_s\d{1,2})?\.(glb|step)", name):
        raise HTTPException(status_code=400, detail="Bad file name")
    body = await request.body()
    if len(body) > 25_000_000:
        raise HTTPException(status_code=413, detail="File too large")
    folder = MODELS / sid
    folder.mkdir(exist_ok=True)
    (folder / name).write_bytes(body)
    last_active[sid] = time.time()  # so the janitor cleans it up later
    return {"ok": True}


@router.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")
