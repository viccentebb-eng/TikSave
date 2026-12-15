"""Actualizador diario de yt-dlp: cuándo revisa, que respeta el ajuste y que el mensaje se entiende."""
import json
from datetime import date

from app import updater


def test_version_age_days():
    assert updater.version_age_days("2026.12.12", today=date(2026, 12, 15)) == 3
    assert updater.version_age_days("2026.12.12.234", today=date(2026, 12, 12)) == 0
    assert updater.version_age_days("no-es-fecha") is None
    assert updater.version_age_days(None) is None


def test_checks_at_most_once_a_day(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(updater, "update", lambda: calls.append(1) or
                        {"ok": True, "before": "2026.1.1", "after": "2026.2.1", "changed": True, "output": ""})
    assert updater.due(tmp_path)
    assert updater.maybe_update(tmp_path)["changed"] is True
    assert not updater.due(tmp_path)
    assert updater.maybe_update(tmp_path) is None  # ya se revisó hoy
    assert updater.maybe_update(tmp_path, force=True) is not None
    assert len(calls) == 2
    assert updater.due(tmp_path, now=json.loads((tmp_path / "ytdlp-update.json").read_text())["checked_at"]
                       + updater.CHECK_EVERY)


def test_respects_auto_update_setting(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "update", lambda: (_ for _ in ()).throw(AssertionError("no debía actualizar")))
    assert updater.auto_update_enabled(tmp_path) is True  # sin ajustes: activado
    (tmp_path / "settings.json").write_text(json.dumps({"auto_update_ytdlp": False}), encoding="utf-8")
    assert updater.auto_update_enabled(tmp_path) is False
    assert updater.maybe_update(tmp_path, enabled=False) is None


def test_summary_is_readable():
    assert "revisado hace poco" in updater.summary(None, "2026.12.12")
    assert updater.summary({"ok": True, "changed": True, "before": "2026.1.1", "after": "2026.12.12"}) \
        == "yt-dlp actualizado: 2026.1.1 -> 2026.12.12."
    assert "al día" in updater.summary({"ok": True, "changed": False, "after": "2026.12.12"})
    msg = updater.summary({"ok": False, "before": "2026.1.1", "output": "a\nERROR: sin red"})
    assert "No se pudo actualizar" in msg and "2026.1.1" in msg and "sin red" in msg
