"""Opciones de descarga: calidad, bitrate, SponsorBlock, turnos y reintento automatico en modo compatible."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app import downloader as dl_mod
from app.main import create_app


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("TIKSAVE_DOWNLOAD_DIR", str(tmp_path / "dl"))
    api = create_app(tmp_path / "home")
    return TestClient(api), api


def test_new_settings_validate_and_persist(env):
    c, _ = env
    s = c.get("/api/settings").json()
    assert s["video_quality"] == "best" and s["audio_bitrate"] == 192 and s["max_concurrent"] == 3
    assert s["auto_update_ytdlp"] is True and s["notify_sound"] is True and s["sponsorblock"] is False
    s = c.put("/api/settings", json={"video_quality": "720p", "audio_bitrate": 320, "max_concurrent": 2,
                                     "rate_limit_kb": 2048, "filename_template": "fecha_titulo",
                                     "sponsorblock": True}).json()
    assert s["video_quality"] == "720" and s["audio_bitrate"] == 320 and s["max_concurrent"] == 2
    assert s["rate_limit_kb"] == 2048 and s["filename_template"] == "fecha_titulo" and s["sponsorblock"] is True
    for bad in ({"video_quality": "999"}, {"audio_bitrate": 100}, {"max_concurrent": 9}, {"filename_template": "x"}):
        assert c.put("/api/settings", json=bad).status_code in (400, 422), bad


def test_job_keeps_quality_bitrate_and_sponsorblock(env, monkeypatch):
    c, api = env
    monkeypatch.setattr(api.state.downloader.dl_pool, "submit", lambda *a, **k: None)
    job = c.post("/api/download", json={"url": "https://www.youtube.com/watch?v=abc", "mode": "mp3",
                                        "quality": "480", "audio_bitrate": 128, "sponsorblock": True}).json()
    assert job["options"]["quality"] == "480" and job["options"]["audio_bitrate"] == 128
    assert job["options"]["sponsorblock"] is True
    assert c.post("/api/download", json={"url": "https://www.youtube.com/watch?v=xyz", "quality": "123"}).status_code == 400
    default = c.post("/api/download", json={"url": "https://www.youtube.com/watch?v=def"}).json()
    assert default["options"]["quality"] == "best" and default["options"]["audio_bitrate"] == 192


def test_format_options_follow_quality_and_bitrate(env):
    _, api = env
    d = api.state.downloader
    assert d._format_options("video", True, "720")["format_sort"] == ["res:720"]
    assert "format_sort" not in d._format_options("video", True, "best")
    assert "height<=480" in d._format_options("video", False, "480")["format"]
    mp3 = d._format_options("mp3", True, "best", 320)["postprocessors"][0]
    assert mp3["preferredquality"] == "320"
    keys = [pp["key"] for pp in d._sponsorblock_pps()]
    assert keys == ["SponsorBlock", "ModifyChapters"]


def test_concurrency_limit_queues_extra_downloads(env):
    c, api = env
    c.put("/api/settings", json={"max_concurrent": 1})
    d = api.state.downloader
    a = d.jobs.create("download", "https://a", "video", {})
    b = d.jobs.create("download", "https://b", "video", {})
    d._acquire(a.id)
    done = threading.Event()
    threading.Thread(target=lambda: (d._acquire(b.id), done.set()), daemon=True).start()
    time.sleep(0.3)
    assert not done.is_set() and d.jobs.get(b.id)["stage"] == "En espera de turno"
    d._release()
    assert done.wait(2)
    d._release()


def test_failed_first_attempt_is_retried_in_compatible_mode(env, monkeypatch, tmp_path):
    c, api = env
    d = api.state.downloader
    calls = []
    out = tmp_path / "dl" / "video.mp4"

    def fake_probe(self, url, download=False, **kw):
        return {"title": "Prueba", "id": "1"}

    def fake_fetch(opts, mode, url):
        calls.append(opts)
        if len(calls) == 1:
            raise RuntimeError("ERROR: Requested format is not available")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"x")
        return {"title": "Prueba"}, out, out.with_suffix("")

    monkeypatch.setattr(dl_mod.yt_dlp.YoutubeDL, "extract_info", fake_probe)
    monkeypatch.setattr(d, "_fetch", fake_fetch)
    c.put("/api/settings", json={"video_quality": "720"})
    job = c.post("/api/download", json={"url": "https://www.youtube.com/watch?v=abc"}).json()
    for _ in range(50):
        st = c.get(f"/api/jobs/{job['id']}").json()
        if st["status"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert st["status"] == "done", st
    assert len(calls) == 2 and "format_sort" in calls[0] and "format_sort" not in calls[1]
    assert any("modo compatible" in w for w in st["warnings"])


def test_errors_that_cannot_be_fixed_are_not_retried():
    assert not dl_mod.should_retry("ERROR: Unsupported URL: https://x")
    assert not dl_mod.should_retry("HTTP Error 429: Too Many Requests")
    assert dl_mod.should_retry("ERROR: Requested format is not available")
