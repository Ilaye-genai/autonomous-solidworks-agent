"""CAD agent backend: chat -> LLM -> CadQuery code -> Daytona sandbox -> GLB/STEP -> browser."""
import hmac, json, os, queue, re, shutil, threading, time, uuid
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from daytona import Daytona
from daytona.v0 import CreateSandboxFromImageParams, Image, Resources
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain.agents import create_agent
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.errors import GraphRecursionError
from pydantic import BaseModel

MAX_STEPS = 12  # max tool calls per user message
ROOT = Path(__file__).parent
MODELS = Path("/tmp/models") if os.getenv("VERCEL") else ROOT / "models"
MODELS.mkdir(parents=True, exist_ok=True)

# PROVIDER=deepseek (default) or PROVIDER=openrouter, set in .env
if os.getenv("PROVIDER", "deepseek") == "openrouter":
    from langchain_openai import ChatOpenAI
    model = ChatOpenAI(model=os.environ["MODEL"], base_url="https://openrouter.ai/api/v1",
                       api_key=os.environ["OPENROUTER_API_KEY"])
else:
    from langchain_deepseek import ChatDeepSeek
    model = ChatDeepSeek(model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"), temperature=0, max_retries=6)

daytona = Daytona()  # reads DAYTONA_API_KEY from the environment

sandboxes: dict = {}   # session id -> Daytona sandbox
emitters: dict = {}    # session id -> function that streams events to the browser
resets: dict = {}      # session id -> number of 'New design' resets (new LangGraph thread each time)
last_active: dict = {}  # session id -> last time the user did anything
timers: dict = {}      # session id -> seconds spent in sandbox during the current request
MAX_SANDBOXES = int(os.getenv("MAX_SANDBOXES", 5))   # cap so a public demo can't burn all your credit
IDLE_MINUTES = int(os.getenv("IDLE_MINUTES", 30))    # idle sessions are wiped (sandbox + files)

DEFAULT_COLOR = "#8fa1b3"
FINISHES = {"matte": (0.0, 0.9), "satin": (0.15, 0.5), "glossy": (0.0, 0.15), "metallic": (1.0, 0.3)}

SYSTEM = """You are a CAD design agent. You design 3D parts by writing CadQuery (Python) and running them with the run_cadquery tool.

Rules for the code you send:
- `cadquery` is already imported as `cq`. Units are millimetres.
- Each call runs a fresh, complete script: always resend the whole design, never a fragment.
- The script must end with a variable named `result` (a cq.Workplane, cq.Shape or cq.Assembly).
- Do not write files or call show_object; the tool exports STEP and GLB for you.

Appearance:
- The run_cadquery tool also takes `color` (hex like "#c0392b") and `finish` (matte, satin, glossy or metallic).
- If the user names a colour or material, use it. To recolour, run the same code again with a new color.
- If they don't, pick a fitting default (for example steel grey, metallic, for mechanical parts).

How to work:
- Plan the main body first, then add features (holes, fillets, chamfers) in separate steps so errors are easy to locate.
- Use named variables for key dimensions so changes are easy.
- After each run, read the metrics (valid, solids, volume, size) and check them against what the user asked for.
- If a run fails, read the error, fix the cause, and do not repeat the same attempt.
- When finished, tell the user briefly what you built and its main dimensions."""

# Appended to every script: exports STEP + coloured GLB and prints metrics.
FOOTER = '''
import json, trimesh
from cadquery import exporters
def _shape(r):
    if isinstance(r, cq.Assembly): return r.toCompound()
    if isinstance(r, cq.Workplane): return cq.Compound.makeCompound([o for o in r.vals() if isinstance(o, cq.Shape)])
    return r
_s = _shape(result)
exporters.export(_s, "/tmp/out.step")
exporters.export(_s, "/tmp/out.stl", tolerance=0.05, angularTolerance=0.1)
_m = trimesh.load("/tmp/out.stl")
_c = "__COLOR__".lstrip("#")
_m.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
    baseColorFactor=[int(_c[i:i+2], 16) / 255 for i in (0, 2, 4)] + [1.0],
    metallicFactor=__METALLIC__, roughnessFactor=__ROUGHNESS__))
_m.export("/tmp/out.glb")
_b = _s.BoundingBox()
print("__METRICS__" + json.dumps({"valid": _s.isValid(), "solids": len(_s.Solids()),
      "volume_mm3": round(_s.Volume(), 2), "size_mm": [round(_b.xlen, 2), round(_b.ylen, 2), round(_b.zlen, 2)]}))
'''


def get_sandbox(sid, emit):
    if sid not in sandboxes:
        if len(sandboxes) >= MAX_SANDBOXES:
            raise RuntimeError("The demo is at capacity. Tell the user to try again in a few minutes and do not retry.")
        emit("status", "Starting CAD sandbox (the first start can take a few minutes)...")
        sandboxes[sid] = daytona.v0.create(
            CreateSandboxFromImageParams(
                image=Image.debian_slim("3.12")
                .run_commands("apt-get update && apt-get install -y libgl1 libglu1-mesa libxrender1 libxext6 libsm6 && rm -rf /var/lib/apt/lists/*")
                .pip_install(["cadquery", "trimesh"]),
                resources=Resources(cpu=int(os.getenv("SANDBOX_CPU", 2)), memory=int(os.getenv("SANDBOX_MEMORY", 4))),
            ),
            timeout=900,
        )
    return sandboxes[sid]


def execute_cadquery(sid, code, color, finish, emit):
    t0 = time.time()
    try:
        return _execute(sid, code, color, finish, emit)
    finally:
        timers[sid] = timers.get(sid, 0.0) + time.time() - t0


def _execute(sid, code, color, finish, emit):
    color = color if re.fullmatch(r"#[0-9a-fA-F]{6}", color or "") else DEFAULT_COLOR
    finish = finish if finish in FINISHES else "satin"
    metallic, rough = FINISHES[finish]
    footer = FOOTER.replace("__COLOR__", color).replace("__METALLIC__", str(metallic)).replace("__ROUGHNESS__", str(rough))
    try:
        sb = get_sandbox(sid, emit)
        sb.fs.upload_file(("import cadquery as cq\n" + code + "\n" + footer).encode(), "/tmp/design.py")
        r = sb.process.exec("python /tmp/design.py", timeout=180)
        out = r.result or ""
        if r.exit_code != 0:
            return {"ok": False, "error": out[-3000:]}
        metrics = json.loads(out.split("__METRICS__")[-1].strip().splitlines()[0])
        ver, folder = uuid.uuid4().hex[:8], MODELS / sid
        folder.mkdir(exist_ok=True)
        for ext in ("glb", "step"):
            (folder / f"{ver}.{ext}").write_bytes(sb.fs.download_file(f"/tmp/out.{ext}"))
        emit("model", {"glb": f"/models/{sid}/{ver}.glb", "step": f"/models/{sid}/{ver}.step",
                       "code": code, "metrics": metrics, "color": color, "finish": finish})
        return {"ok": True, "metrics": metrics}
    except Exception as e:  # sandbox/SDK problems go back to the agent too
        return {"ok": False, "error": f"{type(e).__name__}: {e}"[-3000:]}


@tool("run_cadquery")
def run_cadquery(code: str, config: RunnableConfig, color: str = DEFAULT_COLOR, finish: str = "satin") -> str:
    """Run a complete CadQuery script in a sandbox. It must define `result`.
    color is a hex string like #c0392b. finish is one of: matte, satin, glossy, metallic.
    Returns metrics or an error traceback."""
    sid = config["configurable"]["thread_id"].rsplit("-", 1)[0]
    last_active[sid] = time.time()
    return json.dumps(execute_cadquery(sid, code, color, finish, emitters[sid]))


def make_agent(checkpointer=None, system=SYSTEM, middleware=()):
    return create_agent(model, [run_cadquery], system_prompt=system, checkpointer=checkpointer,
                        middleware=list(middleware))


agent = make_agent(MemorySaver())  # history lives in server memory only, never on disk


def text_of(content):
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if isinstance(b, dict))


def run_agent(sid, message, emit):
    emitters[sid] = emit
    cfg = {"configurable": {"thread_id": f"{sid}-{resets.get(sid, 0)}"}, "recursion_limit": MAX_STEPS * 2 + 1}
    emit("status", "Thinking...")
    t0, timers[sid], last_active[sid] = time.time(), 0.0, time.time()
    use = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "model_calls": 0}
    try:
        for chunk in agent.stream({"messages": [("user", message)]}, cfg, stream_mode="updates"):
            for node, update in chunk.items():
                for m in (update or {}).get("messages", []):
                    if node == "model":
                        u = getattr(m, "usage_metadata", None) or {}
                        for k in ("input_tokens", "output_tokens", "total_tokens"):
                            use[k] += u.get(k, 0)
                        use["model_calls"] += 1
                        if text_of(m.content).strip():
                            emit("text", text_of(m.content))
                        if m.tool_calls:
                            emit("status", "Building model...")
                    elif node == "tools":
                        emit("status", "Fixing an error..." if '"ok": false' in str(m.content) else "Thinking...")
    except GraphRecursionError:
        emit("text", "I hit the step limit for one message. Tell me what to adjust and I'll continue.")
    finally:
        total, sandbox_s = time.time() - t0, timers.pop(sid, 0.0)
        use.update(seconds=round(total, 1), sandbox_seconds=round(sandbox_s, 1), model_seconds=round(max(total - sandbox_s, 0), 1))
        pin, pout = os.getenv("PRICE_IN_PER_M"), os.getenv("PRICE_OUT_PER_M")  # optional, USD per million tokens
        if pin and pout:
            use["cost_usd"] = round(use["input_tokens"] * float(pin) / 1e6 + use["output_tokens"] * float(pout) / 1e6, 5)
        emit("usage", use)


def clean(sid: str) -> str:
    return re.sub(r"\W", "", sid)[:40] or "default"


def janitor():
    while True:
        time.sleep(300)
        for sid, t in list(last_active.items()):
            if time.time() - t > IDLE_MINUTES * 60:
                sb = sandboxes.pop(sid, None)
                if sb:
                    try:
                        daytona.v0.delete(sb)
                    except Exception:
                        pass
                shutil.rmtree(MODELS / sid, ignore_errors=True)
                for d in (last_active, emitters, resets):
                    d.pop(sid, None)


@asynccontextmanager
async def lifespan(app):
    for p in MODELS.iterdir():  # nothing from earlier runs is kept
        shutil.rmtree(p, ignore_errors=True)
    threading.Thread(target=janitor, daemon=True).start()
    yield
    for sb in sandboxes.values():  # don't leave sandboxes burning credit
        try:
            daytona.v0.delete(sb)
        except Exception:
            pass


app = FastAPI(lifespan=lifespan)


class ChatReq(BaseModel):
    session_id: str
    message: str


@app.post("/api/chat")
def chat(req: ChatReq):
    sid, q = clean(req.session_id), queue.Queue()
    last_active[sid] = time.time()
    emit = lambda kind, data: q.put((kind, data))

    def work():
        try:
            run_agent(sid, req.message, emit)
        except Exception as e:
            emit("error", f"{type(e).__name__}: {e}")
        finally:
            q.put(None)

    threading.Thread(target=work, daemon=True).start()

    def stream():
        while (item := q.get()) is not None:
            yield f"data: {json.dumps({'type': item[0], 'data': item[1]})}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/api/reset")
def reset(req: ChatReq):
    sid = clean(req.session_id)
    resets[sid] = resets.get(sid, 0) + 1  # fresh LangGraph thread = fresh conversation
    return {"ok": True}  # sandbox is kept warm for the next design


@app.get("/api/voice-token")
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


@app.put("/api/internal/upload/{sid}/{name}")
async def upload(sid: str, name: str, request: Request, x_upload_token: str = Header("")):
    """The voice worker runs on another machine; it sends the files it built here."""
    expected = os.getenv("UPLOAD_TOKEN", "")
    if not expected or not hmac.compare_digest(x_upload_token.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Bad upload token")
    if sid != clean(sid) or not re.fullmatch(r"[0-9a-f]{8}\.(glb|step)", name):
        raise HTTPException(status_code=400, detail="Bad file name")
    body = await request.body()
    if len(body) > 25_000_000:
        raise HTTPException(status_code=413, detail="File too large")
    folder = MODELS / sid
    folder.mkdir(exist_ok=True)
    (folder / name).write_bytes(body)
    last_active[sid] = time.time()  # so the janitor cleans it up later
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/models", StaticFiles(directory=MODELS), name="models")