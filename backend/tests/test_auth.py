import base64
import json
import os
import time
from types import SimpleNamespace

os.environ.setdefault("SUPABASE_URL", "https://abc.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "eyJhbGciOiJIUzI1NiJ9.eyJhIjoxfQ.c2ln")

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402

USER_ID = "11111111-1111-1111-1111-111111111111"
ISSUER = "https://abc.supabase.co/auth/v1"
client = TestClient(main.app)


def b64(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def make_token(header=None, **overrides) -> str:
    claims = {
        "sub": USER_ID,
        "aud": "authenticated",
        "role": "authenticated",
        "iss": ISSUER,
        "exp": int(time.time()) + 3600,
        "session_id": "sess-1",
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return f"{b64(header or {'alg': 'HS256', 'typ': 'JWT'})}.{b64(claims)}.sig"


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


class FakeAuth:
    def __init__(self, user=None, error=None):
        self.user, self.error = user, error

    def get_user(self, token):
        if self.error:
            raise self.error
        return SimpleNamespace(user=self.user)


def use_supabase(monkeypatch, user=None, error=None):
    fake = SimpleNamespace(auth=FakeAuth(user, error), postgrest=SimpleNamespace(auth=lambda t: None))
    monkeypatch.setattr(main, "new_client", lambda: fake)


GOOD_USER = SimpleNamespace(id=USER_ID, email="a@b.com")


@pytest.fixture(autouse=True)
def reset_limiter():
    main.auth_limiter._hits.clear()


def test_tanpa_token():
    assert client.get("/auth/me").status_code == 401


@pytest.mark.parametrize("header", ["Token abc", "Bearer", "Bearer a.b", "Bearer !!!.@@@.###"])
def test_format_salah(header):
    r = client.get("/auth/me", headers={"Authorization": header})
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "overrides, pesan",
    [
        ({"exp": int(time.time()) - 10}, "kedaluwarsa"),
        ({"exp": None}, "masa berlaku"),
        ({"aud": "anon"}, "pengguna"),
        ({"role": "anon"}, "pengguna"),
        ({"iss": "https://evil.example/auth/v1"}, "Penerbit"),
        ({"sub": None}, "identitas"),
    ],
)
def test_klaim_ditolak(monkeypatch, overrides, pesan):
    use_supabase(monkeypatch, user=GOOD_USER)
    r = client.get("/auth/me", headers=bearer(make_token(**overrides)))
    assert r.status_code == 401
    assert pesan in r.json()["detail"]


def test_alg_none_ditolak(monkeypatch):
    use_supabase(monkeypatch, user=GOOD_USER)
    r = client.get("/auth/me", headers=bearer(make_token(header={"alg": "none"})))
    assert r.status_code == 401


def test_sesi_dicabut_ditolak(monkeypatch):
    use_supabase(monkeypatch, user=None)  # Supabase: sesi tidak ada lagi
    r = client.get("/auth/me", headers=bearer(make_token()))
    assert r.status_code == 401
    assert "dicabut" in r.json()["detail"]


def test_error_supabase_dianggap_tidak_valid(monkeypatch):
    use_supabase(monkeypatch, error=Exception("session_not_found"))
    assert client.get("/auth/me", headers=bearer(make_token())).status_code == 401


def test_supabase_tidak_terjangkau_503(monkeypatch):
    use_supabase(monkeypatch, error=httpx.ConnectError("down"))
    assert client.get("/auth/me", headers=bearer(make_token())).status_code == 503


def test_sub_tidak_cocok(monkeypatch):
    use_supabase(monkeypatch, user=SimpleNamespace(id="22222222-2222-2222-2222-222222222222", email="x@y.z"))
    assert client.get("/auth/me", headers=bearer(make_token())).status_code == 401


def test_token_valid(monkeypatch):
    use_supabase(monkeypatch, user=GOOD_USER)
    r = client.get("/auth/me", headers=bearer(make_token()))
    assert r.status_code == 200
    assert r.json()["user_id"] == USER_ID
    assert r.json()["session_id"] == "sess-1"


def test_endpoint_notes_butuh_token():
    assert client.get("/notes").status_code == 401
    assert client.post("/notes", json={"title": "x"}).status_code == 401


def fake_post(status_code):
    def _post(url, params=None, headers=None, timeout=None):
        assert url == "https://abc.supabase.co/auth/v1/logout"
        assert params == {"scope": "local"}
        assert headers["Authorization"].startswith("Bearer ")
        return SimpleNamespace(status_code=status_code)

    return _post


def test_logout_berhasil(monkeypatch):
    monkeypatch.setattr(main.httpx, "post", fake_post(204))
    r = client.post("/auth/logout", headers=bearer(make_token()))
    assert r.status_code == 204


def test_logout_sesi_sudah_tidak_valid(monkeypatch):
    monkeypatch.setattr(main.httpx, "post", fake_post(401))
    assert client.post("/auth/logout", headers=bearer(make_token())).status_code == 401


def test_logout_token_kedaluwarsa_tidak_menghubungi_supabase(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("tidak boleh dipanggil")

    monkeypatch.setattr(main.httpx, "post", boom)
    r = client.post("/auth/logout", headers=bearer(make_token(exp=int(time.time()) - 5)))
    assert r.status_code == 401


def test_logout_supabase_down(monkeypatch):
    def down(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(main.httpx, "post", down)
    assert client.post("/auth/logout", headers=bearer(make_token())).status_code == 503


def test_logout_scope_tidak_valid():
    r = client.post("/auth/logout?scope=semua", headers=bearer(make_token()))
    assert r.status_code == 422


def test_rate_limit_login(monkeypatch):
    def gagal(_):
        raise Exception("invalid")

    fake = SimpleNamespace(auth=SimpleNamespace(sign_in_with_password=gagal))
    monkeypatch.setattr(main, "new_client", lambda: fake)
    body = {"email": "a@b.com", "password": "salahsalah"}
    kode = [client.post("/auth/login", json=body).status_code for _ in range(main.AUTH_RATE_LIMIT + 2)]
    assert kode[: main.AUTH_RATE_LIMIT] == [401] * main.AUTH_RATE_LIMIT
    assert kode[-1] == 429
    assert "Retry-After" in client.post("/auth/login", json=body).headers


def test_force_https_menolak_http(monkeypatch):
    monkeypatch.setattr(main, "FORCE_HTTPS", True)
    r = client.get("/auth/me")  # TestClient memakai http://
    assert r.status_code == 426
    assert r.json()["detail"] == "HTTPS diwajibkan"


def test_force_https_lolos_lewat_proxy_tls(monkeypatch):
    monkeypatch.setattr(main, "FORCE_HTTPS", True)
    r = client.get("/auth/me", headers={"X-Forwarded-Proto": "https"})
    assert r.status_code == 401  # lolos cek HTTPS, lalu ditolak karena tidak ada token
    assert "max-age" in r.headers["strict-transport-security"]


def test_health_tetap_terbuka_untuk_healthcheck_proxy(monkeypatch):
    monkeypatch.setattr(main, "FORCE_HTTPS", True)
    assert client.get("/health").status_code == 200
