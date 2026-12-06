"""Start-up and clean-up: wipe leftovers, remove idle sessions, delete sandboxes on shutdown."""
import shutil
import threading
import time

from .config import IDLE_MINUTES, MODELS
from .sandbox import delete_sandbox
from .state import busy, emitters, last_active, param_notes, resets, run_counts, sandboxes


def _janitor():
    while True:
        time.sleep(300)
        for sid, t in list(last_active.items()):
            if time.time() - t > IDLE_MINUTES * 60:
                sb = sandboxes.pop(sid, None)
                if sb:
                    delete_sandbox(sb)
                shutil.rmtree(MODELS / sid, ignore_errors=True)
                for d in (last_active, emitters, resets, run_counts, param_notes):
                    d.pop(sid, None)
                busy.discard(sid)


def start():
    for p in MODELS.iterdir():  # nothing from earlier runs is kept
        shutil.rmtree(p, ignore_errors=True)
    threading.Thread(target=_janitor, daemon=True).start()


def stop():
    for sb in list(sandboxes.values()):  # don't leave sandboxes burning credit
        delete_sandbox(sb)
