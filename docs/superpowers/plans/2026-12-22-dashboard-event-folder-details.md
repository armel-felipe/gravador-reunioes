# Dashboard Event Folder Details Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show the exact event-folder name in **Detalhes do job** on every card, including pending events that do not have a job.

**Architecture:** Add the literal `eventName` as the first entry in the card's existing metadata list. This ensures the existing disclosure is rendered for cards both with and without job metadata; its current open-state persistence remains keyed by the same event name.

**Tech Stack:** Native dashboard JavaScript, Node `node:test`, pytest, Orca embedded browser.

**Spec:** `docs/superpowers/specs/2026-12-22-dashboard-event-folder-details-design.md`

## Global Constraints

- Every card shows **Pasta do evento** with the exact `eventName`, preserving underscores, capitalization and suffix.
- Pending cards without jobs still include the details disclosure and folder name.
- Job ID, update time and completed stages remain conditional on their existing data.
- Preserve the five lanes, filters, pending behavior, artifact links and disclosure state across polls.
- Do not change API shape or processing commands.

## Review Focus

- **Pending event without a job:** its details disclosure still renders and contains the exact folder name.
- **Event name with underscores, mixed case or suffix:** display is literal, not the formatted card title.
- **Card with a job:** folder name is added without losing existing ID, update time, stages or artifact links.
- **Empty metadata besides the folder name:** the folder entry alone is sufficient to render details.
- **Polling while details are open:** existing open-state persistence remains intact.

---

### Task 1: Show the exact folder name in event details

**Files:**
- Modify: `server/dashboard/dashboard.js`
- Test: `server/dashboard/dashboard.test.js`
- Modify: `server/dashboard/index.html`
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`

**Interfaces:**
- Consumes: `renderEventCard(job, eventName, status)`, where `eventName` is the literal event-folder name and `job` may be `null`.
- Produces: one details entry `["Pasta do evento", eventName]` for every event card; existing optional job metadata remains unchanged.

- [x] **Step 1: Write a failing regression test**

Add `exibe nome literal da pasta nos detalhes com e sem job`. Render one job-backed event and one `pending_events` entry with names containing underscores/mixed case. Assert each has a `<details>` disclosure and its details text includes **Pasta do evento** and the exact raw name. Also assert the job-backed event retains its job ID.

- [x] **Step 2: Run the focused test and confirm failure**

Run: `node --test --test-name-pattern='nome literal da pasta' server/dashboard/dashboard.test.js`

Result: FAIL as expected; the assertion reported `[false, false]` for exact folder details on the job-backed and pending cards.

- [x] **Step 3: Implement the metadata entry**

Initialize the metadata list in `renderEventCard()` with `["Pasta do evento", eventName]` before adding the existing optional job fields. Keep the current disclosure rendering and `expandedDetails` state logic.

- [x] **Step 4: Verify the focused test**

Run: `node --test --test-name-pattern='nome literal da pasta' server/dashboard/dashboard.test.js`

Result: PASS for both job-backed and jobless cards.

- [x] **Step 5: Update product documentation and cache version**

Document that **Detalhes do job** includes the literal folder name even for pending events without a job. Advance dashboard asset URLs to `20261222-4` and add R-029 to `ROADMAP.md`.

- [x] **Step 6: Run the full suites**

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Result: 214 passed, 1 skipped, with the existing Starlette deprecation warning.

Run: `node --test extension/*.test.js server/dashboard/*.test.js`

Result: 86 passed.

- [x] **Step 7: Verify in Orca**

At `http://127.0.0.1:8765/painel`, the pending event displayed `2026_12_14_19_07_aula_de_ingles` in its disclosure. The job-backed `Checkpoint Raltton` displayed `2026_12_04_13_15_Checkpoint_Raltton`; its ID, update time, completed stages, and artifact links remained present.
