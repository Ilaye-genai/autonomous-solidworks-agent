"""Saves the active SOLIDWORKS document. Usage: python save_design.py <full path>
Run by the save_design tool in core.py. Prints a JSON result."""
import json
import os
import sys

import pythoncom
import win32com.client

pythoncom.CoInitialize()
path = sys.argv[1]
out = {"ok": False, "path": path}
try:
    sw = win32com.client.Dispatch("SldWorks.Application")
    m = sw.ActiveDoc
    if m is None:
        out["error"] = "No document is open."
    else:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        code = m.SaveAs3(path, 0, 1)  # the file type comes from the extension
        out["ok"] = os.path.exists(path)
        if out["ok"]:
            out["size_bytes"] = os.path.getsize(path)
        else:
            out["error"] = f"SOLIDWORKS did not write the file (SaveAs3 returned {code})."
except Exception as e:
    out["error"] = str(e)
print(json.dumps(out))