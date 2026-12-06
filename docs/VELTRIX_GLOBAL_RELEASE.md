# Veltrix Global 1.0 — release gate
Updated 2026-12-06. This is a release-readiness record, not a declaration of general availability.

## Verified
- Source backup was restored in an isolated PostgreSQL instance; migration copied and compared all 21 application tables. Supabase cutover completed; Render startup reported PostgreSQL schema verified.
- Production deploy after legacy connection retirement: https://dashboard.render.com/web/srv-dc6lvtom7kps738520hg/deploys/dep-dcah0td9el5s739dcc5g
- Legacy DSN dependency removed in merged PR #62. Render startup confirms schema verified and HTTP 200 after activation. Old database itself is retained.
- Private backup helper passed fixture pg_dump/pg_restore and checksum verification: https://github.com/ivanqwerty2011123-creator/vorix-ai/actions/runs/47622724729. Production backup still pending.
- Supabase security advisor returned no findings; all 21 application tables have RLS and no direct anon/authenticated table grants. Migration preflight role cannot log in and has no current sessions.
- Main integration checks: https://github.com/ivanqwerty2011123-creator/vorix-ai/actions/runs/47564304362
- Public HTTP checks (health, no maintenance, anonymous access rejection, CSRF header, OAuth initialization with PKCE, PWA, security headers): https://github.com/ivanqwerty2011123-creator/vorix-ai/actions/runs/47621950027
- Isolated PostgreSQL account lifecycle, tenant isolation, CRM, simulated email and AI, sandbox payment verification and duplicate prevention: https://github.com/ivanqwerty2011123-creator/vorix-ai/actions/runs/47621950044
- Bounded public latency test (13 requests, up to 3 concurrent): https://github.com/ivanqwerty2011123-creator/vorix-ai/actions/runs/47621950104

## Required before public general availability
- [ ] Verify actual email delivery and registration, reset and recovery using an authorized test mailbox. Previous Resend logs show HTTP 403 with sandbox sender; public registration configuration alone does not establish delivery. If delivery cannot be verified, keep email registration closed until resolved.
- [ ] Verify actual Yandex sign-in and new-account enrollment with an authorized account. PKCE initiation is not proof of successful callback. Keep enrollment restricted until verified.
- [ ] Verify Gemini live response on an authorized test workspace, with a synthetic prompt and no customer data. Mock tests do not establish provider availability.
- [ ] Verify authorized VK community onboarding, inbound events and draft approval. Keep delivery closed to the existing owner pilot unless separately approved. No unsolicited messages.
- [ ] Revoke/rotate exposed legacy database credentials and restrict external network access; preserve the verified backup and rollback copy. Legacy Render database expires 2026-12-30. Do not copy stale source data over the active target after cutover.
- [ ] Confirm backup/restore process for the active Supabase database and retention of backups in a private location. Never commit a dump or credential.
- [ ] Review privacy notice, terms, support and deletion/export process before accepting public customers.
- [ ] Define service limits and capacity budget. Current free Render instance has one process, four threads and can sleep; 13 public requests are not a capacity test. Do not increase traffic or buy infrastructure without authorization.
- [ ] If charging customers: establish merchant eligibility, complete provider onboarding and use test credentials first; implement production order reconciliation, verified payment-to-entitlement transitions, refunds and duplicate-event protection. Existing sandbox deliberately never activates a subscription. No live charges before approval.

## Deployment and incident checklist
1. Keep production on Supabase; migration copy must remain disabled.
2. Run main tests and the read-only public smoke check; inspect Render startup and error logs.
3. For an incident, consider maintenance mode and preserve new database writes. Do not blindly switch back to stale Render PostgreSQL.
4. Record evidence and owner approval for each release gate. Offer a limited beta rather than claiming unrestricted global readiness with open gates.

No secrets or customer data belong in this document or public workflow output.
