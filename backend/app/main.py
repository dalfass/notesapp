import base64
import json
import os
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Literal, Optional
from uuid import UUID

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from postgrest.exceptions import APIError
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from supabase import Client, create_client

load_dotenv()
SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_ANON_KEY")
if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("SUPABASE_URL dan SUPABASE_ANON_KEY belum diisi di file backend/.env")

# Penerbit (iss) yang sah untuk token. Ubah lewat SUPABASE_JWT_ISSUER kalau memakai custom domain.
EXPECTED_ISSUER = os.getenv("SUPABASE_JWT_ISSUER") or f"{SUPABASE_URL}/auth/v1"
# Batas percobaan login/daftar per alamat IP per menit
AUTH_RATE_LIMIT = int(os.getenv("AUTH_RATE_LIMIT", "10"))
AUTH_RATE_WINDOW = 60
# Di production (di belakang proxy/hosting yang memasang TLS) set FORCE_HTTPS=true.
FORCE_HTTPS = os.getenv("FORCE_HTTPS", "false").strip().lower() in ("1", "true", "yes")

app = FastAPI(title="Notes API", version="3.0.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


@app.middleware("http")
async def https_only(request: Request, call_next):
    """Kalau FORCE_HTTPS aktif: tolak request http:// (426) dan kirim header HSTS."""
    if FORCE_HTTPS:
        proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip().lower()
        if proto != "https" and request.url.path != "/health":
            return JSONResponse(status_code=426, content={"detail": "HTTPS diwajibkan"})
    response = await call_next(request)
    if FORCE_HTTPS:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


def new_client() -> Client:
    return create_client(SUPABASE_URL, SUPABASE_KEY)


@app.exception_handler(APIError)
async def postgrest_error_handler(_: Request, exc: APIError):
    # Error dari database (mis. pelanggaran RLS / data tidak valid)
    return JSONResponse(status_code=400, content={"detail": exc.message or "Permintaan ke database gagal"})


# ---------- Rate limit (in-memory, per proses) ----------
class SlidingWindowLimiter:
    def __init__(self, limit: int, window: float):
        self.limit = limit
        self.window = window
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                retry = int(self.window - (now - hits[0])) + 1
                raise HTTPException(
                    429,
                    f"Terlalu banyak percobaan. Coba lagi dalam {retry} detik.",
                    headers={"Retry-After": str(retry)},
                )
            hits.append(now)
            if len(self._hits) > 1000:  # bersihkan key lama agar memori tidak membengkak
                stale = [k for k, v in self._hits.items() if not v or now - v[-1] > self.window]
                for k in stale:
                    del self._hits[k]


auth_limiter = SlidingWindowLimiter(AUTH_RATE_LIMIT, AUTH_RATE_WINDOW)


def rate_limit_auth(request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    auth_limiter.check(ip)


# ---------- Schemas ----------
class AuthRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=72)


class RefreshRequest(BaseModel):
    refresh_token: str


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: Optional[int] = None
    user_id: str
    email: str


class NoteIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)
    content: Optional[str] = Field(default=None, max_length=20000)
    is_pinned: bool = False


class NotePatch(BaseModel):
    """Semua field opsional: hanya field yang dikirim yang diubah."""

    model_config = ConfigDict(str_strip_whitespace=True)
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    content: Optional[str] = Field(default=None, max_length=20000)
    is_pinned: Optional[bool] = None


# ---------- Verifikasi token ----------
def unauthorized(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def extract_bearer(authorization: Optional[str]) -> str:
    if not authorization:
        raise unauthorized("Token tidak ada")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise unauthorized("Format header harus: Authorization: Bearer <token>")
    return token.strip()


def _decode_part(part: str) -> dict:
    padded = part + "=" * (-len(part) % 4)
    data = json.loads(base64.urlsafe_b64decode(padded))
    if not isinstance(data, dict):
        raise ValueError("bukan objek JSON")
    return data


def check_claims(token: str) -> dict:
    """
    Pemeriksaan klaim secara lokal (cepat, tanpa jaringan). Token yang cacat,
    kedaluwarsa, atau bukan milik pengguna terautentikasi project ini langsung ditolak.
    Keaslian tanda tangan dan status pencabutan sesi diperiksa terpisah oleh Supabase
    (lihat current_auth).
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise unauthorized("Format token tidak valid")
    try:
        header = _decode_part(parts[0])
        claims = _decode_part(parts[1])
    except Exception:
        raise unauthorized("Format token tidak valid")

    if str(header.get("alg", "")).lower() in ("", "none"):
        raise unauthorized("Algoritma token tidak diizinkan")

    exp = claims.get("exp")
    if not isinstance(exp, (int, float)):
        raise unauthorized("Token tidak memiliki masa berlaku")
    if exp <= time.time():
        raise unauthorized("Token kedaluwarsa")

    aud = claims.get("aud")
    audiences = aud if isinstance(aud, list) else [aud]
    if "authenticated" not in audiences or claims.get("role") != "authenticated":
        raise unauthorized("Token bukan milik pengguna yang sudah login")
    if claims.get("iss") != EXPECTED_ISSUER:
        raise unauthorized("Penerbit token tidak dikenal")
    if not claims.get("sub"):
        raise unauthorized("Token tidak memiliki identitas pengguna")
    return claims


@dataclass
class AuthContext:
    client: Client
    user_id: str
    email: Optional[str]
    session_id: Optional[str]
    expires_at: int


def current_auth(authorization: Optional[str] = Header(None)) -> AuthContext:
    """
    Verifikasi dua tahap:
    1. Klaim token diperiksa lokal (check_claims).
    2. Supabase Auth memverifikasi tanda tangan DAN memastikan sesinya masih ada,
       sehingga token dari sesi yang sudah logout ditolak walau belum kedaluwarsa.
    """
    token = extract_bearer(authorization)
    claims = check_claims(token)

    client = new_client()
    try:
        res = client.auth.get_user(token)
        user = res.user if res else None
    except httpx.HTTPError:
        raise HTTPException(503, "Layanan autentikasi tidak dapat dihubungi")
    except Exception:
        user = None
    if user is None:
        raise unauthorized("Sesi tidak valid, sudah keluar, atau token dicabut")
    if str(user.id) != str(claims["sub"]):
        raise unauthorized("Token tidak cocok dengan pengguna")

    client.postgrest.auth(token)  # query berikutnya membawa JWT user, sehingga RLS berlaku
    return AuthContext(
        client=client,
        user_id=str(user.id),
        email=user.email,
        session_id=claims.get("session_id"),
        expires_at=int(claims["exp"]),
    )


def current_client(auth: AuthContext = Depends(current_auth)) -> Client:
    return auth.client


# ---------- Auth ----------
def to_auth_response(res) -> AuthResponse:
    if res.session is None or res.user is None:
        raise HTTPException(
            400,
            "Sesi tidak dibuat. Matikan 'Confirm email' di Supabase "
            "(Authentication > Providers > Email) atau konfirmasi email dulu.",
        )
    return AuthResponse(
        access_token=res.session.access_token,
        refresh_token=res.session.refresh_token,
        expires_in=getattr(res.session, "expires_in", None),
        user_id=res.user.id,
        email=res.user.email,
    )


@app.post(
    "/auth/register",
    response_model=AuthResponse,
    status_code=201,
    dependencies=[Depends(rate_limit_auth)],
)
def register(body: AuthRequest):
    try:
        res = new_client().auth.sign_up({"email": body.email, "password": body.password})
    except Exception as e:
        msg = str(e)
        if "already" in msg.lower() and "registered" in msg.lower():
            msg = "Email sudah terdaftar"
        raise HTTPException(400, msg)
    return to_auth_response(res)


@app.post("/auth/login", response_model=AuthResponse, dependencies=[Depends(rate_limit_auth)])
def login(body: AuthRequest):
    try:
        res = new_client().auth.sign_in_with_password(
            {"email": body.email, "password": body.password}
        )
    except Exception:
        raise HTTPException(401, "Email atau password salah")
    return to_auth_response(res)


@app.post("/auth/refresh", response_model=AuthResponse)
def refresh(body: RefreshRequest):
    """Tukar refresh_token dengan access_token baru (access token Supabase berlaku 1 jam)."""
    try:
        res = new_client().auth.refresh_session(body.refresh_token)
    except Exception:
        raise HTTPException(401, "Sesi berakhir, silakan masuk lagi")
    if res.session is None or res.user is None:
        raise HTTPException(401, "Sesi berakhir, silakan masuk lagi")
    return to_auth_response(res)


@app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    authorization: Optional[str] = Header(None),
    scope: Literal["local", "global", "others"] = "local",
):
    """
    Mencabut sesi di Supabase.
    local = perangkat ini saja, global = semua perangkat, others = semua kecuali ini.
    Setelah ini access token dan refresh token sesi tersebut tidak bisa dipakai lagi.
    """
    token = extract_bearer(authorization)
    check_claims(token)
    try:
        r = httpx.post(
            f"{SUPABASE_URL}/auth/v1/logout",
            params={"scope": scope},
            headers={"apikey": SUPABASE_KEY, "Authorization": f"Bearer {token}"},
            timeout=10,
        )
    except httpx.HTTPError:
        raise HTTPException(503, "Layanan autentikasi tidak dapat dihubungi")
    if r.status_code in (200, 204):
        return Response(status_code=204)
    if r.status_code in (401, 403):
        raise unauthorized("Sesi tidak valid atau sudah berakhir")
    raise HTTPException(502, "Gagal mencabut sesi di Supabase")


@app.get("/auth/me")
def me(auth: AuthContext = Depends(current_auth)):
    """Identitas pemilik token (berguna untuk mengecek token valid)."""
    return {
        "user_id": auth.user_id,
        "email": auth.email,
        "session_id": auth.session_id,
        "expires_at": auth.expires_at,
    }


# ---------- Notes ----------
def _clean(data: dict) -> dict:
    if "content" in data:
        data["content"] = data["content"] or None  # string kosong -> NULL
    return data


@app.get("/notes")
def list_notes(client: Client = Depends(current_client)):
    res = (
        client.table("notes")
        .select("*")
        .order("is_pinned", desc=True)
        .order("updated_at", desc=True)
        .execute()
    )
    return res.data


@app.post("/notes", status_code=201)
def create_note(body: NoteIn, client: Client = Depends(current_client)):
    res = client.table("notes").insert(_clean(body.model_dump())).execute()
    return res.data[0]


@app.get("/notes/{note_id}")
def get_note(note_id: UUID, client: Client = Depends(current_client)):
    res = client.table("notes").select("*").eq("id", str(note_id)).execute()
    if not res.data:
        raise HTTPException(404, "Catatan tidak ditemukan")
    return res.data[0]


@app.put("/notes/{note_id}")
def replace_note(note_id: UUID, body: NoteIn, client: Client = Depends(current_client)):
    res = (
        client.table("notes")
        .update(_clean(body.model_dump()))
        .eq("id", str(note_id))
        .execute()
    )
    if not res.data:
        raise HTTPException(404, "Catatan tidak ditemukan")
    return res.data[0]


@app.patch("/notes/{note_id}")
def patch_note(note_id: UUID, body: NotePatch, client: Client = Depends(current_client)):
    data = _clean(body.model_dump(exclude_unset=True))
    if not data:
        raise HTTPException(400, "Tidak ada data yang diubah")
    res = client.table("notes").update(data).eq("id", str(note_id)).execute()
    if not res.data:
        raise HTTPException(404, "Catatan tidak ditemukan")
    return res.data[0]


@app.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: UUID, client: Client = Depends(current_client)):
    res = client.table("notes").delete().eq("id", str(note_id)).execute()
    if not res.data:
        raise HTTPException(404, "Catatan tidak ditemukan")
    return Response(status_code=204)


@app.get("/")
@app.get("/health")
def health():
    return {"status": "ok"}
