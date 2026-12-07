"""The tools the agent can call, and the function that rebuilds a part when the user moves a slider."""
import json
import math
import re
import time
import uuid

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from . import state
from .config import MODELS, ROOT
from .guard import check_code
from .prompts import FOOTER, PRELUDE
from .sandbox import get_sandbox

DEFAULT_COLOR = "#8fa1b3"
FINISHES = {"matte": (0.0, 0.9), "satin": (0.15, 0.5), "glossy": (0.0, 0.15), "metallic": (1.0, 0.3)}
HEX = re.compile(r"#[0-9a-fA-F]{6}")
PARAM_NAME = re.compile(r"[A-Za-z_]\w{0,39}")
MAX_PARAMS = 8


def clean_params(raw) -> dict:
    """Keep up to 8 finite numbers whose names are plain identifiers. Everything else is dropped."""
    out = {}
    if isinstance(raw, dict):
        for name, value in raw.items():
            ok = (isinstance(name, str) and PARAM_NAME.fullmatch(name) and isinstance(value, (int, float))
                  and not isinstance(value, bool) and math.isfinite(value) and abs(value) <= 100_000)
            if ok:
                out[name] = value
            if len(out) == MAX_PARAMS:
                break
    return out


def param_specs(params: dict) -> list:
    """What the page needs to draw one slider per positive parameter: current value and a sensible range."""
    specs = []
    for name, value in params.items():
        if value <= 0:
            continue
        if isinstance(value, int):
            low, high, step = max(1, value // 2), max(2, value * 2), 1
        else:
            low, high = round(value * 0.5, 3), round(value * 2, 3)
            step = 10 ** (math.floor(math.log10(high)) - 2)  # about 100 to 1000 steps along the slider
        specs.append({"key": name, "label": name.replace("_", " ").capitalize(), "value": value,
                      "min": low, "max": high, "step": step})
    return specs


def _sid(config) -> str:
    return state.clean(config["configurable"]["thread_id"].rsplit("-", 1)[0])


def _run(sid, code, color, finish, emit, params, rerun):
    reason = check_code(code)
    if reason:
        return {"ok": False, "error": f"Blocked by the safety check: {reason}. Use only CadQuery, math and numpy."}
    color = color if HEX.fullmatch(color or "") else DEFAULT_COLOR
    finish = finish if finish in FINISHES else "satin"
    metallic, rough = FINISHES[finish]
    footer = FOOTER.replace("__COLOR__", color).replace("__METALLIC__", str(metallic)).replace("__ROUGHNESS__", str(rough))
    prelude = PRELUDE.replace("__REPLAY__", str(not rerun))  # slider rebuilds skip the build stages, so they stay fast
    script = "import cadquery as cq\n" + prelude + "P = " + json.dumps(params) + "\n" + code + "\n" + footer  # P holds the parameters
    try:
        sb = get_sandbox(sid, emit)
        sb.fs.upload_file(script.encode(), "/tmp/design.py")
        r = sb.process.exec("python /tmp/design.py", timeout=180)
        out = r.result or ""
        if r.exit_code != 0:
            return {"ok": False, "error": out[-3000:]}
        metrics = json.loads(out.split("__METRICS__")[-1].strip().splitlines()[0])
        labels = metrics.pop("steps", []) if not rerun else []  # the labels of the build stages, in order
        metrics.pop("steps", None)
        state.ran_code[sid], state.last_run[sid] = True, {"metrics": metrics, "code": code, "params": params}
        ver, folder = uuid.uuid4().hex[:8], MODELS / sid
        folder.mkdir(exist_ok=True)
        for ext in ("glb", "step"):
            (folder / f"{ver}.{ext}").write_bytes(sb.fs.download_file(f"/tmp/out.{ext}"))
        stages = []
        for i, label in enumerate(labels):
            try:
                name = f"{ver}_s{len(stages)}.glb"
                (folder / name).write_bytes(sb.fs.download_file(f"/tmp/step_{i}.glb"))
                stages.append({"i": len(stages), "label": label, "glb": f"/models/{sid}/{name}"})
            except Exception:  # a missing stage only makes the replay shorter
                pass
        for stage in stages:  # the page plays these in order, then shows the finished model
            emit("build_step", {**stage, "n": len(stages)})
        emit("model", {"glb": f"/models/{sid}/{ver}.glb", "step": f"/models/{sid}/{ver}.step",
                       "code": code, "metrics": metrics, "color": color, "finish": finish,
                       "params": param_specs(params), "replace": rerun})
        return {"ok": True, "metrics": metrics}
    except Exception as e:  # sandbox or SDK problems go back to the agent too
        return {"ok": False, "error": f"{type(e).__name__}: {e}"[-3000:]}


def execute_cadquery(sid, code, color, finish, emit, params=None, rerun=False):
    """Build the part. rerun=True is a slider move: the new model replaces the one on screen, with no step line."""
    t0 = time.time()
    result = _run(sid, code, color, finish, emit, params or {}, rerun)
    if rerun:
        if not result["ok"]:
            last = (result["error"].strip().splitlines() or ["error"])[-1][:200]
            emit("error", f"Could not rebuild with those values: {last}")
        return result
    seconds = time.time() - t0
    state.timers[sid] = state.timers.get(sid, 0.0) + seconds
    state.run_counts[sid] = n = state.run_counts.get(sid, 0) + 1
    note = (" × ".join(str(x) for x in result["metrics"]["size_mm"]) + " mm") if result["ok"] else \
        (result["error"].strip().splitlines() or ["error"])[-1][:140]
    emit("step", {"n": n, "ok": result["ok"], "seconds": round(seconds, 1), "note": note})
    return result


@tool("run_cadquery")
def run_cadquery(code: str, config: RunnableConfig, color: str = DEFAULT_COLOR, finish: str = "satin",
                 params: str = "") -> str:
    """Run a complete CadQuery script in a sandbox. It must define `result`.
    color is a hex string like #c0392b. finish is one of: matte, satin, glossy, metallic.
    params is a JSON object of the part's main dimensions in mm, for example {"width": 100, "hole_diameter": 6}.
    The script reads them as P["width"]. The user gets a slider for each one and can rebuild the part by dragging it.
    Returns metrics or an error traceback."""
    sid = _sid(config)
    state.last_active[sid] = time.time()
    emit = state.emitters.get(sid) or (lambda *a, **k: None)  # LangGraph Studio has no browser to stream to
    try:
        parsed = json.loads(params) if params.strip() else {}
    except ValueError:
        return json.dumps({"ok": False, "error": 'params must be a JSON object such as {"width": 100}'})
    return json.dumps(execute_cadquery(sid, code, color, finish, emit, clean_params(parsed)))


@tool("show_choices")
def show_choices(question: str, options: list[str], config: RunnableConfig) -> str:
    """Ask the user to pick one option by showing buttons on screen, instead of writing the options as text.
    Give 2 to 6 short options. To show a colour dot on an option, write it as "Red|#c0392b".
    The user's click comes back as their next message."""
    sid = _sid(config)
    items = []
    for option in options[:6]:
        label, _, color = str(option).partition("|")
        label, color = label.strip()[:60], color.strip()
        if label:
            items.append({"label": label, "color": color if HEX.fullmatch(color) else ""})
    if len(items) < 2:
        return "Give at least two options."
    emit = state.emitters.get(sid) or (lambda *a, **k: None)
    emit("ui", {"kind": "choices", "question": str(question).strip()[:200], "options": items})
    state.ui_shown.add(sid)
    return "The buttons are on screen. Say one short sentence inviting the user to pick, then stop and wait."


@tool("get_design_principles")
def get_design_principles() -> str:
    """Read the CAD design principles and the failure protocol. Call before a complex design and after two failed runs."""
    try:
        return (ROOT / "skills.md").read_text(encoding="utf-8")
    except OSError:
        return "skills.md was not found."
