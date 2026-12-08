# APU AI Master Supervisor — implementation plan

**Status:** Proposed scaffold only  
**Branch:** `feature/apu-ai-master-supervisor`  
**Production status:** Not installed, not deployed, and not connected to the live APU Site App.

## 1. Objective

Provide one controlled supervisory layer for the APU MEP workflow. It should collect permitted project information, identify exceptions, prepare review-ready drafts, and request approval before any consequential action.

## 2. Operating model

| Activity | Default permission |
|---|---|
| Read-only health checks and monitoring | Automatic |
| Read-only DPR/BOQ/PVSA analysis | Automatic |
| Prepare DPR, email, report or correction draft | Automatic; draft only |
| Recommend a code/configuration correction | Automatic; proposal only |
| Modify code, configuration or database | Explicit approval required |
| Restart server or deploy a release | Explicit approval required |
| Send official DPR/email/claim or other submission | Explicit approval required |
| Delete or overwrite project records | Explicit approval required; backup and recovery plan required |

Approval must be specific to the proposed change, its scope, and its risk. Approval to create this branch does not authorize merging, production deployment, server access, data changes, or official submissions.

## 3. Proposed modules

1. **Supervisor / policy gate** — classifies actions and enforces approval boundaries.
2. **Health monitor** — checks app/API availability, PM2 process status, disk, memory, scheduled jobs and backup status. Monitoring is read-only.
3. **DPR agent** — compiles available daily entries, identifies missing fields and prepares a draft for review.
4. **BOQ and PVSA agent** — maps progress to a stable identity such as BOQ key + building + item reference; flags ambiguous mappings and quantity overruns rather than silently merging them.
5. **JMR / measurement assistant** — prepares measurement sheets from supplied records and flags missing joint verification. It must not invent measurements, evidence or signatures.
6. **Drawing / QTO assistant** — extracts candidate quantities and references from uploaded drawings, with confidence and source references; human verification remains mandatory.
7. **Procurement and material tracker** — compares approved BOQ, material requests, receipts and pending quantities where source data exists.
8. **Approval and audit service** — records proposed, approved, rejected, applied, verified and rolled-back actions.
9. **Backup / recovery service** — stores encrypted, off-server backups and verifies restore points before approved changes.

## 4. Required data sources

Integration must be read-only initially and use the actual project source of truth:
- Existing APU Site App API and database.
- DPR and manpower records.
- Approved BOQ and BOQ master sheets.
- PVSA history and planning records.
- Approved drawings, revisions and specifications.
- Material requests, purchase orders, delivery and inspection records.
- Existing health-check and process-monitoring endpoints.

No source connection or credential is included in this scaffold. Do not put API keys, SSH keys, passwords or personal data in Git.

## 5. Critical data-integrity controls

- Do not aggregate by BOQ number alone where the number is reused across buildings or disciplines.
- Prefer a verified stable BOQ key. If mapping is ambiguous, mark it for review; do not select the first candidate.
- Preserve source values and provenance for planned, achieved and cumulative quantities.
- Flag quantity overruns; never cap or silently alter actual quantities.
- Distinguish planned work from physically completed work.
- Every extracted drawing quantity must retain drawing name, revision, page/view and traceable reference.
- JMR and claim values require actual site records and applicable joint verification.

## 6. Safe change lifecycle

For each approved mutation:
1. Capture the exact request and approval, including files, scope and environment.
2. Check repository state and current production version.
3. Create and verify a backup/restore point.
4. Prepare a minimal change on a separate branch.
5. Run unit, integration, security and regression checks.
6. Present the diff, test evidence, risk and rollback plan.
7. Deploy only after separate explicit deployment approval.
8. Verify health and business-critical workflows.
9. Roll back if validation fails; preserve logs and report the result.

A GitHub branch or pull request is not a production deployment.

## 7. Phased delivery

| Phase | Deliverable | Acceptance condition |
|---|---|---|
| 0 | Policy gate, audit model, tests | Approval boundary tests pass |
| 1 | Read-only health monitor | Accurate status; no writes |
| 2 | DPR and manpower analysis | Draft matches source records; missing data flagged |
| 3 | BOQ/PVSA reconciliation | Stable item identity; ambiguous mappings quarantined |
| 4 | Drawing/QTO and JMR assistance | Traceable source references; human verification |
| 5 | Backup and recovery | Restore test demonstrated |
| 6 | Approval workflow | User can review, correct, approve or reject each action |
| 7 | Controlled execution | Only specifically approved actions execute; verified rollback |

## 8. Current implementation in this branch

The current branch adds:
- Dependency-free action and audit data models.
- A policy evaluator that allows read-only/draft actions and blocks mutating/external actions without explicit approval.
- Unit tests for those permission boundaries.

It does **not** yet implement the modules listed above, connect to any project database, invoke an AI model, execute actions, create backups, or communicate with the production server.

## 9. Review and deployment boundary

This branch is separate from `main`. It must be reviewed and tested before any pull request is considered for merge. No merge or production deployment is authorized by creating this branch.


## Read-only DPR / manpower / PVSA snapshot

The feature branch exposes `GET /api/ai-supervisor/site-snapshot?date=YYYY-MM-DD`.
It combines the selected date's saved DPR work, planning, material received/required and remarks with the existing manpower fallback and PVSA report. It also flags unresolved/ambiguous BOQ mappings and cumulative achieved quantities above the mapped master BOQ quantity.

The endpoint and alert builder are read-only: they do not save records, carry planning forward, send messages, upload files, or change BOQ mappings. An alert is a verification prompt, not an automatic correction or engineering approval. Missing source records remain empty rather than being inferred.
