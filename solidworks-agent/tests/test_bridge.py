import pytest
from fastapi import HTTPException

import bridge


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, "RUNS_DIR", str(tmp_path))
    monkeypatch.setattr(bridge, "SECRET", "token")


def test_wrong_token_is_rejected():
    bridge.check_token("token")
    with pytest.raises(HTTPException):
        bridge.check_token("wrong")


@pytest.mark.xfail(strict=True, reason="Security bug: with SECRET unset, no token is accepted")
def test_unset_secret_rejects_requests(monkeypatch):
    monkeypatch.setattr(bridge, "SECRET", None)
    with pytest.raises(HTTPException):
        bridge.check_token(None)


def test_design_id_cannot_escape_runs_folder(tmp_path):
    assert bridge.design_dir("../../etc") == str(tmp_path / "etc")
    assert bridge.design_dir("///") == str(tmp_path / "default")


def test_runs_are_numbered_and_listed():
    bridge.save_run("d", {"ok": True, "code": "a", "features_added": ["Boss"]})
    bridge.save_run("d", {"ok": False, "code": "b", "error": "x\nValueError: bad"})

    history = bridge.history(bridge.HistoryRequest(design_id="d"), x_token="token")
    assert history["total_runs"] == 2
    assert history["runs"][1]["error"] == "ValueError: bad"

    code = bridge.code(bridge.CodeRequest(design_id="d"), x_token="token")
    assert code["code"] == "a"


def test_views_ignore_unknown_names(monkeypatch):
    seen = []

    def run_file(path, timeout, args=()):
        seen.extend(args)
        return {"ok": True, "stdout": '{"files": {}, "errors": {}}', "error": ""}
    monkeypatch.setattr(bridge, "run_file", run_file)

    bridge.views(bridge.ViewsRequest(views=["TOP", "nonsense"]), x_token="token")
    assert seen == ["top"]
