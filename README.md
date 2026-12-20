# Notes App: Android (Kotlin + Compose) + REST API (FastAPI) + Supabase

```
notesapp/
├── app/       Modul Android (Kotlin, Jetpack Compose, Retrofit)
└── backend/   REST API FastAPI (Python) yang terhubung ke Supabase
```

## Fitur
- Daftar, masuk, keluar; sesi diperbarui otomatis (refresh token), jadi tidak logout tiap 1 jam
- Tambah, ubah, hapus catatan (hapus dengan konfirmasi)
- Sematkan catatan, cari catatan, tarik layar ke bawah untuk memuat ulang
- Mode gelap, dynamic color (Android 12+), tampilan edge-to-edge
- Alamat server bisa diubah dari aplikasi (ikon gear di layar login), tanpa build ulang
- Data tiap user terpisah lewat Row Level Security Supabase

## 1. Supabase
1. SQL Editor -> jalankan **seluruh** isi `backend/schema.sql` (aman diulang; otomatis menambah kolom `is_pinned` di tabel lama)
2. Authentication -> Providers -> Email -> matikan **Confirm email**
3. Project Settings -> API -> salin Project URL dan anon public key ke `backend/.env`

## 2. Backend (PowerShell)
```powershell
cd backend
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # lalu isi SUPABASE_URL dan SUPABASE_ANON_KEY
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
Dokumentasi interaktif: http://localhost:8000/docs

## 3. Android
- **Emulator**: langsung jalan, alamat default `http://10.0.2.2:8000/`.
- **HP fisik**: cek IP laptop dengan `ipconfig` (IPv4 Wi-Fi), lalu di layar login ketuk ikon gear dan isi `http://IP-LAPTOP:8000/`.
  HP dan laptop harus satu Wi-Fi. Kalau tidak tersambung, izinkan port 8000 di Windows Firewall.
- Build **debug** boleh memakai `http://`. Build **release** wajib `https://`.

## Endpoint
| Method | Path | Auth | Keterangan |
|---|---|---|---|
| POST | /auth/register | - | `{email, password}` |
| POST | /auth/login | - | `{email, password}` |
| POST | /auth/refresh | - | `{refresh_token}` -> token baru |
| GET | /notes | Bearer | disematkan dulu, lalu terbaru diubah |
| POST | /notes | Bearer | `{title, content, is_pinned}` |
| GET | /notes/{id} | Bearer | detail |
| PUT | /notes/{id} | Bearer | ganti seluruh isi |
| PATCH | /notes/{id} | Bearer | ubah sebagian field, mis. `{is_pinned: true}` |
| DELETE | /notes/{id} | Bearer | hapus (204) |

Respons login/register/refresh: `access_token`, `refresh_token`, `expires_in`, `user_id`, `email`.

## Keamanan
- Jangan commit `backend/.env` (sudah ada di `.gitignore`) dan jangan bagikan file zip yang berisi `.env`.
- Token login disimpan di SharedPreferences dan dikecualikan dari backup Android.
