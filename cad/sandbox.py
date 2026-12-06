"""Daytona sandboxes: one per session, started from a ready-made snapshot when one exists."""
from daytona import Daytona
from daytona.v0 import (CreateSandboxFromImageParams, CreateSandboxFromSnapshotParams, CreateSnapshotParams,
                        Image, Resources)

from .config import AUTO_STOP_MINUTES, MAX_SANDBOXES, SANDBOX_CPU, SANDBOX_MEMORY, SNAPSHOT_NAME
from .state import sandboxes

daytona = Daytona()  # reads DAYTONA_API_KEY from the environment

APT = "apt-get update && apt-get install -y libgl1 libglu1-mesa libxrender1 libxext6 libsm6 && rm -rf /var/lib/apt/lists/*"


def cad_image() -> Image:
    return Image.debian_slim("3.12").run_commands(APT).pip_install(["cadquery", "trimesh", "matplotlib"])


def resources() -> Resources:
    return Resources(cpu=SANDBOX_CPU, memory=SANDBOX_MEMORY)


_ready = False


def snapshot_ready() -> bool:
    """True once the named snapshot exists and is active (only a positive answer is remembered)."""
    global _ready
    if not _ready:
        try:
            _ready = "active" in str(getattr(daytona.v0.snapshot.get(SNAPSHOT_NAME), "state", "")).lower()
        except Exception:
            _ready = False
    return _ready


def create_snapshot(replace: bool = False, on_logs=print):
    """Build the CAD image once and save it under SNAPSHOT_NAME. New sandboxes then start in seconds."""
    if replace:
        try:
            daytona.v0.snapshot.delete(daytona.v0.snapshot.get(SNAPSHOT_NAME))
        except Exception:
            pass
    return daytona.v0.snapshot.create(
        CreateSnapshotParams(name=SNAPSHOT_NAME, image=cad_image(), resources=resources()), on_logs=on_logs, timeout=0)


def get_sandbox(sid, emit):
    if sid in sandboxes:
        return sandboxes[sid]
    if len(sandboxes) >= MAX_SANDBOXES:
        raise RuntimeError("The demo is at capacity. Tell the user to try again in a few minutes and do not retry.")
    # Daytona also stops and deletes idle sandboxes by itself, so nothing keeps costing money if this server dies.
    keep = dict(auto_stop_interval=AUTO_STOP_MINUTES, auto_delete_interval=0)
    if snapshot_ready():
        emit("status", "Starting your CAD sandbox...")
        sandboxes[sid] = daytona.v0.create(CreateSandboxFromSnapshotParams(snapshot=SNAPSHOT_NAME, **keep), timeout=180)
    else:
        emit("status", "Building the CAD sandbox (first time only; run create_snapshot.py to skip this wait)...")
        sandboxes[sid] = daytona.v0.create(
            CreateSandboxFromImageParams(image=cad_image(), resources=resources(), **keep), timeout=900)
    return sandboxes[sid]


def delete_sandbox(sb) -> None:
    try:
        daytona.v0.delete(sb)
    except Exception:
        pass
