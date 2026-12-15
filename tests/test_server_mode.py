"""Edición VPS: todo exige contraseña, la sesión es una cookie firmada, hay token para la API y límite de intentos."""
import pytest
from fastapi.testclient import TestClient

from app import server_mode
from app.main import create_app

PASSWORD = "contraseña-muy-segura"
TOKEN = "t" * 32


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("TIKSAVE_DOWNLOAD_DIR", str(tmp_path / "dl"))
    monkeypatch.setenv("TIKSAVE_PASSWORD", PASSWORD)
    monkeypatch.setenv("TIKSAVE_TOKEN", TOKEN)
    monkeypatch.setenv("TIKSAVE_HOSTS", "tiksave.ejemplo.com")
    api = create_app(tmp_path / "home", server=True)
    return TestClient(api, base_url="https://tiksave.ejemplo.com"), tmp_path


def test_requires_password_to_start(tmp_path, monkeypatch):
    monkeypatch.delenv("TIKSAVE_PASSWORD", raising=False)
    with pytest.raises(RuntimeError):
        create_app(tmp_path / "home", server=True)
    monkeypatch.setenv("TIKSAVE_PASSWORD", "corta")
    with pytest.raises(RuntimeError):
        create_app(tmp_path / "home", server=True)


def test_everything_is_locked_without_login(srv):
    c, _ = srv
    assert c.get("/healthz").json() == {"ok": True}
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert c.get("/api/settings").status_code == 401
    assert c.get("/files/algo.mp4").status_code == 401
    assert c.get("/static/app.js", follow_redirects=False).status_code in (303, 401)
    assert c.post("/api/download", json={"url": "https://www.youtube.com/watch?v=1"}).status_code == 401
    assert "Contraseña" in c.get("/login").text


def test_login_sets_signed_cookie_and_unlocks(srv):
    c, _ = srv
    assert c.post("/api/login", json={"password": "mala"}).status_code == 401
    r = c.post("/api/login", json={"password": PASSWORD})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie
    h = c.get("/api/health").json()
    assert h["mode"] == "server"
    assert c.get("/", follow_redirects=False).status_code == 200
    s = c.get("/api/settings").json()
    assert s["cookies_browser"] == ""  # en el servidor no hay navegador
    assert c.post("/api/open-folder").status_code == 400
    c.cookies.clear()
    c.cookies.set(server_mode.COOKIE, "9999999999.abc.firmafalsa", domain="tiksave.ejemplo.com")
    assert c.get("/api/settings").status_code == 401
    c.post("/api/login", json={"password": PASSWORD})
    assert c.post("/api/logout").status_code == 200


def test_bearer_token_for_mcp_and_wrong_host(srv):
    c, _ = srv
    assert c.get("/api/jobs", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200
    assert c.get("/api/jobs", headers={"Authorization": "Bearer otro-token-cualquiera-xxxxxxxx"}).status_code == 401
    assert c.get("/api/jobs", headers={"Host": "evil.com", "Authorization": f"Bearer {TOKEN}"}).status_code == 403
    assert c.get("/login", headers={"Host": "evil.com"}).status_code == 403


def test_docker_healthcheck_works_with_domain_allowlist(srv):
    """El HEALTHCHECK del contenedor entra por 127.0.0.1:8173 aunque TIKSAVE_HOSTS tenga el dominio."""
    c, _ = srv
    r = c.get("/healthz", headers={"Host": "127.0.0.1:8173"})
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_cross_site_writes_are_rejected(srv):
    c, _ = srv
    c.post("/api/login", json={"password": PASSWORD})
    r = c.put("/api/settings", json={"notify_sound": False}, headers={"Origin": "https://evil.com"})
    assert r.status_code == 403
    r = c.put("/api/settings", json={"notify_sound": False}, headers={"Origin": "https://tiksave.ejemplo.com"})
    assert r.status_code == 200


def test_brute_force_is_throttled(srv):
    c, _ = srv
    for _ in range(server_mode.MAX_FAILS):
        assert c.post("/api/login", json={"password": "nope"}).status_code == 401
    assert c.post("/api/login", json={"password": PASSWORD}).status_code == 429


def test_files_can_be_downloaded_to_the_device(srv):
    c, tmp = srv
    (tmp / "dl").mkdir(exist_ok=True)
    (tmp / "dl" / "nota.txt").write_text("hola", encoding="utf-8")
    c.post("/api/login", json={"password": PASSWORD})
    r = c.get("/files/nota.txt?download=1")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]


def test_saved_html_cannot_run_scripts_in_tiksave(srv):
    """Una página HTML/SVG guardada o subida se abre aislada (CSP sandbox): sus scripts no pueden usar la sesión."""
    c, tmp = srv
    (tmp / "dl").mkdir(exist_ok=True)
    (tmp / "dl" / "pagina.html").write_text("<script>fetch('/api/settings')</script>", encoding="utf-8")
    (tmp / "dl" / "dibujo.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (tmp / "dl" / "foto.txt").write_text("x", encoding="utf-8")
    c.post("/api/login", json={"password": PASSWORD})
    for name in ("pagina.html", "dibujo.svg"):
        csp = c.get(f"/files/{name}").headers.get("content-security-policy", "")
        assert csp.startswith("sandbox") and "allow-scripts" not in csp and "allow-same-origin" not in csp
    assert "content-security-policy" not in c.get("/files/foto.txt").headers


def test_desktop_mode_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.setenv("TIKSAVE_DOWNLOAD_DIR", str(tmp_path / "dl"))
    c = TestClient(create_app(tmp_path / "home", server=False))
    assert c.get("/api/health").json()["mode"] == "desktop"
    assert c.get("/api/settings").status_code == 200
    assert c.post("/api/login", json={"password": "x"}).status_code in (404, 405)
