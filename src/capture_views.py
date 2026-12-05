"""Renders standard views of the active SOLIDWORKS model to JPEG files.

Usage (the bridge runs this for you):
    python capture_views.py isometric top front right
Prints a JSON report: {"files": {view: path}, "errors": {view: message}}.
Needs Pillow on the VM:  pip install pillow
"""
import json
import os
import sys

import pythoncom
import win32com.client
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "captures")
os.makedirs(OUT, exist_ok=True)

# name -> (SOLIDWORKS named view, view id)
VIEWS = {
    "front": ("*Front", 1),
    "back": ("*Back", 2),
    "left": ("*Left", 3),
    "right": ("*Right", 4),
    "top": ("*Top", 5),
    "bottom": ("*Bottom", 6),
    "isometric": ("*Isometric", 7),
}
WIDTH, HEIGHT = 900, 675
JPEG_QUALITY = 80

pythoncom.CoInitialize()
result = {"files": {}, "errors": {}}
names = [n for n in sys.argv[1:] if n in VIEWS] or ["isometric"]

m = None
try:
    sw = win32com.client.Dispatch("SldWorks.Application")
    m = sw.ActiveDoc
except Exception as e:
    result["errors"]["all"] = f"Could not connect to SOLIDWORKS: {e}"

if m is None:
    result["errors"].setdefault("all", "No document is open.")
else:
    for name in names:
        view_name, view_id = VIEWS[name]
        bmp = os.path.join(OUT, name + ".bmp")
        jpg = os.path.join(OUT, name + ".jpg")
        try:
            # Delete old files first so a failed capture can never return a stale image.
            for p in (bmp, jpg):
                if os.path.exists(p):
                    os.remove(p)
            m.ShowNamedView2(view_name, view_id)
            m.ViewZoomtofit2()
            ok = m.SaveBMP(bmp, WIDTH, HEIGHT)
            if not os.path.exists(bmp):
                raise RuntimeError(f"SOLIDWORKS did not write the image (SaveBMP returned {ok})")
            with Image.open(bmp) as im:
                im.convert("RGB").save(jpg, "JPEG", quality=JPEG_QUALITY)
            os.remove(bmp)
            result["files"][name] = jpg
        except Exception as e:
            result["errors"][name] = str(e)

    # Leave the screen on an isometric view so it looks normal when you watch.
    try:
        m.ShowNamedView2("*Isometric", 7)
        m.ViewZoomtofit2()
    except Exception:
        pass

print(json.dumps(result))