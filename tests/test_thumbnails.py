"""Custom thumbnails: parked after upload, set once YouTube has processed the video, 403 handled."""
import json
import os

from wcs import daily, youtube


def _req_factory(statuses, thumb_status=200, calls=None):
    calls = [] if calls is None else calls

    def _req(method, url, headers=None, data=None, timeout=120):
        calls.append((method, url))
        if "part=processingDetails" in url:
            ids = url.split("id=")[1].split(",")
            items = [{"id": i, "processingDetails": {"processingStatus": statuses[i]}} for i in ids if i in statuses]
            return 200, {}, json.dumps({"items": items}).encode()
        if "thumbnails/set" in url:
            body = {} if thumb_status == 200 else {"error": {"message": "verify your account"}}
            return thumb_status, {}, json.dumps(body).encode()
        raise AssertionError(url)
    return _req, calls


def _park(tmp_path, *ids):
    folder = tmp_path / "thumbs"
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    (out / "thumb.jpg").write_bytes(b"\xff\xd8jpeg")
    for v in ids:
        assert daily.keep_thumbnail(str(out), v, str(folder))
    return folder


def test_keep_thumbnail_needs_file_and_id(tmp_path):
    assert daily.keep_thumbnail(str(tmp_path), "abc", str(tmp_path / "t")) is None
    (tmp_path / "thumb.jpg").write_bytes(b"x")
    assert daily.keep_thumbnail(str(tmp_path), None, str(tmp_path / "t")) is None
    assert os.path.exists(daily.keep_thumbnail(str(tmp_path), "abc", str(tmp_path / "t")))


def test_sets_processed_keeps_processing_drops_gone(tmp_path):
    folder = _park(tmp_path, "done1", "busy1", "gone1")
    _req, calls = _req_factory({"done1": "succeeded", "busy1": "processing"})
    n = daily.apply_thumbnails("tok", _req, log=lambda m: None, folder=str(folder), wait=0)
    assert n == 1
    assert sorted(os.listdir(folder)) == ["busy1.jpg"]
    assert any("thumbnails/set?videoId=done1" in u for _, u in calls)


def test_waits_for_processing(tmp_path):
    folder = _park(tmp_path, "v1")
    state = {"v1": "processing"}
    _req, _ = _req_factory(state)
    naps = []

    def sleep(s):
        naps.append(s)
        state["v1"] = "succeeded"
    assert daily.apply_thumbnails("tok", _req, log=lambda m: None, folder=str(folder), wait=60, sleep=sleep) == 1
    assert naps == [30] and os.listdir(folder) == []


def test_unverified_channel_403_is_not_fatal_and_prunes(tmp_path):
    folder = _park(tmp_path, *[f"v{i}" for i in range(12)])
    _req, _ = _req_factory({f"v{i}": "succeeded" for i in range(12)}, thumb_status=403)
    logs = []
    assert daily.apply_thumbnails("tok", _req, log=logs.append, folder=str(folder), keep=8) == 0
    assert len(os.listdir(folder)) == 8
    assert any("youtube.com/verify" in m for m in logs)


def test_no_folder_is_a_no_op(tmp_path):
    def _req(*a, **k):
        raise AssertionError("no calls expected")
    assert daily.apply_thumbnails("tok", _req, folder=str(tmp_path / "nope")) == 0


def test_set_thumbnail_403_raises_forbidden(tmp_path):
    p = tmp_path / "t.jpg"
    p.write_bytes(b"x")
    _req, _ = _req_factory({}, thumb_status=403)
    try:
        youtube.set_thumbnail("tok", "v", str(p), _req)
    except youtube.ThumbnailForbidden:
        pass
    else:
        raise AssertionError("expected ThumbnailForbidden")


def test_hook_number_and_cover_render(tmp_path):
    from PIL import Image

    from wcs import spec as specmod, timing
    from wcs.render import Composer
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sp = specmod.load(os.path.join(root, "specs", "tests", "test_bracket_fast_loop.json"))
    comp = Composer(sp, timing.estimate(sp))
    p = comp.ctxs[0].p
    assert p["from"] >= 0.7 * p["value"] and p["count_at"] == 0.0  # first frame never shows "+$0"
    out = comp.thumbnail(str(tmp_path / "thumb.jpg"))
    im = Image.open(out)
    assert im.size == (1080, 1920) and im.format == "JPEG"
    assert os.path.getsize(out) < 2_000_000  # YouTube's thumbnail limit
