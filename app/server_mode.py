"""Edición VPS: TikSave como servicio web privado (con contraseña) en tu propio servidor.

Se activa con TIKSAVE_MODE=server. Variables:
  TIKSAVE_PASSWORD   contraseña para entrar (obligatoria, mínimo 10 caracteres)
  TIKSAVE_TOKEN      opcional: token para la API (Authorization: Bearer ...), p. ej. para el servidor MCP
  TIKSAVE_HOSTS      opcional: dominios permitidos en la cabecera Host, separados por coma (ej. tiksave.midominio.com)
  TIKSAVE_HOST       interfaz donde escuchar (por defecto 0.0.0.0 dentro de Docker)

La sesión del navegador es una cookie HttpOnly + SameSite=Strict firmada con HMAC; cambiar la contraseña invalida
todas las sesiones. Tras 5 intentos fallidos desde la misma IP se bloquea el acceso 10 minutos.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
import time
from pathlib import Path

COOKIE = "tiksave_session"
SESSION_DAYS = 30
MAX_FAILS, LOCK_SECONDS = 5, 600
PUBLIC_PATHS = {"/login", "/api/login", "/healthz", "/favicon.ico"}


def enabled() -> bool:
    return os.getenv("TIKSAVE_MODE", "").strip().lower() == "server"


class ServerAuth:
    def __init__(self, home: Path, password: str | None = None, token: str | None = None) -> None:
        self.password = password if password is not None else os.getenv("TIKSAVE_PASSWORD", "")
        if len(self.password) < 10:
            raise RuntimeError("Modo servidor: define TIKSAVE_PASSWORD con al menos 10 caracteres.")
        self.token = token if token is not None else os.getenv("TIKSAVE_TOKEN", "")
        if self.token and len(self.token) < 24:
            raise RuntimeError("TIKSAVE_TOKEN debe tener al menos 24 caracteres (o déjalo vacío).")
        self.hosts = {h.strip().lower() for h in os.getenv("TIKSAVE_HOSTS", "").split(",") if h.strip()}
        self._key = self._load_key(home) + hashlib.sha256(self.password.encode()).digest()
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _load_key(home: Path) -> bytes:
        path = home / "server.key"
        try:
            return bytes.fromhex(path.read_text().strip())
        except (OSError, ValueError):
            key = secrets.token_bytes(32)
            home.mkdir(parents=True, exist_ok=True)
            path.write_text(key.hex())
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            return key

    # ------------------------------------------------------------ sesiones
    def _sign(self, payload: str) -> str:
        return hmac.new(self._key, payload.encode(), hashlib.sha256).hexdigest()

    def new_session(self) -> str:
        payload = f"{int(time.time()) + SESSION_DAYS * 86400}.{secrets.token_hex(8)}"
        return f"{payload}.{self._sign(payload)}"

    def valid_session(self, value: str | None) -> bool:
        try:
            expires, nonce, sig = (value or "").split(".")
            payload = f"{expires}.{nonce}"
            return hmac.compare_digest(sig, self._sign(payload)) and int(expires) > time.time()
        except ValueError:
            return False

    def valid_bearer(self, header: str | None) -> bool:
        if not self.token or not header or not header.lower().startswith("bearer "):
            return False
        return hmac.compare_digest(header[7:].strip().encode(), self.token.encode())

    def host_allowed(self, host: str) -> bool:
        if not self.hosts:
            return True
        return host.lower() in self.hosts or host.lower().split(":")[0] in self.hosts

    # -------------------------------------------------------------- login
    def locked(self, ip: str) -> bool:
        now = time.time()
        with self._lock:
            recent = [t for t in self._fails.get(ip, []) if now - t < LOCK_SECONDS]
            self._fails[ip] = recent
            return len(recent) >= MAX_FAILS

    def check_password(self, ip: str, password: str) -> bool:
        ok = hmac.compare_digest(hashlib.sha256((password or "").encode()).digest(),
                                 hashlib.sha256(self.password.encode()).digest())
        with self._lock:
            if ok:
                self._fails.pop(ip, None)
            else:
                self._fails.setdefault(ip, []).append(time.time())
                if len(self._fails) > 5000:  # no crecer sin límite con IPs aleatorias
                    self._fails.pop(next(iter(self._fails)))
        return ok


LOGIN_HTML = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="dark light">
<title>Entrar · TikSave</title><style>
:root{--bg:#0c0d10;--card:#171a21;--line:#2a2f3a;--text:#f2f4f8;--muted:#98a1b3;--accent:#fe2c55;--bad:#ff6b7d}
@media (prefers-color-scheme: light){:root{--bg:#f4f5f8;--card:#fff;--line:#dfe3ea;--text:#14161b;--muted:#5d6676;--accent:#e5173f;--bad:#c62840}}
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--text);
font:15px Inter,system-ui,"Segoe UI",sans-serif;padding:16px}
form{width:min(380px,100%);background:var(--card);border:1px solid var(--line);border-radius:16px;padding:28px;display:grid;gap:14px}
.logo{width:44px;height:44px;border-radius:12px;background:linear-gradient(135deg,var(--accent),#ff6a3d)}
h1{margin:0;font-size:22px}p{margin:0;color:var(--muted)}
input{width:100%;padding:12px 14px;border-radius:12px;border:1px solid var(--line);background:transparent;color:inherit;font:inherit}
button{padding:12px;border:0;border-radius:11px;background:var(--accent);color:#fff;font:inherit;font-weight:700;cursor:pointer}
#err{color:var(--bad);min-height:20px;font-size:14px}</style></head><body>
<form id="f"><div class="logo"></div><h1>TikSave</h1><p>Tu servidor privado de descargas.</p>
<label for="pw">Contraseña</label><input id="pw" type="password" autocomplete="current-password" required autofocus>
<button>Entrar</button><div id="err" role="alert"></div></form>
<script>
document.getElementById("f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await fetch("/api/login", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({password: document.getElementById("pw").value})});
  if (r.ok) { location.href = "/"; return; }
  const d = await r.json().catch(() => ({}));
  document.getElementById("err").textContent = d.detail || "No se pudo entrar.";
});
</script></body></html>"""
