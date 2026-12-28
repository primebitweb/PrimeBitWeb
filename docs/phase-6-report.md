# Phase 6 report — AI infrastructure

Date: 2026-12-28 · Branch: `phase-6/ai-infrastructure` (built on `phase-5/notifications`, PR #15)

## Objective

Connect the platform to its own AI provider through the backend, behind one layer that every AI employee will use. That layer covers configuration, structured answers, usage tracking and limits, errors, timeouts, the execution log and a global AI pause, and it never exposes the key.

## Provider choice and what was verified

The master prompt names FreeLLMAPI ("if its actual endpoint and authentication are available") and Ollama (optional, local).

- **FreeLLMAPI** (github.com/tashfeenahmed/freellmapi) was checked against its own README and server source (cloned read-only):
  - **Endpoints:** OpenAI-compatible `POST /v1/chat/completions` and `GET /v1/models`; `?available=true` limits the list to the models it can serve now.
  - **Authentication:** `Authorization: Bearer <unified key>` (the key starts with `freellmapi-`).
  - **Errors:** a wrong key answers 401 `authentication_error`; an upstream failure 502 `provider_error`; when every provider is cooling down, an error status with `Retry-After`.
  - **Replies:** `usage` is always present in non-streamed replies. Model `auto` lets its router choose.
  - **Windows:** the desktop app (Microsoft Store / `.exe`) listens on `http://127.0.0.1:31415/v1`; a source or Docker install on `http://localhost:3001/v1`.
  - FreeLLMAPI is the default here.
- **Ollama** was not verified in this phase: its documentation was not read and it is not installed on the CEO's PC. Any server with the same OpenAI-compatible API can be used with `AI_PROVIDER=openai_compatible`, but nothing is claimed about Ollama until it is tested.
- Installing and running FreeLLMAPI itself in the development environment was not allowed there. So, as the master prompt requires ("Do not assume an AI provider works until a real request succeeds"), **the real request is done on the CEO's PC** with his FreeLLMAPI key, using the steps below. The phase is not complete until that request succeeds.

## Implemented

Settings (`.env`):
- `AI_PROVIDER` (`none` / `freellmapi` / `openai_compatible`), `AI_BASE_URL` (default for FreeLLMAPI: `http://127.0.0.1:31415/v1`), `AI_API_KEY` (a secret value) and `AI_MODEL` (default `auto` for FreeLLMAPI).
- `AI_TIMEOUT_SECONDS` (5–300, default 60) and `AI_MAX_OUTPUT_TOKENS`.
- Daily limits: `AI_DAILY_REQUEST_LIMIT` (500) and `AI_DAILY_TOKEN_LIMIT` (500,000); 0 means no limit.
- No new dependency: HTTP uses Python's standard library.

Provider layer (`app/ai/providers.py`):
- Chat completions and the model list.
- Every failure becomes a stable code: `ai_auth_failed`, `ai_unreachable`, `ai_timeout`, `ai_rate_limited` (with retry-after), `ai_model_not_found`, `ai_bad_request`, `ai_provider_error`, `ai_bad_response`, `ai_empty_response`.
- The key is removed from any error text, and the address is shown without credentials.

`complete()` (`app/ai/client.py`) is the only way to ask the AI:
- **Refuses** (logged as `blocked`, nothing sent) when no provider is configured, the emergency stop is on, the AI is paused, or today's request or token limit is reached.
- **Logs** every request in `ai_runs` in its own transaction, so the log survives if the caller fails.
- **Structured answers:** asks for JSON (`response_format`, plus an instruction with the schema), validates it with pydantic, and asks once to correct it before failing with `ai_invalid_output`. If a model rejects `response_format`, it asks again without it.
- **Model:** the one requested, else the AI employee's own `model_name`, else `AI_MODEL`.

Global AI pause:
- On `system_controls` (migration `0011`); a reason is required.
- Changed with `agents.control`; audited (`ai.paused` / `ai.resumed`).
- Everyone else is notified ("{name} paused the AI").

API:
- `GET /ai/status`: provider, address, model, key set or not, pause, emergency stop, today's usage, last success / failure.
- `POST /ai/test`: a real request with a structured answer.
- `GET /ai/models`, `GET /ai/runs`, `GET /ai/runs/{id}` (with previews), `POST /ai/pause`.
- New permission `ai.read` (CEO; 23 permissions). Test and model listing need `settings.manage`.

Command line: `python -m app.cli ai-test` runs the same check as the button and prints the answer, model, time and tokens.

Interface: new page **AI** (`/ai`) in the sidebar.
- Connection card (never shows the key), with "Test connection" showing the real answer, the model that answered, the time and the tokens.
- Available models, each with "test this model".
- Setup steps when nothing is configured.
- Today's usage against the limits.
- The AI pause.
- The execution log with filters and details.
- Errors are explained in Arabic or English, with the technical line on demand.

Fixed on the way: when a provider answers with an error, the connection is now closed (it was left open until garbage collection).

## Tests executed

| # | Scenario | Result |
|---|---|---|
| 1 | Backend `pytest -W error`: 292 tests, 22 new for AI | PASS 292/292 |
| 2 | Real HTTP against a local server that answers like FreeLLMAPI (per its source): success with a structured answer and usage; request carries model, `response_format`, no streaming, schema instruction | PASS |
| 3 | Invalid key (401) → `ai_auth_failed`; provider 502, busy 429 + Retry-After 42, unknown model 404, HTML instead of JSON, empty message → each its own code, logged with HTTP status | PASS |
| 4 | Provider not running (closed port) → `ai_unreachable`; slow answer with a 1-second timeout → `ai_timeout` after about 1 second (504) | PASS |
| 5 | Structured answer repaired once (2 attempts, tokens added up); still wrong → `ai_invalid_output` with the output kept; model rejecting `response_format` → retried without it; provider without usage → "not reported" | PASS |
| 6 | Secrets: key absent from errors, log previews, status / runs / run detail answers and audit entries (even when the provider echoes it back); `SecretStr` hides it in settings; address without user / password / query | PASS |
| 7 | Not configured, AI paused, emergency stop, daily request limit (2) and token limit → blocked and logged, nothing sent to the provider; pause needs a reason; others notified; log survives the caller's rollback | PASS |
| 8 | API: status, test (success and failure with `run_id`), models (FreeLLMAPI `?available=true`), runs list / filter / detail; viewer 403 on all AI endpoints; signed out 401; cross-site POST 403 | PASS |
| 9 | Migration upgrade → downgrade → upgrade; `schema.sql` regenerated | PASS |
| 10 | ESLint, `tsc`, `next build` | PASS |
| 11 | Browser, provider not configured: page shows "not configured", key "not set", setup steps, no test button, empty log | PASS |
| 12 | Browser, connected to the local FreeLLMAPI stand-in: test → real answer in Arabic, model used, time, 52 tokens; badge "tested successfully", usage 1 of 500; models list; "busy" model → Arabic explanation; log rows, filter and details with previews; pause needs a reason, the test while paused is refused ("AI is paused") and logged as blocked; resume; the key appears nowhere in the page or in any of 23 API answers; English + dark; mobile 390 px no overflow; viewer has no AI menu and receives the pause notifications; no page errors | PASS |
| 13 | **Real request to the real FreeLLMAPI** on the CEO's PC (2026-12-28 11:56): desktop app at `http://127.0.0.1:31415/v1`, model `auto` → answered by `openai/gpt-oss-20b`, structured answer "أهلا وسهلا بفريق PrimeBitWeb", 516 ms, 450 tokens; badge "tested successfully"; usage 7 requests / 1,593 tokens today (including the earlier refused-key attempts) | **PASS** |
| 14 | CEO's path: fresh clone of `main` with data → pull this branch → db-init (→ 0011, data kept) → `test.ps1` | see the delivery message |

## Fixes after the CEO's first run (2026-12-28)

Reported: `test_ai.py::test_settings_defaults_and_validation` failed, the run was interrupted, and it wasn't clear where `ai-test` is.

- **Test read the CEO's own `.env`.** The defaults test built settings without ignoring `.env`, so a real `AI_MODEL=auto` there made it fail. The AI tests now give every AI setting themselves, and the defaults tests ignore `AI_*` from the environment and `.env`.
- **System proxy.** Python's `urllib` follows the proxy set in Windows' Internet settings. Requests to a provider on this computer (`127.0.0.1` / `localhost`, as FreeLLMAPI's desktop app) now always go direct; remote providers still follow the system proxy. A new test sets a dead proxy for everything: it failed on the old code (the request went to the proxy) and passes now. The AI tests also use a 5-second timeout, so a stuck request fails quickly instead of hanging.
- **Which key is set.** The CEO's screenshot showed the real FreeLLMAPI answering 401 "Invalid API key": the provider was running and reachable, and only the key was wrong. FreeLLMAPI's source shows its Unified API key is `freellmapi-` + 48 hex characters (59 in total), and `fla_…` is a licence key, not an API key. `/ai/status`, the AI page and `ai-test` now say what kind of key `.env` holds (unified / licence / does not start with `freellmapi-` / wrong length / spaces or quotes) without showing it, and the error text says to restart `dev.ps1` after editing `.env`. `freellmapi-` and other code words now keep their direction inside Arabic sentences (checked by measuring character positions).
- **Pause in the Activity log.** The CEO paused and resumed the AI and expected the execution log to change. That log lists only requests to the AI (a request refused while paused appears as "blocked"); pausing and resuming are recorded in the Activity log. They were there, but under their technical names. Now `ai.paused`, `ai.resumed` and `ai.test` have Arabic/English labels, the Activity log has an "AI" filter, and the pause card says where pausing is recorded, with a link.
- **`scripts\ai-test.ps1`.** Runs the check from the project folder (`-Model` optional) and ends with "AI provider: OK" or what to do.
- Checked:
  - AI tests with CEO-like AI settings in the environment; full backend 299/299 (key kind in status and CLI, never the key).
  - `ai-test.ps1` from a fresh clone of `main` in four cases:
    - not configured → exit 2 with the setup hint;
    - FreeLLMAPI-like server on `127.0.0.1:31415` → answer, model, time, tokens;
    - wrong key → `ai_auth_failed`;
    - server stopped → `ai_unreachable`.

## Known issues

- Ollama is not verified (see above).
- No streaming: answers come back whole (enough for agents; can be added when a screen needs it).
- Limits are per company day for the whole company; there are no per-employee limits yet (they come with the AI employees in Phase 7).
- The provider, key and model are changed in `.env` (then restart), not from the interface. Changing secrets through the browser would expose them.
- Background jobs (Phase 8) are not used: requests run while the screen waits, up to the timeout.
