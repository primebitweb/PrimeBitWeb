# Phase 13.2 report — Messages by AI employees

## Objective

The CEO wanted AI employees to email leads and clients, each according to their job. A message is sent either after his approval or, if he allows it for an employee, automatically.

## Implemented

**Database (migration 0032)**
- New table `outbound_messages`.
- New column `agents.messaging`.
- `message` added to the agent task kinds, the email kinds and the approval related types.

**Messages by job (`app/core/messaging.py`)**

| Employee | Message | Recipient |
|---|---|---|
| Laila | first message, follow-up | a lead |
| Hassan | support reply (from what the CEO says the client asked) | a client or a lead |
| Mona | payment reminder | an issued, unpaid invoice's customer, with the company's payment info |
| Karim | delivery message | a project's client, from the project's done tasks |

**Writing**
- The AI writes in the background, from the record's facts only:
  - the lead's fit reasons and website findings;
  - the services catalog for first messages;
  - earlier messages, so follow-ups and reminders build on them.
- The writer adds assumptions and questions for the CEO.

**Sending, always through an approval request (`email.send`)**
- **"After my approval":** the CEO approves on the message (after editing it, if he wants) or on the approvals page. It goes out at once.
- **"Automatically within a daily limit":** a standing approval the CEO confirms explicitly. Each message still gets its own approval request, recorded as approved by the standing approval and the person who gave it. It stops during the emergency stop; past the limit, messages wait for the CEO.
- The approval is used once, with its payload hash checked. Editing a message creates a new request for exactly the new text. If the mail server refuses, the approval stays usable and the message can be sent again.
- **Never sent:** to do-not-contact addresses (checked again right before sending), without an email address, or as a second first message.
- **Opt-out:** first messages and follow-ups end with an opt-out line, plus a link when the website form is online. The link adds the address to do-not-contact and cancels any message waiting for it.
- **After a first message:** the lead becomes *contacted*, gets an email activity, and a follow-up date in 4 days.

**API**
- `/messages`: list, detail, write, bulk (up to 50 leads), send, reject.
- `/agents/{key}/messaging`.
- `/intake/unsubscribe` (public).
- The approvals page's approve / reject / withdraw now act on the message too.

**Web**
- Messages page with filters, and a page per message.
- A "Messages from AI employees" card on the lead, client, invoice and project pages.
- "Sending messages" card on the employee page.
- "Write first messages to n leads" on a campaign's page.
- Messages are linked from approval requests.

**Docs**
- setup 3aa, security, database, architecture, frontend, roadmap, README.

No new dependency.

## Tests executed

| Check | Result |
|---|---|
| Backend `pytest` | 455 passed (new `test_messages.py`: 5, with a fake model and a fake mail server) |
| Browser 13.2 (14 checks) | 14/14 |
| Browser 13.1 again (regression) | 14/14 |
| Migration 0031 → 0032, down / up, `alembic check` | clean |
| Upgrade check: copy at 0031 → `db-init.ps1` + `test.ps1` | "All checks passed" |
| `tsc`, `eslint`, `next build` | clean |

The unit tests cover:
- sending is off by default; turning it on and off adds and removes the permission; auto mode needs confirmation;
- a first message waiting for approval, edited and sent: the edited text gets its own approval, and the opt-out line and link are added;
- the lead's stage, activity and follow-up date after sending;
- no second first message;
- a follow-up approved on the approvals page;
- automatic payment reminders within the daily limit, waiting past it and during the emergency stop;
- do-not-contact;
- a mail-server refusal, then sending again;
- the unsubscribe link;
- reject;
- support replies needing what the client asked;
- bulk first messages with the reasons for skipped leads.

The browser checks cover:
- employees don't send by default;
- approval mode for Laila; nothing sent before approval;
- the writer's questions shown;
- edit and send;
- the opt-out line and link;
- the lead becoming *contacted*;
- the approval used once;
- auto mode needing the confirmation;
- Mona sending the reminder by herself;
- the messages page;
- the unsubscribe link;
- the phone layout;
- no page errors.

## Known issues

- The system doesn't read the inbox yet. Replies, including "unsubscribe" by reply, reach `COMPANY_EMAIL`, and the CEO adds the address to do-not-contact by hand. The link does it automatically.
- Follow-ups are written on request, not on a schedule. A daily "follow-ups due" workflow can come later.
- Email only. WhatsApp needs an approved business API and isn't included.
- Gmail limits daily sending; keep the automatic daily limits small (20 by default).

## Next phase

13.3: lead generation reports:
- campaigns and how many leads they found;
- messages sent, replies recorded, stages reached;
- which industries and cities convert.
