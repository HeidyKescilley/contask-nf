"""Content-Security-Policy das telas: só o próprio domínio e o script do tema pelo hash."""
import base64
import hashlib

from fastapi.testclient import TestClient

from app.core import csp


def test_hash_do_script_inline_e_politica():
    html = '<html><script>var a=1;</script><script type="module" src="/assets/x.js"></script></html>'
    esperado = base64.b64encode(hashlib.sha256(b"var a=1;").digest()).decode()
    pol = csp.montar(html)
    assert f"'sha256-{esperado}'" in pol and "script-src 'self' 'sha256-" in pol
    assert "unsafe-eval" not in pol and "object-src 'none'" in pol and "frame-ancestors 'self'" in pol
    assert pol.count("sha256-") == 1  # o script com src não entra


def test_tela_sai_com_csp_e_api_sem(app_teste, tmp_path, monkeypatch):
    with TestClient(app_teste, base_url="http://127.0.0.1:8765") as c:
        r = c.get("/")
        if r.headers.get("content-type", "").startswith("text/html"):
            assert "default-src 'self'" in r.headers["content-security-policy"]
        api = c.get("/api/ping")
        assert "content-security-policy" not in api.headers
