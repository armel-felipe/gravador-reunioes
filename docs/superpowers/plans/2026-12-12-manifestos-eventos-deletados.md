# Reconciliation of Deleted Events Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist `deleted` for terminal job events whose event directory is removed and keep them out of the dashboard.

**Architecture:** Reconcile confined job manifests while listing statuses, marking missing terminal events as deleted and persisting atomically. The dashboard filters deleted event states and omits jobs with no visible events; active jobs and existing event directories remain untouched.

**Tech Stack:** Python, FastAPI, pytest.

**Spec:** `docs/superpowers/specs/2026-12-12-manifestos-eventos-deletados-design.md`

## Global Constraints

- Reconcile only manifests inside `99_material/.processamento/jobs/`.
- Mark `events_state[event].status` as `deleted` only when the job/event is not active and `99_material/<evento>/` does not exist.
- Set the job status to `deleted` only when all its events are deleted.
- Preserve active jobs, existing event folders, event history, and all other artifacts.
- Do not remove manifests or modify notes/transcriptions.

## Review Focus

- A completed one-event job with a missing event folder becomes deleted and disappears from the panel.
- Active jobs with missing artifacts are not rewritten to deleted.
- A multi-event job with one removed folder hides only that event and retains the others.
- An existing event folder without audio is not treated as a deleted event (audio retention can remove audio alone).
- Invalid/out-of-root manifests are never rewritten.

---

### Task 1: Reconcile removed events and filter dashboard output

**Files:**
- Modify: `scripts/job_status.py`
- Modify: `server/dashboard.py`
- Modify: `scripts/test_processamento.py`
- Modify: `server/test_dashboard.py`
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`
- Test: `scripts/test_processamento.py`
- Test: `server/test_dashboard.py`

**Interfaces:**
- Consumes: `list_recent_job_statuses(project_root, command_runner, limit) -> {"jobs": list, "warnings": list}`.
- Produces: persisted event-level `deleted` status before returning status views; dashboard responses omit deleted events.

- [x] **Step 1: Add failing tests for manifest reconciliation**

Test a completed one-event manifest with a missing event directory (event and job status become `deleted` and JSON is persisted), an active job (unchanged), a multi-event job (only missing event is marked), and an existing event directory without audio (unchanged).

- [x] **Step 2: Run focused status tests and verify RED**

Run: `.venv/bin/python -m pytest scripts/test_processamento.py -k 'deleted or removido or missing_event' -v`

Expected: the new reconciliation tests fail because listing currently leaves manifests unchanged.

- [x] **Step 3: Implement confined, atomic reconciliation in `scripts/job_status.py`**

Reconcile terminal event states using the event directory's existence; persist through a path verified to remain under the confined jobs root. Set top-level status to `deleted` only when every event is deleted.

- [x] **Step 4: Add failing dashboard tests and verify RED**

Assert the API hides a completed deleted event, retains a surviving event in a multi-event job, and leaves active jobs visible.

Run: `.venv/bin/python -m pytest server/test_dashboard.py -k 'deletado or removido' -v`

Expected: the deleted event remains in the response until dashboard filtering is implemented.

- [x] **Step 5: Filter deleted events in the dashboard and update docs**

Remove deleted events and their per-event mappings from the response; omit a job if no events remain. Update the dashboard descriptions and record the change in the roadmap.

- [x] **Step 6: Run focused tests and the documented full suites**

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Run: `node --test extension/*.test.js server/dashboard/*.test.js`

Expected: all tests pass (with only any already-known skip/warning).

### Task 2: Reconcile the confirmed stale `teste_reinaldo` manifest

**Files:**
- Runtime data: `99_material/.processamento/jobs/274d92aa9f604d8898aac143caa3c742.json`

**Interfaces:**
- Consumes: status reconciliation from Task 1.
- Produces: event and job status recorded as `deleted`; event omitted from dashboard API results.

- [x] **Step 1: Trigger status reconciliation against the project data**

Run the normal recent-status listing from the project root after implementation.

- [x] **Step 2: Verify the persisted manifest and dashboard response**

Confirm `status == "deleted"` at both job and event level for the one-event manifest and that `/api/jobs` no longer returns `teste_reinaldo`.
