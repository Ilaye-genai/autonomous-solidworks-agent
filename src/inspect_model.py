"""Prints a JSON report about the active SOLIDWORKS document.

The bridge runs this after every agent script. You can also run it by hand
(`python inspect_model.py`) with a part open, to test it.
All sizes in this report are in millimetres.
"""
import json

import pythoncom
import win32com.client

pythoncom.CoInitialize()
out = {"doc": None}
warnings = []

m = None
try:
    sw = win32com.client.Dispatch("SldWorks.Application")
    m = sw.ActiveDoc
except Exception as e:
    out["inspect_error"] = f"Could not connect to SOLIDWORKS: {e}"

if m is None:
    out.setdefault("note", "No document is open.")
else:
    try:
        out["doc"] = m.GetTitle()
    except Exception as e:
        warnings.append(f"title: {e}")

    # Feature tree, with a check for features that report errors or warnings.
    try:
        feats, problems = [], []
        error_check = "ok"
        f = m.FirstFeature()
        while f:
            name = f.Name
            kind = f.GetTypeName2()
            feats.append(f"{name} ({kind})")
            try:
                warn = win32com.client.VARIANT(
                    pythoncom.VT_BYREF | pythoncom.VT_BOOL, False
                )
                code = f.GetErrorCode2(warn)
                if code:
                    label = "warning" if warn.value else "error"
                    problems.append(f"{name}: {label} code {code}")
            except Exception:
                error_check = "unavailable"
            f = f.GetNextFeature()
        out["feature_count"] = len(feats)
        out["features"] = feats[:300]
        out["features_with_problems"] = problems
        out["feature_error_check"] = error_check
    except Exception as e:
        warnings.append(f"features: {e}")

    # Number of solid bodies (0 = solid bodies).
    try:
        bodies = m.GetBodies2(0, False)
        out["solid_body_count"] = len(bodies) if bodies else 0
    except Exception as e:
        warnings.append(f"bodies: {e}")

    # Bounding box of visible geometry, converted from metres to millimetres.
    try:
        box = m.GetPartBox(True)
        if box:
            out["bounding_box_min_mm"] = [round(v * 1000, 3) for v in box[:3]]
            out["bounding_box_max_mm"] = [round(v * 1000, 3) for v in box[3:6]]
            out["bounding_box_size_mm"] = [
                round((box[i + 3] - box[i]) * 1000, 3) for i in range(3)
            ]
    except Exception as e:
        warnings.append(f"bounding box: {e}")

    # Volume, converted from cubic metres to cubic millimetres.
    try:
        mp = m.Extension.CreateMassProperty()
        if mp:
            out["volume_mm3"] = round(mp.Volume * 1e9, 3)
    except Exception as e:
        warnings.append(f"volume: {e}")

if warnings:
    out["inspect_warnings"] = warnings

print(json.dumps(out))