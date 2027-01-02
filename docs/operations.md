# Operations: running, updating and backing up

How to keep the system running day to day on the office PC (Windows). Installing it the first time is in [setup.md](setup.md).

## Every day

```powershell
cd "PrimeBitWeb AI Company OS"
powershell -ExecutionPolicy Bypass -File .\scripts\run.ps1
```

- Two windows open: the API (port 8000) and the web app (port 3000). Keep them open while you work; closing them stops the system.
- `run.ps1` rebuilds the web app by itself when the code changed, and makes **a backup of the database once a day** (below).
- Open http://localhost:3000 on the PC, or the Tailscale address on the phone (`scripts\online.ps1 -Action status` shows it).

## Updating to a new version

After a pull request is merged on GitHub:

```powershell
git checkout main
git pull
powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1      # a backup before the update
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1       # only when the report says the update adds packages
powershell -ExecutionPolicy Bypass -File .\scripts\db-init.ps1     # always: updates the database
powershell -ExecutionPolicy Bypass -File .\scripts\run.ps1
```

If something is wrong after an update, the previous version is one `git checkout <old commit>` away, and the database can be put back with `restore.ps1` (below).

## Backups

**What is backed up:** everything in the database (clients, leads, projects, tasks, invoices, messages, the activity log, settings of the AI employees…), in PostgreSQL's own format.

**What is not:** the `.env` file (passwords and keys). Keep a copy of `.env` somewhere safe (a USB stick or a password manager), once, and again when you change it.

| When | How |
|---|---|
| Automatically | `run.ps1` makes one when the newest is older than 20 hours. If it can't (e.g. PostgreSQL's tools are missing), it says so in yellow and the system starts anyway. |
| By hand | `powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1` |
| Keep more | `backup.ps1 -Keep 30` (the default keeps the newest 14) |

- Files are in the `backups` folder of the project: `primebitweb-<date>-<time>.dump`. Each one is checked right after it is written.
- The backups are on the same disk as the system. **Once a week, copy the `backups` folder to another place** (a USB disk, Google Drive or OneDrive). A backup on the same disk does not help if the disk fails.
- `pg_dump.exe` comes with PostgreSQL; the scripts find it in `C:\Program Files\PostgreSQL\<version>\bin` by themselves.

### Putting a backup back (restore)

This **replaces everything** in the database with the backup's contents.

1. Close the two windows of `run.ps1` (the restore refuses while the system is running).
2. Run one of:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1                                   # the newest backup
   powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 -File .\backups\primebitweb-20270102-090000.dump
   ```

3. Type `RESTORE` when asked.
4. Start the system again with `run.ps1`.

Before it changes anything, the restore makes a backup of the current data (`...-before-restore.dump`), so a restore by mistake can be undone by restoring that file. The restore runs in one transaction: if it fails half way, nothing changes. A backup from an older version works: the database is updated to this version right after.

### Moving to a new PC or server

1. Install the system on the new machine ([setup.md](setup.md)), up to `db-init.ps1`.
2. Copy `.env` and the newest backup file from the old machine.
3. Run `restore.ps1 -File <the copied file>`, then `run.ps1`. Sign in with the same accounts as before.

## Emergency stop

If an AI employee does something it should not, press **Emergency stop** on the Approvals page. Nothing is sent, started or changed by the AI until you lift it. Messages waiting to be sent stay waiting.

## Troubleshooting

The table in [setup.md](setup.md#troubleshooting) covers start-up problems. Also:

| Symptom | Fix |
|---|---|
| `npm.ps1 cannot be loaded because running scripts is disabled` | Once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` (answer Y), or use `npm.cmd` instead of `npm`. |
| The daily backup says `pg_dump was not found` | PostgreSQL's command-line tools are missing: run the PostgreSQL installer again and tick **Command Line Tools**. |
| `restore.ps1` says the system is running | Close the API and web windows (or whatever uses port 8000: `Get-NetTCPConnection -LocalPort 8000`). |
| The phone can't open the system | The PC must be on with `run.ps1` running, and Tailscale connected on both; `scripts\online.ps1 -Action status`. |
| Emails are not sent | `scripts\email-test.ps1`; the Gmail app password must be in `.env` (see setup.md, Email). |
| An AI employee says the provider is busy | FreeLLMAPI's free quota is used up for now; try later or add a key in FreeLLMAPI. |
| The disk is filling up | Old backups beyond the newest 14 are deleted automatically; the `-before-restore` ones are kept, delete them by hand when no longer needed. |

## Where things are

| What | Where |
|---|---|
| Settings and secrets | `.env` (never share it, never commit it) |
| Backups | `backups\` |
| Cached map data for lead campaigns | `data\overture\` (can be deleted; it is downloaded again when needed) |
| What every user and AI employee did | The **Activity** page |
| API log | The API window (each line has a request id that also appears in the activity log) |
