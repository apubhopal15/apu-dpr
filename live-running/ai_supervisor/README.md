# APU AI Master Supervisor — scaffold

This directory is a **design-stage scaffold**, not a live agent and not connected to production.

## Current scope
- Defines a permission gate for read-only monitoring, draft preparation, code/configuration changes, deployment, and external submissions.
- Defines typed action and audit-event records.
- Includes unit tests for the permission gate and read-only health probes.
- Exposes a read-only health snapshot through `GET /worktracker/api/ai-supervisor/health` (via the existing WorkTracker router) for the app health endpoint, PM2 process list, host memory/disk, and optional backup-marker freshness.

## Non-negotiable operating rules
1. Read-only monitoring and analysis may run automatically.
2. Drafts may be prepared automatically but must be reviewed before official submission.
3. Code, configuration, database schema, server, and deployment changes require explicit user approval.
4. No approval means no mutation. Silence is not approval.
5. Before an approved change: create a backup, record the target and rollback point, apply only the approved scope, test, verify, and rollback on failure.
6. Never invent site progress, quantities, measurements, signatures, approvals, or evidence.
7. Keep an audit trail for proposed, approved, rejected, applied, verified, and rolled-back actions.

## Not implemented yet
No scheduler, database-backed audit log, credentials, LLM, Google Drive integration, server connection, backup executor, deployment executor, or autonomous repair is included. The health endpoint is integrated on this feature branch only; it is not deployed or running on the production server. The scaffold must not be described as active production functionality.

## Run tests
From the repository root:
```bash
python -m unittest discover -s live-running/ai_supervisor/tests -v
```

## Next integration stages
See [AI Master Supervisor implementation plan](../../docs/AI_MASTER_SUPERVISOR_IMPLEMENTATION_PLAN.md).
