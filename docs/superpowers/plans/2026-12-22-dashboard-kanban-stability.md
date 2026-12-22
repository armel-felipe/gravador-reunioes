# Dashboard Kanban Stability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep one current card per event folder and preserve expanded job details across dashboard polls.

**Architecture:** Canonicalize jobs by event before applying period/status filters, choosing the event state with the newest `updated_at` and using the documented timestamp fallbacks/tie-breaker. Treat terminal event status as authoritative over stale `current_stage`. Keep the set of expanded disclosures keyed by event-folder name across DOM refreshes.

**Tech Stack:** FastAPI-served HTML/CSS, native JavaScript, Node `node:test`, pytest, Orca embedded browser.

**Spec:** `docs/superpowers/specs/2026-12-22-dashboard-kanban-stability-design.md`

## Global Constraints

- Preserve one card per event folder, using that event's most recently updated job state.
- Apply filters after selecting the canonical job for each event.
- Terminal event statuses take precedence over stale `current_stage` values.
- Keep **Detalhes do job** open across polling until the user closes it.
- Preserve the existing API, five lanes, polling interval, pending-event behavior and artifact links.
- Do not combine event state or artifacts from separate historical jobs.

## Review Focus

- **Several jobs reference one folder:** only the newest event state appears; older stages/statuses do not leak into the board.
- **Latest job is terminal but has stale `current_stage`:** terminal status determines the lane.
- **Status/date filters match only an older job:** do not show that historical state after canonicalization.
- **Event timestamps are absent/equal:** use job timestamps and the `created_at` tie-breaker deterministically.
- **Details are expanded during a poll:** expansion survives replacement; a user close remains closed on later polls.

---

### Task 1: Select one current job state per event

**Files:**
- Modify: `server/dashboard/dashboard_filters.js`
- Test: `server/dashboard/dashboard_filters.test.js`
- Modify: `server/dashboard/dashboard.js`
- Test: `server/dashboard/dashboard.test.js`

**Interfaces:**
- Consumes: raw `jobs` from `/api/jobs`, with per-event `events_state[event].updated_at` and job timestamp fallbacks.
- Produces: a latest-job-per-event projection that `filterJobs()` receives before applying date/status filters; terminal event statuses are returned by `eventFilterStatus()` even when `current_stage` is stale.

- [x] **Step 1: Write failing regression tests**

Added `renderiza uma pasta uma vez com o estado do job atualizado mais recentemente` to cover three historical jobs for one event and ensure a `failed` filter does not resurrect an older attempt; `usa timestamps do job quando updated_at do evento falta ou empata` covers both job-created tie-break and missing event timestamp fallback. Added `status terminal prevalece sobre uma etapa antiga do evento` for `failed` plus stale `revisar_falantes`.

- [x] **Step 2: Run the tests and confirm the expected failures**

Run: `node --test --test-name-pattern='renderiza uma pasta|timestamps do job|status terminal' server/dashboard/dashboard.test.js server/dashboard/dashboard_filters.test.js`

Result: three regressions fail against the current implementation: duplicate/noncanonical lanes, missing timestamp selection, and stale stage taking precedence.

- [x] **Step 3: Implement canonical event selection**

Add `latestJobsByEvent(jobs)` to `dashboard_filters.js`. Compare event `updated_at`; fall back to job `updated_at` then `created_at`, and break equal timestamps by job `created_at`. Restrict each returned job view to the one event. In `dashboard.js`, run this projection before `filterJobs()`. Make `eventFilterStatus()` return terminal event status before consulting `current_stage`.

- [x] **Step 4: Verify event selection and terminal status tests**

Run: `node --test --test-name-pattern='renderiza uma pasta|timestamps do job|status terminal|mantém detalhes abertos' server/dashboard/dashboard.test.js server/dashboard/dashboard_filters.test.js`

Result: all four focused regressions pass.

### Task 2: Keep expanded job details open through polling

**Files:**
- Modify: `server/dashboard/dashboard.js`
- Test: `server/dashboard/dashboard.test.js`

**Interfaces:**
- Consumes: each card's stable event-folder name and native `<details>` toggle events.
- Produces: disclosure state keyed by event name, restored whenever the board replaces cards.

- [x] **Step 1: Write a failing polling regression test**

Added `mantém detalhes abertos entre polls até o usuário fechá-los`; it opens a disclosure, refreshes, verifies it remains open, closes it, refreshes again and verifies it remains closed.

- [x] **Step 2: Run the test and confirm the expected failure**

Run: `node --test --test-name-pattern='mantém detalhes abertos' server/dashboard/dashboard.test.js`

Result: the first assertion fails because the new `<details>` node defaults to closed after polling replaces the card.

- [x] **Step 3: Preserve disclosure state**

Track open event names in a `Set`. Restore `details.open` during card rendering and update the set from each disclosure's `toggle` event.

- [x] **Step 4: Verify disclosure behavior**

Run: `node --test --test-name-pattern='mantém detalhes abertos' server/dashboard/dashboard.test.js`

Result: the disclosure stays open through refresh and stays closed after a user close.

### Task 3: Document and validate the correction

**Files:**
- Modify: `server/dashboard/index.html`
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`

**Interfaces:**
- Consumes: the canonical-card/filter behavior and persistent disclosure behavior from Tasks 1–2.
- Produces: cache-busted dashboard assets and documentation/history consistent with one current card per folder.

- [x] **Step 1: Update asset versions and documentation**

Advance the dashboard asset version to `20261222-3`. Document the single-current-card rule and persistent **Detalhes do job** in README/map; register R-028 in Roadmap with real validation results.

- [x] **Step 2: Run complete test suites**

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Result: 214 passed, 1 skipped, with the existing Starlette deprecation warning.

Run: `node --test extension/*.test.js server/dashboard/*.test.js`

Result: 85 passed.

- [x] **Step 3: Verify in Orca**

At `http://127.0.0.1:8765/painel`, the 04/12 `Checkpoint Raltton` appeared once under **Concluído**, with job `3aaf9b32d9fe4382a2fd8f582c2d80d9` updated at 13:47 on 08/12. **Detalhes do job** stayed open after refresh and stayed closed after an explicit close plus refresh. The **Falhou** filter did not bring back the historical failed attempt; links to transcription and notes remained available.
