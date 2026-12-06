import io

from PIL import Image

from conftest import read_lines


def png(width, height):
    buffer = io.BytesIO()
    Image.new("RGBA", (width, height), "red").save(buffer, "PNG")
    return buffer.getvalue()


def test_read_json_falls_back_on_missing_or_broken_file(design, tmp_path):
    assert design.read_json(str(tmp_path / "none.json"), []) == []
    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert design.read_json(str(broken), {"a": 1}) == {"a": 1}


def test_requests_are_numbered_and_kept_word_for_word(design):
    design.save_request("a flange", 0)
    design.save_request("add holes", 2)
    assert design.requests_text() == "1. a flange\n2. add holes [with 2 reference image(s)]"


def test_images_are_resized_converted_and_limited_to_four(design):
    paths = design.save_images([png(3000, 1500)] + [png(10, 10)] * 5)
    assert len(paths) == 4
    with Image.open(paths[0]) as image:
        assert image.size == (1024, 512)
        assert image.format == "JPEG"


def test_bad_upload_is_skipped_and_reported(design, events):
    paths = design.save_images([b"not an image", png(10, 10)])
    assert len(paths) == 1
    assert "Could not read" in events("status")[0]["text"]


def test_events_are_indexed_and_traced_without_thumbnails(design):
    design.emit("user", text="hi", thumbs=["data"])
    design.emit("status", text="ok")

    assert [e["i"] for e in design.events_since(0)] == [0, 1]
    assert design.events_since(1)[0]["text"] == "ok"
    trace = read_lines(design.dpath("trace.jsonl"))
    assert "thumbs" not in trace[0]
