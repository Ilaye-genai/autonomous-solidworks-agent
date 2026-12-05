"""The helper scripts, run against a fake SOLIDWORKS (works without Windows)."""
import json
import os
import runpy
import shutil
import sys
from types import ModuleType
from unittest.mock import MagicMock

import pytest
from PIL import Image

from conftest import SRC


@pytest.fixture
def solidworks(monkeypatch):
    sw = MagicMock()
    client = ModuleType("win32com.client")
    client.Dispatch = lambda name: sw
    client.VARIANT = MagicMock()
    win32com = ModuleType("win32com")
    win32com.client = client
    monkeypatch.setitem(sys.modules, "pythoncom", MagicMock())
    monkeypatch.setitem(sys.modules, "win32com", win32com)
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    return sw


@pytest.fixture
def script(tmp_path, monkeypatch, capsys):
    """Run a copy of a script, so it writes nothing into src/. Returns its JSON output."""
    def run(name, *args):
        copy = shutil.copy(os.path.join(SRC, name), tmp_path)
        monkeypatch.setattr(sys, "argv", [copy, *args])
        runpy.run_path(copy)
        return json.loads(capsys.readouterr().out)
    return run


def test_inspect_converts_metres_to_millimetres(solidworks, script):
    model = solidworks.ActiveDoc
    model.GetTitle.return_value = "Part1"
    model.FirstFeature.return_value = None
    model.GetBodies2.return_value = [object()]
    model.GetPartBox.return_value = [0, 0, 0, 0.1, 0.05, 0.01]
    model.Extension.CreateMassProperty.return_value.Volume = 5e-5

    report = script("inspect_model.py")

    assert report["bounding_box_size_mm"] == [100.0, 50.0, 10.0]
    assert report["volume_mm3"] == 50000.0
    assert report["solid_body_count"] == 1


def test_inspect_with_no_document(solidworks, script):
    solidworks.ActiveDoc = None
    assert script("inspect_model.py")["note"] == "No document is open."


def test_capture_writes_jpeg(solidworks, script):
    def save_bmp(path, width, height):
        Image.new("RGB", (4, 4)).save(path)
        return True
    solidworks.ActiveDoc.SaveBMP.side_effect = save_bmp

    report = script("capture_views.py", "top", "nonsense")

    assert list(report["files"]) == ["top"]
    assert report["files"]["top"].endswith("top.jpg")
    assert os.path.exists(report["files"]["top"])


def test_capture_reports_missing_image(solidworks, script):
    solidworks.ActiveDoc.SaveBMP.return_value = False
    report = script("capture_views.py", "front")
    assert report["files"] == {}
    assert "did not write" in report["errors"]["front"]


def test_save_checks_the_file_exists(solidworks, script, tmp_path):
    solidworks.ActiveDoc.SaveAs3.return_value = 1
    result = script("save_design.py", str(tmp_path / "out" / "a.step"))
    assert result["ok"] is False and "did not write" in result["error"]


def test_save_success(solidworks, script, tmp_path):
    def save_as(path, version, options):
        with open(path, "w") as f:
            f.write("data")
        return 0
    solidworks.ActiveDoc.SaveAs3.side_effect = save_as

    result = script("save_design.py", str(tmp_path / "out" / "a.step"))
    assert result["ok"] is True and result["size_bytes"] == 4
