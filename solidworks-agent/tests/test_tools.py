import json
import os


def test_run_python_records_feature_changes(design, monkeypatch):
    reports = iter([{"features": ["Origin", "Old"]},
                    {"features": ["Origin", "Boss"], "volume_mm3": 8.0}])
    monkeypatch.setattr(design, "inspect_model", lambda: next(reports))
    monkeypatch.setattr(design, "run_agent_code",
                        lambda code: {"ok": True, "stdout": "done", "error": ""})

    result = json.loads(design.run_python("print('done')"))

    assert result["run_id"] == 1
    assert result["features_added"] == ["Boss"]
    assert result["features_removed"] == ["Old"]
    assert result["model"] == {"volume_mm3": 8.0}  # long feature list is dropped
    assert design.load_runs()[0]["code"] == "print('done')"
    assert design.STATE["ran_code"] is True


def test_save_refused_unless_user_asked(design, monkeypatch):
    monkeypatch.setattr(design, "run_file", lambda *a, **k: (_ for _ in ()).throw(AssertionError()))
    assert design.save_design("part").startswith("Not allowed")


def test_save_rejects_unknown_format(design):
    design.STATE["save_ok"] = True
    assert "must be" in design.save_design("part", "exe")


def fake_saver(calls):
    def run_file(path, timeout, args=()):
        calls.append(args[0])
        return {"ok": True, "stdout": json.dumps({"ok": True, "path": args[0]}), "error": ""}
    return run_file


def test_save_cleans_filename_and_stays_in_save_dir(design, monkeypatch):
    calls = []
    monkeypatch.setattr(design, "run_file", fake_saver(calls))
    design.STATE["save_ok"] = True

    design.save_design("../../evil name!.exe", ".STEP")

    assert os.path.dirname(calls[0]) == design.SAVE_DIR
    assert os.path.basename(calls[0]) == "evil_name.step"


def test_save_never_overwrites(design, monkeypatch):
    calls = []
    monkeypatch.setattr(design, "run_file", fake_saver(calls))
    design.STATE["save_ok"] = True
    os.makedirs(design.SAVE_DIR)
    existing = os.path.join(design.SAVE_DIR, "part.stl")
    open(existing, "w").close()

    design.save_design("part", "stl")

    assert calls[0] != existing
    assert os.path.basename(calls[0]).startswith("part-")


def test_save_reports_unreadable_output(design, monkeypatch):
    monkeypatch.setattr(design, "run_file",
                        lambda *a, **k: {"ok": False, "stdout": "", "error": "boom"})
    design.STATE["save_ok"] = True
    assert design.save_design("part") == "Save failed: boom"


def test_build_history(design, add_run):
    add_run(1, added=["Boss"], model={"volume_mm3": 1})
    add_run(2, ok=False, error="Traceback\n  line\nValueError: bad\n", model={"volume_mm3": 2})

    history = json.loads(design.get_build_history())

    assert history["total_runs"] == 2
    assert history["runs"][0] == {"run_id": 1, "ok": True, "added": ["Boss"]}
    assert history["runs"][1]["error"] == "ValueError: bad"
    assert history["latest_model"] == {"volume_mm3": 2}


def test_get_run_code_selectors(design, add_run):
    add_run(1, code="first")
    add_run(2, code="second")
    add_run(3, ok=False, code="broken")

    assert "second" in design.get_run_code()
    assert "broken" in design.get_run_code("latest")
    assert "first" in design.get_run_code(" 1 ")
    everything = design.get_run_code("all_ok")
    assert everything.index("first") < everything.index("second")
    assert "broken" not in everything
    assert "No saved run" in design.get_run_code("99")


def test_empty_design(design):
    assert json.loads(design.get_build_history())["total_runs"] == 0
    assert "No saved run" in design.get_run_code("latest")
    assert design.get_user_requests() == "No requests saved yet."
    assert "not attached" in design.get_reference_images()


def test_look_at_model_returns_images(design, monkeypatch):
    monkeypatch.setattr(design, "capture", lambda names: ({"top": "abc"}, {}))
    blocks = design.look_at_model(["top"])
    assert blocks[-1] == {"type": "image", "base64": "abc", "mime_type": "image/jpeg"}


def test_look_at_model_reports_capture_failure(design, monkeypatch):
    monkeypatch.setattr(design, "capture", lambda names: ({}, {"all": "no document"}))
    assert "no document" in design.look_at_model()


def test_design_principles_are_found(design):
    assert "Failure protocol" in design.get_design_principles()
