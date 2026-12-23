# Dashboard Artifact Opening and Audio Retention Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Open transcript and note files in the macOS default app and add a manual, configurable, safely tracked audio-retention action to the dashboard.

**Architecture:** Reuse `scripts/limpar.py` for manual and scheduled cleanup, extending it to report eligibility and persist a separate audio-retention state without changing processing status. Add safe local API routes for opening validated artifacts and running cleanup, then expose them through accessible dashboard controls and visible event state.

**Tech Stack:** Python 3.12, FastAPI, pytest, native HTML/CSS/JavaScript, Node.js `node:test`, macOS `/usr/bin/open`.

**Spec:** `docs/superpowers/specs/2026-12-23-dashboard-open-artifacts-and-audio-retention-design.md`

## Global Constraints

- Open only validated transcription/note artifacts under the configured material root, using `/usr/bin/open` with an argument array and no shell.
- Determine age from the modification time of the event's most recently modified WAV, as the existing cleaner does.
- Delete an event's `audio/` only when the WAV is older than the requested positive integer day limit and both final `alinhar` and `notas` outputs pass `validate_stage_output`.
- Preserve active jobs, transcriptions, notes, and all files outside the event's `audio/` directory.
- Keep `events_state[event].status` and the job status unchanged; store audio-removal metadata separately and retain removed-audio events in the dashboard.
- The configured retention value is a default for the current run only; reject invalid day values without deleting files.
- Keep the existing project validation commands and update `README.md`, `mapa.md`, and `ROADMAP.md`.

## Review Focus

- **Audio younger than the threshold, missing/invalid diarized transcript or notes, and active jobs:** assert no audio is removed and a reason is returned.
- **Malformed, zero, negative, Boolean, or excessive `days` payloads:** assert the API rejects them and leaves material unchanged.
- **Symlinked event/audio/artifact paths or artifacts outside material:** assert no external file is opened, read, or removed.
- **Repeated clicks/polling during cleanup:** assert the UI prevents duplicate submissions and preserves the user's edited day value.
- **Events whose audio was removed but notes remain:** assert the completed processing status is preserved, the retention state is visible, and artifact opening still works.

---

### Task 1: Shared retention eligibility, reporting, and persisted state

**Files:**
- Modify: `scripts/limpar.py`
- Test: `scripts/test_limpar.py`
- Reference: `scripts/processamento.py` (`validate_stage_output`, `event_state_path`, `_atomic_write_json`, `jobs_root`)

**Interfaces:**
- Preserve `limpar_audios_antigos(material_dir: str, dias: int) -> list[str]` for existing callers.
- Add `executar_limpeza_audios(material_dir: str, dias: int, *, project_root: Path) -> dict` returning `removed_files`, `removed_events`, and `ignored_events` (each ignored entry has `event` and `reason`).
- For each successfully removed event, persist `audio_retention = {"status": "removed", "removed_at": <ISO timestamp>, "days": <int>}` in the event state and every matching terminal job manifest's `events_state[event]`; do not change processing/job statuses.

- [x] **Step 1: Write failing cleanup tests**

  Add tests that assert:
  - an event older than `dias` is removed only when both final aligned transcript and notes are non-empty/valid;
  - missing or empty transcript/notes, a newer WAV, a running/queued/review job, and symlinked event/audio paths preserve audio and return an ignore reason;
  - removal leaves transcript, notes, speaker-review previews, and other files outside `audio/` untouched, reports the event and deleted files, and persists `audio_retention` while preserving `status == "completed"`;
  - the default existing `limpar_audios_antigos` callers still receive the deleted-path list;
  - `main()` uses the configured `limpeza.dias_retencao_audio` value rather than an assumed fixed default.

- [x] **Step 2: Run the focused tests and confirm the new cases fail**

  Run: `.venv/bin/python -m pytest scripts/test_limpar.py -v`

  Expected: new tests fail because the report, transcript validation, active-job guard, and retention metadata are not implemented.

- [x] **Step 3: Implement the shared cleaner**

  In `scripts/limpar.py`, add the report-returning function and keep `limpar_audios_antigos` as a compatibility wrapper. Use the existing newest-WAV `mtime` threshold and `validate_stage_output("alinhar", ...)` / `validate_stage_output("notas", ...)`; skip active jobs. Persist retention metadata atomically in event state and matching terminal manifests. Do not remove speaker-review previews or any other files outside `audio/`. Update `main()` to use the shared implementation and retain its existing CLI summary.

- [x] **Step 4: Run focused tests**

  Run: `.venv/bin/python -m pytest scripts/test_limpar.py -v`

  Expected: all cleanup tests pass, including existing safety and retention tests.

---

### Task 2: Safe server routes for app opening and manual cleanup

**Files:**
- Modify: `server/dashboard.py`
- Test: `server/test_dashboard.py`

**Interfaces:**
- Extend `GET /api/jobs` with `audio_retention_days`, read from `config.yaml` under the supplied `project_root`.
- Add `POST /api/jobs/{job_id}/events/{event}/artifacts/{artifact}/open`; accept only the existing artifact allowlist, validate job membership and path with existing helpers, invoke `/usr/bin/open <path>` without a shell, and return `202` after launch.
- Add `POST /api/audio/retention` with JSON body `{"days": <integer>}`; accept integers 1–9999 only (reject booleans and coercible strings), call `executar_limpeza_audios` in the thread pool, and return the report. Serialize manual cleanup requests so concurrent calls cannot delete/report the same batch twice.
- Keep a job event visible when audio is absent, notes are valid, and its persisted `audio_retention.status` is `removed`.

- [x] **Step 1: Write failing API tests**

  Test configured default exposure; successful launch command arguments for both artifacts; invalid job/event/artifact and symlink rejection; invalid day values without file changes; valid cleanup report; retention-marked archived-event visibility; and concurrent/manual cleanup serialization.

- [x] **Step 2: Run the focused tests and confirm they fail**

  Run: `.venv/bin/python -m pytest server/test_dashboard.py -k 'open or retention' -v`

  Expected: new route and response assertions fail.

- [x] **Step 3: Implement the routes**

  Use the existing confined artifact and job helpers. Launch `/usr/bin/open` with `subprocess.Popen` and an argument list. Read config relative to `project_root`; validate the request before dispatching cleanup to `run_in_threadpool`.

- [x] **Step 4: Run dashboard API tests**

  Run: `.venv/bin/python -m pytest server/test_dashboard.py -v`

  Expected: all API tests pass, including existing artifact path-security and archive-visibility cases.

---

### Task 3: Dashboard controls, feedback, and visible retention state

**Files:**
- Modify: `server/dashboard/index.html`
- Modify: `server/dashboard/dashboard.js`
- Modify: `server/dashboard/dashboard.css`
- Test: `server/dashboard/dashboard.test.js`

**Interfaces:**
- Keep the labels **Abrir transcrição** and **Abrir notas**, but render them as accessible action buttons that POST to their corresponding `/open` routes.
- Add a numeric day input and **Remover áudios elegíveis** action beside **Atualizar**. Initialize the field from `audio_retention_days` once; polling must not overwrite a user's edit.
- Show an accessible status/error message for cleanup progress and report; confirm the deletion before submitting and disable the action while it is in flight.
- Render **Áudio removido** on cards with `events_state[event].audio_retention.status === "removed"` and keep these events visible when audio is absent but notes remain.

- [x] **Step 1: Write failing Node tests**

  Add tests for artifact buttons posting to the correct routes; retention input default and edit preservation; confirmation/cancel behavior; successful report and error feedback; disabled-in-flight behavior; and a completed event with removed audio remaining visible with its retention label.

- [x] **Step 2: Run the focused Node tests and confirm they fail**

  Run: `node --test server/dashboard/dashboard.test.js`

  Expected: new control, action, and visible-state assertions fail.

- [x] **Step 3: Implement the dashboard UI**

  Add the controls and accessible live feedback, POST from the artifact buttons, and submit manual cleanup only after confirmation. Preserve existing polling, card expansion, filters, and user-entered days; refresh the board after a successful cleanup.

- [x] **Step 4: Run the dashboard Node tests**

  Run: `node --test server/dashboard/dashboard.test.js`

  Expected: all dashboard rendering and interaction tests pass.

---

### Task 4: Document the behavior and run project validation

**Files:**
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`
- Modify: `.opencode/skills/limpar-material/SKILL.md`
- Test: documented Python and Node suites

- [x] **Step 1: Document the new panel behavior**

  Update the README's panel/retention usage and the map's dashboard/API/cleaner inventory, correcting hardcoded retention values that disagree with the current `config.yaml` (currently `5`). Update the canonical `limpar-material` skill so its trigger and cleaning criteria are accurate. Add completed roadmap entry `R-032` with date, reason, implementation, and validation results. Keep the config authoritative; do not change `config.yaml` or rewrite historical roadmap values.

- [x] **Step 2: Run the full documented test commands**

  Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

  Expected: all Python tests pass, with only previously documented baseline failures/warnings if still present.

  Run: `node --test extension/*.test.js server/dashboard/*.test.js`

  Expected: all Node tests pass.

- [x] **Step 3: Check documentation consistency and inspect the final diff**

  Confirm the same opening behavior, retention criteria, status semantics, and test results are described in `README.md`, `mapa.md`, `ROADMAP.md`, and the design spec. Inspect `git diff --check` and the final diff; do not alter unrelated material or `99_material/`.
