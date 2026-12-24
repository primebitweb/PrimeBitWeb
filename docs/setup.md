# Setup on Windows

Lightweight by design: no Docker, no local AI models, two terminal windows.

## 1. Install the tools (once)

Check what you have: `powershell -ExecutionPolicy Bypass -File .\scripts\check-env.ps1`

Install anything missing with winget, then **open a new PowerShell window**:

```powershell
winget install Git.Git
winget install Python.Python.3.12
winget install OpenJS.NodeJS.LTS
# PostgreSQL is needed from Phase 2 (installs as a Windows service that starts with Windows).
winget install PostgreSQL.PostgreSQL.16
```

The winget install runs unattended and, per EDB's guide, sets the `postgres` user's password to `postgres`. Use that in `DATABASE_URL` for local development (or change it in pgAdmin and update `.env`).

## 2. Get the code and install packages

```powershell
git clone https://github.com/primebitweb/PrimeBitWeb.git
cd PrimeBitWeb
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

`setup.ps1` creates `apps\api\.venv`, installs the Python and npm packages, and creates `.env` and `apps\web\.env.local` from the examples (existing files are never overwritten).

## 3. Settings

Root `.env` (backend):

| Variable | Default | Meaning |
|---|---|---|
| `APP_ENV` | `development` | `development`, `test` or `production` |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | browser origins allowed to call the API |
| `DATABASE_URL` | `postgresql+psycopg://postgres:CHANGE_ME@localhost:5432/primebitweb` | replace `CHANGE_ME` with your PostgreSQL password |
| `DB_CONNECT_TIMEOUT` | `3` | seconds |

`apps\web\.env.local` (frontend): `NEXT_PUBLIC_API_URL=http://localhost:8000`. Restart `npm run dev` after changing it.

Optional now, required in Phase 2 — create the database once:

```powershell
& "C:\Program Files\PostgreSQL\16\bin\createdb.exe" -U postgres primebitweb
```

## 4. Run

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1
```

Two windows open: the API on port 8000 and the web app on port 3000. Stop them with Ctrl+C or by closing the windows.

Manual alternative (two terminals):

```powershell
# terminal 1
cd apps\api; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
# terminal 2
cd apps\web; npm run dev
```

## 5. Test

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\test.ps1
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| "running scripts is disabled on this system" | Use the `powershell -ExecutionPolicy Bypass -File ...` form shown above. |
| Page shows **Backend API: Not reachable** | The API window is closed or crashed; read its last lines, then run `dev.ps1 -Only api`. |
| Page shows **Database: Unavailable** | PostgreSQL not running, wrong password in `DATABASE_URL`, or database `primebitweb` not created. Fine before Phase 2. |
| Port 3000 or 8000 already in use | Close the old API/Web windows, or find the process: `Get-NetTCPConnection -LocalPort 8000`. |
| `python` opens the Microsoft Store | Install Python with winget (above) and open a new window. |

## Working copy and GitHub

GitHub (`primebitweb/PrimeBitWeb`) is the single source of truth.

- Work only in the folder created with `git clone`. Check a folder with `git remote -v`: it must show `https://github.com/primebitweb/PrimeBitWeb.git`.
- Any older copy made by downloading or uploading files is **not** linked to GitHub. Rename it (e.g. `PrimeBitWeb-old`) and keep it only as a backup.
- Before testing a new phase: `git pull` (or `git fetch origin; git checkout <phase-branch>`).
- Each phase is developed on its own branch (`phase-N/...`) and merged into `main` after approval.
- Only one assistant/tool should change the code at a time, to avoid conflicts.
