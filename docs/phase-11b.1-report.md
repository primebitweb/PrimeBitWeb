# Phase 11b.1 report — Lead Generation Center foundation, with notifications with sound

## Objective

Start the Lead Generation Center with the parts everything else rests on (no lead source or AI changes yet), and, at the CEO's request in the same phase, notifications with sound on the phone and the computer.

## Implemented

**Notifications with sound (Web Push)**
- `pywebpush` (new dependency: encrypts each message for the device and signs it with the server's VAPID key, as Apple and Google require). Keys made with `scripts\push-keys.ps1`, kept in `.env`.
- Migration 0024: `push_subscriptions`, `users.push_categories`. API `/push/config`, `/push/subscriptions`, `/push/unsubscribe`, `/push/subscriptions/{id}`, `/push/test`; `push_categories` on `/auth/me`.
- Every notification is also pushed to the person's devices in the categories they chose, after the database commit, in the background; gone devices are removed.
- Web: manifest and icons (Home Screen app on the iPhone), service worker (shows the notification, opens its page, refreshes an open bell), Settings card (turn on/off for this device, iPhone steps, categories, test, devices), in-app chime; the bell checks every 30 s.

**Lead Generation foundation (11b.1)**
- Migration 0025: new stages (researching, contact prepared, responded, negotiation, not relevant), priority, score with reasons, industry, domain key (filled from existing websites), where/when found, AI employee, next step; `lead_findings`; `do_not_contact`.
- Duplicates refused by domain / email / phone with the existing lead returned; merge endpoint and banner.
- Findings with area and basis (verified needs a source); score = sum of reasons (0–100); list filter by priority / industry / minimum score and sort by score.
- Do-not-contact list (page, API), kept when deleting a lead on request; matching leads flagged.
- Docs: setup 3s and 3t, security, database, frontend, roadmap.

## Tests executed

| Check | Result |
|---|---|
| Backend `pytest` | 415 passed (new: `test_push.py` 4, `test_lead_research.py` 8; `test_leads.py` adjusted for the no-duplicates rule) |
| Browser: notifications (manifest, icons, service worker, a push shown as a system notification and refreshing the bell, iPhone steps, phone layout) | 12/12 |
| Browser: leads foundation (new fields, duplicate refused, finding needs source, score adds up, merge, not relevant, delete → do-not-contact, phone layout) | 13/13 |
| Browser: 11.4 website form and outside access (regression) | 12/12 |
| Migrations 0023 → 0025 up, down (stages mapped back), up; `alembic check` | clean |
| Upgrade check: copy at 0023 with existing leads → `db-init.ps1` + `test.ps1` | "All checks passed"; domains filled, shared hosts left empty |
| `tsc`, `eslint`, `next build` | clean |

## Known issues

- Real delivery through Apple / Google could not be tried here (their push services are not reachable from this environment): encryption and signing were checked by decrypting messages in the tests, and the system notification by delivering a push to the service worker in Chromium. The first real try is on the CEO's iPhone and PC.
- iPhone: notifications only from the Home Screen app (iOS 16.4+); the sound is the phone's default notification sound and follows Focus.
- Existing leads whose website is a page on a shared host (Facebook, Instagram…) get their duplicate key on their next save.
- Nothing finds or analyses leads automatically yet: that is 11b.2 / 11b.3.

## Next phase

11b.2 — website analysis: measured checks (HTTPS, mobile, WordPress / WooCommerce, page weight and speed, basic SEO) saved as verified findings with their source, and Omar's assessment labelled as such.
