# Phase 11.4 report — Outside access (Tailscale) and the website form → leads

## Objective

Open the system from the CEO's phone without a domain or a server, and turn messages from the company website (GitHub Pages) into leads, without making the system itself public.

## Implemented

- **One address.** The web app forwards `/api/*` to the backend (`next.config.ts` rewrites, `API_INTERNAL_URL`, 200 s timeout). The browser no longer needs to reach port 8000; an old `NEXT_PUBLIC_API_URL=http://localhost:8000` keeps working on the PC and is ignored on other devices.
- **HTTPS-aware backend.** The origin of `APP_URL` is trusted for CORS and the CSRF check; the session cookie becomes `Secure` when `APP_URL` is `https://`; the audit log and limits use the real visitor address from `X-Forwarded-For`, only when the request comes from this PC.
- **Funnel guard.** Requests marked by Tailscale Funnel reach only `/api/v1/intake/*` and `/api/v1/health`; everything else answers 403 `public_access_blocked`.
- **Website form.** `POST /api/v1/intake/website` (form or JSON) and `GET /api/v1/intake/ping`: key (`INTAKE_KEY`, 16+ characters), allowed websites (`INTAKE_ORIGINS`), size and field limits, hidden anti-bot field, limits per address and per hour (counted from the audit log). A message creates a lead (source Website, stage New, phone normalized when valid) or, for the same email/phone within 30 days, a note on the open lead; people who can read leads get a `lead.received` notification (and email if they chose "Leads").
- **Settings card** "Access from outside and the website form": address and status, form status and address, allowed websites, limits, messages received, and the ready HTML/JS to paste into the website with a Copy button. `GET /api/v1/online/status` (`settings.manage`).
- **Scripts.** `scripts\run.ps1`: daily start (builds the web app when the code changed, API + web on 127.0.0.1 only). `scripts\online.ps1`: `start` (private `tailscale serve` on 443 for the whole system, public `tailscale funnel` on 8443 for `/intake` only when `INTAKE_KEY` is set, and the `APP_URL` line to put in `.env`), `status`, `stop`, `key` (random key).
- **Docs.** setup 3r (step by step), security, architecture, frontend, database, roadmap.

No migration and no new dependency.

## Tests executed

| Check | Result |
|---|---|
| Backend tests (`pytest`) | 403 passed (7 new in `tests/test_intake.py`) |
| Browser test (Playwright, 12 checks): settings card, snippet pasted on a page of another origin → success message → lead and notification, anti-bot field, the system from another address (as the phone) with no call to port 8000, no sideways scroll on a phone, no page errors | 12/12 |
| Over-the-limit case seen in the browser: the website showed "not sent, try again later" (429) | as designed |
| Upgrade check: copy at main (0023) → this branch, `db-init.ps1` + `test.ps1` | "All checks passed" |
| `tsc --noEmit`, `eslint`, `next build` | clean |
| PowerShell parser on `run.ps1` and `online.ps1`; `online.ps1 -Action key` | OK |

## Known issues

- Tailscale itself was not run here (not available in this environment). The `serve` / `funnel` flags, the per-port Funnel setting, the path stripping of `--set-path` and the `Tailscale-Funnel-Request` header were checked in Tailscale's source code. The first run on the PC may ask to allow HTTPS certificates and Funnel for the account (one click each).
- Messages arrive only while the PC and the system are running; otherwise the website shows "not sent, try again later".
- The key is visible in the website's HTML by design; the limits and the anti-bot field are what stop abuse.
- Address limits count the visitor's internet address as Tailscale reports it; many visitors behind one mobile-operator address share the limit (5 per hour by default, adjustable).

## Next phase

After approval: Phase 11b (Lead Generation Center) only when the CEO says so, or Phase 12 (more AI employees).
