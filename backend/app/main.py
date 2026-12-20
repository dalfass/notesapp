import os
from typing import Optional
from uuid import UUID

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from postgrest.exceptions import APIError
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from supabase import Client, create_client

load_dotenv()
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_ANON_KEY")
if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("SUPABASE_URL dan SUPABASE_ANON_KEY belum diisi di file backend/.env")

app = FastAPI(title="Notes API", version="2.0.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


def new_client() -> Client:
    return create_client(SUPABASE_URL, SUPABASE_KEY)


@app.exception_handler(APIError)
async def postgrest_error_handler(_: Request, exc: APIError):
    # Error dari database (mis. pelanggaran RLS / data tidak valid)
    return JSONResponse(status_code=400, content={"detail": exc.message or "Permintaan ke database gagal"})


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


@app.post("/auth/register", response_model=AuthResponse, status_code=201)
def register(body: AuthRequest):
    try:
        res = new_client().auth.sign_up({"email": body.email, "password": body.password})
    except Exception as e:
        msg = str(e)
        if "already" in msg.lower() and "registered" in msg.lower():
            msg = "Email sudah terdaftar"
        raise HTTPException(400, msg)
    return to_auth_response(res)


@app.post("/auth/login", response_model=AuthResponse)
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


def current_client(authorization: Optional[str] = Header(None)) -> Client:
    """Client Supabase yang membawa JWT user, sehingga Row Level Security berlaku."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Token tidak ada")
    token = authorization.split(" ", 1)[1]
    client = new_client()
    try:
        user = client.auth.get_user(token)
        valid = bool(user and user.user)
    except Exception:
        valid = False
    if not valid:
        raise HTTPException(401, "Token tidak valid atau kedaluwarsa")
    client.postgrest.auth(token)
    return client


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
