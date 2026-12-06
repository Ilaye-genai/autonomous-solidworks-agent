"""Web UI server. Run on the VM:  python app.py   then open http://127.0.0.1:8000

Setup (inside your venv, in this folder):
  pip install fastapi uvicorn python-multipart pillow pywin32 python-dotenv langchain-openai deepagents
  pip install -U langchain-scaledown        (optional, for ScaleDown summarization)
.env needs OPENROUTER_API_KEY. Optional: MODEL, CRITIC=off, CRITIC_MODEL, SCALEDOWN_API_KEY,
HOST, PORT, UI_PASSWORD. The page is local-only unless you set HOST, and then UI_PASSWORD is required.
Keep sw_prelude.py, inspect_model.py, capture_views.py and skills.md in this same folder.
"""
import hmac
import os

import uvicorn
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse

import core

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
PASSWORD = os.getenv("UI_PASSWORD", "")
if not PASSWORD and HOST not in ("127.0.0.1", "localhost"):
    raise SystemExit("Set UI_PASSWORD in .env before exposing the page beyond this computer.")

app = FastAPI()


def auth(token):
    if PASSWORD and not hmac.compare_digest(token or "", PASSWORD):
        raise HTTPException(status_code=401, detail="Wrong password")


@app.get("/")
def index():
    return FileResponse(os.path.join(core.HERE, "static", "index.html"))


@app.get("/api/state")
def get_state(x_token: str = Header(None)):
    auth(x_token)
    return core.state()


@app.get("/api/events")
def get_events(since: int = 0, x_token: str = Header(None)):
    auth(x_token)
    return {"events": core.events_since(since), "busy": core.STATE["busy"],
            "cost": core.cost_summary()}


@app.post("/api/message")
async def post_message(text: str = Form(""), files: list[UploadFile] = File(default=[]),
                       x_token: str = Header(None)):
    auth(x_token)
    blobs = [await f.read() for f in files]
    text = text.strip() or ("See the attached image." if blobs else "")
    if not text:
        raise HTTPException(status_code=400, detail="Empty message")
    if not core.start_task(text, blobs):
        raise HTTPException(status_code=409, detail="The agent is busy")
    return {"ok": True}


@app.post("/api/stop")
def post_stop(x_token: str = Header(None)):
    auth(x_token)
    core.request_stop()
    return {"ok": True}


@app.post("/api/new")
def post_new(x_token: str = Header(None)):
    auth(x_token)
    if not core.reset_design():
        raise HTTPException(status_code=409, detail="The agent is busy")
    return core.state()


@app.post("/api/transcribe")
async def post_transcribe(audio: UploadFile = File(...), x_token: str = Header(None)):
    auth(x_token)
    try:
        return {"text": core.transcribe(await audio.read())}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Speech to text failed: {e}")


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)