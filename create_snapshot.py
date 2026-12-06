"""Run ONCE to make new sandboxes start in seconds instead of rebuilding CadQuery every time.

    python create_snapshot.py             build the snapshot named SNAPSHOT_NAME (default cad-agent-v1)
    python create_snapshot.py --replace   delete it first and build it again (after changing cad/sandbox.py's image)
"""
import sys

from cad.config import SNAPSHOT_NAME
from cad.sandbox import create_snapshot, snapshot_ready

if __name__ == "__main__":
    if snapshot_ready() and "--replace" not in sys.argv:
        print(f"Snapshot '{SNAPSHOT_NAME}' already exists and is active. Use --replace to rebuild it.")
    else:
        print(f"Building snapshot '{SNAPSHOT_NAME}'. This takes a few minutes, once.")
        create_snapshot(replace="--replace" in sys.argv)
        print("Done. New sandboxes will now start from the snapshot.")
