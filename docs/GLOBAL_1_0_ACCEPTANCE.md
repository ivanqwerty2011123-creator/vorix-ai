# VELTRIX 1.0 release acceptance — 2026-12-06

Status: public free beta, not production-ready for real customer personal data. Do not equate passing CI with completed legal review or recovery verification.

## Verified
- Release 74 deployed live (dep-dcaidr68bjmc73a8m7t0); main revision 68b9ac34ab11a03bcfdf16b01ee369dc15108202.
- CI runs 47631830484 and 47631830491 passed.
- Live smoke run 47631952084 passed: health, VK public enrollment flags, disabled mail, support and preview notice, navigation links, protected API routes.
- Supabase: 21 application tables, 21 RLS-enabled; security advisor returned no lints. This is not a full security audit.
- Free launch mode: no paid subscription or email registration. Technical request limits remain.
- Backup procedure and isolated fixture restore checks prepared. Production backup execution is not confirmed.

## Required before claiming general production readiness
- [ ] Verify actual new-account registration, existing-account sign-in and tenant isolation with authorized test accounts; user reports core flows working, provider end-to-end evidence not independently recorded.
- [ ] Verify permitted VK community enrollment, receipt, and explicit approved delivery; do not activate unrestricted personal-message automation.
- [ ] Verify actual AI provider behavior and quota under authorized usage.
- [ ] Install scheduled backups on private always-on host and independently controlled encrypted destination. Run first live backup and isolated restore; document checksum and timestamps. Do not use CI artifacts or a public repository for database contents.
- [ ] Confirm legal operator, support contact, authority to operate, applicable jurisdictions, data localization and transfer requirements, retention, privacy rights and account deletion procedure. Review legal drafts and implement versioned acceptance as appropriate. Do not represent the preview notice as approved terms.
- [ ] Establish human escalation channel and incident procedure; the current local support assistant is not a live help desk or generative AI.
- [ ] Plan secret rotation and old database retirement after a tested replacement backup. Old Render source retained; free expiration 2026-12-30. Do not rely on it as a current backup.
- [ ] Verify capacity and recovery objectives before making uptime/scale commitments.

## Owner decisions
Use free infrastructure until expressly authorized otherwise. No daily signup-count cap; keep security and resource protection. Legal drafts and recovery runbook: docs/LEGAL_DRAFTS_RU.md and docs/BACKUP_RUNBOOK.md. The operator must choose private backup destination and approve truthful legal identity and contact information.
