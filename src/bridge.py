import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

# Put the SAME secret here that is in your laptop's 
SECRET = os.getenv("SECRET")

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS_DIR = os.path.join(HERE, "runs")
LOCK = threading.Lock()  # one script at a time, so two requests never collide
app = FastAPI()

VALID_VIEWS = {"isometric", "front", "back", "left", "right", "top", "bottom"}


class RunRequest(BaseModel):
    code: str
    design_id: str = "default"


class ViewsRequest(BaseModel):
    views: list[str] = ["isometric", "top", "front", "right"]


class HistoryRequest(BaseModel):
    design_id: str = "default"
    limit: int = 60


class CodeRequest(BaseModel):
    design_id: str = "default"
    run_id: str = "latest_ok"


def check_token(x_token):
    if x_token != SECRET:
        raise HTTPException(status_code=401, detail="Wrong token")


# ---------------------------------------------------------------- running code

def run_file(path, timeout, args=()):
    """Run a Python file in a separate process and capture what it prints."""
    try:
        p = subprocess.run(
            [sys.executable, path, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=HERE,
        )
        return {
            "ok": p.returncode == 0,
            "stdout": p.stdout[-4000:],
            "error": p.stderr[-4000:],
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "stdout": "",
            "error": f"Timed out after {timeout}s. SOLIDWORKS may be showing a dialog box.",
        }


def run_agent_code(code, timeout=120):
    source = "from sw_prelude import *\n" + code
    with tempfile.NamedTemporaryFile(
        "w", suffix=".py", prefix="agent_", dir=HERE, delete=False, encoding="utf-8"
    ) as f:
        f.write(source)
        path = f.name
    try:
        return run_file(path, timeout)
    finally:
        os.remove(path)


def inspect_model():
    info = run_file(os.path.join(HERE, "inspect_model.py"), 60)
    try:
        return json.loads(info["stdout"])
    except ValueError:
        return {"inspect_error": info["error"] or info["stdout"] or "no output"}


# ------------------------------------------------------------ saved run history

def design_dir(design_id):
    safe = "".join(c for c in design_id if c.isalnum() or c in "-_")[:64] or "default"
    path = os.path.join(RUNS_DIR, safe)
    os.makedirs(path, exist_ok=True)
    return path


def load_runs(design_id):
    folder = design_dir(design_id)
    runs = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                runs.append(json.load(f))
        except (OSError, ValueError):
            continue
    return runs


def save_run(design_id, record):
    folder = design_dir(design_id)
    number = len([n for n in os.listdir(folder) if n.endswith(".json")]) + 1
    record["run_id"] = number
    with open(os.path.join(folder, f"{number:04d}.json"), "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2)
    return number


def short_report(report):
    """The model report without the long feature list (saves the agent tokens)."""
    return {k: v for k, v in report.items() if k != "features"}


def last_line(text, limit=200):
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[-1][:limit] if lines else ""


@app.post("/run")
def run(req: RunRequest, x_token: str = Header(None)):
    check_token(x_token)
    with LOCK:
        before = inspect_model()
        result = run_agent_code(req.code)
        after = inspect_model()
        old = before.get("features", [])
        new = after.get("features", [])
        added = [f for f in new if f not in old]
        removed = [f for f in old if f not in new]
        record = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "code": req.code,
            "ok": result["ok"],
            "stdout": result["stdout"][-1000:],
            "error": result["error"],
            "features_added": added,
            "features_removed": removed,
            "model": short_report(after),
        }
        run_id = save_run(req.design_id, record)
    return {
        "ok": result["ok"],
        "run_id": run_id,
        "stdout": result["stdout"],
        "error": result["error"],
        "features_added": added,
        "features_removed": removed,
        "model": short_report(after),
    }


@app.post("/history")
def history(req: HistoryRequest, x_token: str = Header(None)):
    check_token(x_token)
    runs = load_runs(req.design_id)
    rows = []
    for r in runs[-max(1, req.limit):]:
        row = {"run_id": r["run_id"], "ok": r["ok"]}
        if r["ok"]:
            # An empty "added" list means the script ran without error but made no new feature.
            row["added"] = r.get("features_added", [])
            if r.get("features_removed"):
                row["removed"] = r["features_removed"]
        else:
            row["error"] = last_line(r.get("error"))
        rows.append(row)
    return {
        "total_runs": len(runs),
        "showing": len(rows),
        "runs": rows,
        "latest_model": runs[-1].get("model") if runs else None,
    }


@app.post("/code")
def code(req: CodeRequest, x_token: str = Header(None)):
    check_token(x_token)
    runs = load_runs(req.design_id)
    if not runs:
        return {"found": False, "message": "No runs are saved for this design yet."}
    which = req.run_id.strip().lower()
    oks = [r for r in runs if r["ok"]]

    if which == "all_ok":
        if not oks:
            return {"found": False, "message": "No successful runs yet."}
        joined = "\n\n".join(f"# ---- run {r['run_id']} ----\n{r['code']}" for r in oks)
        ids = ", ".join(str(r["run_id"]) for r in oks)
        return {
            "found": True,
            "label": f"All successful runs in order ({ids})",
            "code": joined,
            "error": "",
            "features_added": [],
        }

    chosen = None
    if which == "latest":
        chosen = runs[-1]
    elif which == "latest_ok":
        chosen = oks[-1] if oks else None
    else:
        try:
            number = int(which)
        except ValueError:
            number = None
        for r in runs:
            if r["run_id"] == number:
                chosen = r
    if chosen is None:
        return {"found": False, "message": f"No run matches '{req.run_id}'."}
    return {
        "found": True,
        "label": f"Run {chosen['run_id']} (ok={chosen['ok']})",
        "code": chosen["code"],
        "error": chosen.get("error", ""),
        "features_added": chosen.get("features_added", []),
    }


# ------------------------------------------------------------------ screenshots

@app.post("/views")
def views(req: ViewsRequest, x_token: str = Header(None)):
    check_token(x_token)
    names = [v.lower() for v in req.views if v.lower() in VALID_VIEWS][:6]
    if not names:
        names = ["isometric"]
    with LOCK:
        info = run_file(os.path.join(HERE, "capture_views.py"), 90, args=names)
    try:
        report = json.loads(info["stdout"])
    except ValueError:
        return {
            "ok": False,
            "images": {},
            "errors": {"capture": info["error"] or info["stdout"] or "no output"},
        }
    images = {}
    errors = report.get("errors", {})
    for name, path in report.get("files", {}).items():
        try:
            with open(path, "rb") as f:
                images[name] = base64.b64encode(f.read()).decode("ascii")
        except OSError as e:
            errors[name] = str(e)
    return {"ok": bool(images), "images": images, "errors": errors}
