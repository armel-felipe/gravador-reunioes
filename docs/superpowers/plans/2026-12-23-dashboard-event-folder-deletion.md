# Dashboard Event Folder Deletion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add a per-card, typed-confirmation action that permanently deletes an inactive event folder and removes it from the dashboard and current CLI status listings without erasing job history or sibling events.

**Architecture:** Put filesystem deletion and concurrency checks in a small shared service. Coordinate deletion, job submission, capture sessions, and retention with shared locks, then reuse deleted-event reconciliation while filtering tombstoned events from current list views. Restrict the service to actual dashboard events and keep the card dialog accessible with an exact `EXCLUIR` confirmation word.

**Tech Stack:** Python 3.12, FastAPI, filesystem locks, pytest, native HTML/CSS/JavaScript, Node.js `node:test`.

**Spec:** `docs/superpowers/specs/2026-12-23-dashboard-event-folder-deletion-design.md`

## Global Constraints

- Delete only an event directory under the configured material root; do not accept arbitrary project paths.
- Preserve the job manifest/history and every sibling event in a multi-event job.
- Reject deletion while a job/event is `queued`, `running`, or `awaiting_speaker_review`, or while a WebSocket capture holds the event lock.
- Require the exact confirmation word `EXCLUIR` at the server boundary as well as in the UI.
- Reject symlinked event/material/control paths, the global control directory, and directories that are not current event cards.
- Coordinate retention with deletion and revalidate under locks so cleanup cannot recreate deleted event state.
- Disable the trash control when either the event or its job is queued, running, or awaiting speaker review; announce the literal event name to assistive technology.
- Current list views omit deleted events; direct lookup by job ID can retain the deleted tombstone for audit.
- Update `README.md`, `mapa.md`, and `ROADMAP.md`; do not restart the live capture server while recording may be active.

## Review Focus

- **Concurrent start/delete:** a job created before deletion but launched after it must not start against the removed folder. Test in Task 1.
- **Multi-event job:** deleting one event must preserve sibling events, their status, and the persisted historical manifest. Test in Task 1.
- **Malformed confirmation:** missing, wrong-case, non-string, or whitespace-padded confirmation must leave the directory untouched. Test in Task 1.
- **Path aliases:** symlinked event folders, material roots, and invalid event names must not remove data outside the configured root. Test in Task 1.
- **Non-event targets:** reserved control and arbitrary material directories must remain untouched when submitted to the deletion API. Test in Task 5.
- **Capture lifetime:** deletion during a WebSocket recording must fail without waiting or mutating its files; start/delete races use the submission lock. Test in Task 5.
- **Retention/delete interleaving:** retention must neither recreate deleted folders nor overwrite a tombstone after deletion. Test in Task 5.
- **Mixed batch state:** a completed event in an active/review job must have a disabled trash control. Test in Task 6.
- **Resume after deletion/retention:** a failed sibling must remain resumable when another event is tombstoned or a completed sibling had its audio removed; if nothing remains runnable, do not submit a worker. Verified in the final-review fix pass.
- **UI races/cancel:** cancel, repeated clicks, or polling during an open confirmation must not submit deletion or target another card. Test in Task 3.

---

### Task 1: Safe deletion service and job-control reconciliation

**Files:**
- Create: `scripts/event_deletion.py`
- Modify: `scripts/processamento.py`
- Modify: `scripts/job_status.py`
- Test: `scripts/test_event_deletion.py`
- Test: `scripts/test_processamento.py`

**Interfaces:**
- Add `delete_event_folder(project_root: Path, event: str, confirmation: str) -> dict` in `scripts/event_deletion.py`; success returns `{"event": event, "status": "deleted"}`.
- Add a shared `submission_lock(project_root: Path)` context manager in `scripts/processamento.py`, and make `launch_job()` use it.
- `list_recent_job_statuses(..., limit=...)` omits tombstoned events from its returned current-list projection; underlying manifests remain available to direct job-ID lookup.

- [x] **Step 1: Write failing service and race tests**

  Add tests for exact confirmation; deleting a pending event folder; deleting one event from a multi-event job while preserving its sibling and manifest history; blocking queued/running/review jobs; rejecting symlinked and out-of-root paths; and rejecting a queued job whose audio disappeared between job creation and launch (no worker submission; manifest is rejected with a clear error).

- [x] **Step 2: Run focused tests and confirm failure**

  Run: `.venv/bin/python -m pytest scripts/test_event_deletion.py scripts/test_processamento.py -k 'delete_event or deleted_event or launch_rejects_missing_event' -v`

  Expected: the deletion interface and race protections are absent; the new cases fail without deleting fixtures.

- [x] **Step 3: Implement the deletion service and shared submission guard**

  Confine and validate the event path, require exact `EXCLUIR`, serialize against job submission, acquire the event worker lock, reject active manifests, then remove only that event directory. Revalidate event folders/audio immediately before job launch to close the create-before-delete/launch-after-delete race. Reuse deleted-event reconciliation for manifests.

- [x] **Step 4: Run the focused Python tests**

  Run: `.venv/bin/python -m pytest scripts/test_event_deletion.py scripts/test_processamento.py -k 'delete_event or deleted_event or launch_rejects_missing_event' -v`

  Expected: all focused deletion, locking, tombstone, and multi-event cases pass.

- [x] **Step 5: Run the complete affected Python tests**

  Run: `.venv/bin/python -m pytest scripts/test_event_deletion.py scripts/test_processamento.py -v`

  Expected: all affected tests pass.

---

### Task 2: API endpoint and current-list cleanup

**Files:**
- Modify: `server/dashboard.py`
- Modify: `scripts/job_status.py`
- Test: `server/test_dashboard.py`
- Test: `scripts/test_event_deletion.py`

**Interfaces:**
- **Consumes:** `delete_event_folder(project_root: Path, event: str, confirmation: str) -> dict` from Task 1.
- Add `POST /api/events/{event}/delete` with JSON `{"confirmation": "EXCLUIR"}`; invalid confirmation returns 422, missing event returns 404, and active/review state returns 409.
- On success, reconcile persisted tombstones before returning the deletion report.
- Default dashboard and CLI lists omit deleted event cards; explicit `status --job-id` may still show the tombstone for audit.

- [x] **Step 1: Write failing API and list-projection tests**

  Test success, exact confirmation enforcement without disk changes, active/review rejection, missing/invalid event rejection, symlink rejection, immediate multi-event reconciliation, and omission from dashboard/CLI list views while direct job-ID history remains readable.

- [x] **Step 2: Run focused tests and confirm failure**

  Run: `.venv/bin/python -m pytest server/test_dashboard.py scripts/test_event_deletion.py -k 'delete_event or deleted_event_list' -v`

  Expected: deletion route and list-projection assertions fail because the route/projection do not exist.

- [x] **Step 3: Implement the route and projections**

  Run the shared service in FastAPI's thread pool, translate service errors to the specified HTTP status, reconcile terminal manifests after deletion, and keep per-event filtering from changing sibling job state.

- [x] **Step 4: Run dashboard and deletion API tests**

  Run: `.venv/bin/python -m pytest server/test_dashboard.py scripts/test_event_deletion.py -v`

  Expected: all dashboard API and deletion tests pass.

---

### Task 3: Card trash action and typed confirmation dialog

**Files:**
- Modify: `server/dashboard/dashboard.js`
- Modify: `server/dashboard/dashboard.css`
- Modify: `server/dashboard/index.html`
- Test: `server/dashboard/dashboard.test.js`

**Interfaces:**
- **Consumes:** `POST /api/events/{event}/delete` from Task 2 and the event status projection from Task 1.
- Render an icon-only trash button in the bottom-right of every event card, with an accessible event-specific name; keep it visible but disabled for queued, running, or speaker-review events.
- Use an accessible `<dialog>` that shows the literal event folder, explains that all its contents will be permanently removed, and enables confirmation only when the exact text is `EXCLUIR`.
- Submit `POST /api/events/{event}/delete`; cancel makes no request; success announces removal and refreshes the board; errors leave the card and show an alert.

- [x] **Step 1: Write failing UI tests**

  Cover trash controls on pending, completed, failed, and active cards; disabled active/review controls; dialog copy and exact-word validation; cancellation; successful request/refresh; and failed request feedback.

- [x] **Step 2: Run dashboard tests and confirm failure**

  Run: `node --test server/dashboard/dashboard.test.js`

  Expected: new trash/dialog assertions fail because the UI is not implemented.

- [x] **Step 3: Implement the card action and dialog**

  Keep the incumbent visual language. Add a small outlined icon with restrained danger hover/focus treatment, place it at the card's lower-right edge, and preserve card rendering and polling behavior while confirmation is open.

- [x] **Step 4: Run dashboard Node tests**

  Run: `node --test server/dashboard/dashboard.test.js`

  Expected: all dashboard interaction tests pass.

---

### Task 4: Documentation, full validation, and runtime note

**Files:**
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`
- Test: documented Python and Node suites

- [x] **Step 1: Document the behavior**

  Document permanent event-folder deletion, the `EXCLUIR` confirmation, active/review restrictions, manifest/history preservation, and the distinction between current list views and direct job-ID history. Add a completed roadmap entry with date and validation results.

- [x] **Step 2: Run documented full suites**

  Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

  Expected: all new/affected tests pass; report any known pre-existing failures in the modified `config.yaml` LLM-profile tests accurately.

  Run: `node --test extension/*.test.js server/dashboard/*.test.js`

  Expected: all Node tests pass.

- [x] **Step 3: Inspect consistency and diff**

  Run `git diff --check`; verify docs against the spec and inspect the diff. Do not touch `.env`, `99_material/`, `output/pdf/`, `tmp/`, or unrelated user changes. Leave the current server process untouched unless capture is confirmed idle and a restart is explicitly approved.

---

### Task 5: Restrict targets and serialize capture, deletion, and retention

**Files:**
- Modify: `scripts/event_deletion.py`
- Modify: `scripts/processamento.py`
- Modify: `scripts/limpar.py`
- Modify: `server/main.py`
- Test: `scripts/test_event_deletion.py`
- Test: `scripts/test_limpar.py`
- Test: `server/test_dashboard.py`
- Test: `server/test_audio_store.py`

**Interfaces:**
- Keep `delete_event_folder(project_root: Path, event: str, confirmation: str) -> dict`.
- The service accepts only event names present in current job event projections or pending-event discovery; reject reserved control names including `.processamento`.
- Capture and deletion use lock order `submission_lock(project_root)` then `event_lock(project_root, event)`. Capture retains the event lock through WebSocket end/disconnect; deletion acquires it nonblocking.
- Retention with `project_root` uses the same submission and event locks for eligibility checks, audio removal, and state/manifest persistence; active or deleted events are skipped without writes.

- [x] **Step 1: Add failing backend regression tests**

  Add tests proving `.processamento` and an arbitrary sibling directory cannot be deleted; capture-held event lock causes deletion rejection and preserves audio; cleanup racing deletion cannot recreate the event/state or overwrite a tombstone; and job launch, capture start, and deletion use the same lock order.

- [x] **Step 2: Run the targeted tests and confirm failure**

  Run: `.venv/bin/python -m pytest scripts/test_event_deletion.py scripts/test_limpar.py server/test_dashboard.py server/test_audio_store.py -v`

  Expected: each new regression assertion fails against the current implementation without damaging fixtures.

- [x] **Step 3: Implement backend target and lock protections**

  Reject reserved/non-card targets in the service; acquire and retain the per-event lock for the capture lifetime while coordinating session creation under the submission lock; serialize retention mutation and persistence with deletion, revalidate under lock, and skip missing/deleted targets.

- [x] **Step 4: Run focused backend tests**

  Run: `.venv/bin/python -m pytest scripts/test_event_deletion.py scripts/test_limpar.py scripts/test_processamento.py server/test_dashboard.py server/test_audio_store.py -v`

  Expected: all target-confinement, capture-lock, and retention-race regression tests pass.

---

### Task 6: Correct mixed-job UI state and dialog announcement

**Files:**
- Modify: `server/dashboard/dashboard.js`
- Modify: `server/dashboard/index.html`
- Test: `server/dashboard/dashboard.test.js`

**Interfaces:**
- Card deletion is blocked when either the event status or parent job status is `queued`, `running`, or `awaiting_speaker_review`.
- The dialog’s accessible description includes the literal event folder name and the permanent-deletion explanation.

- [x] **Step 1: Add failing UI regression tests**

  Add a mixed-status batch fixture where one event is completed but the parent job is running/review and assert its trash control is disabled; assert the dialog accessibility description includes the literal folder name.

- [x] **Step 2: Run the dashboard tests and confirm failure**

  Run: `node --test server/dashboard/dashboard.test.js`

  Expected: the mixed-batch disabled-state and literal-name accessibility assertions fail.

- [x] **Step 3: Implement the event/job status and accessible description fixes**

  Use the existing active/review status set for both levels. Add a stable folder-name ID and reference it from the dialog’s `aria-describedby` without changing visible copy.

- [x] **Step 4: Run the dashboard Node tests**

  Run: `node --test server/dashboard/dashboard.test.js`

  Expected: all dashboard tests pass.

---

### Task 7: Update review-fix documentation and validate

**Files:**
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`
- Test: documented Python and Node suites

- [x] **Step 1: Document the added safety behavior**

  Document current-card target validation, job/event UI lock state, capture lifetime lock, retention coordination, and the accessible dialog announcement. Update the R-033 validation figures after the final run.

- [x] **Step 2: Run affected suites**

  Run: `.venv/bin/python -m pytest scripts/test_event_deletion.py scripts/test_limpar.py scripts/test_processamento.py server/test_dashboard.py server/test_audio_store.py -v`

  Expected: all affected tests pass.

- [x] **Step 3: Run full documented suites and inspect the final state**

  Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

  Run: `node --test extension/*.test.js server/dashboard/*.test.js`

  Run: `git diff --check`

  Expected: new/affected tests and Node tests pass; report only the two known pre-existing config-profile failures if they remain. Confirm no `99_material/`, `.env`, `output/pdf/`, `tmp/`, or unrelated user work was changed; do not restart the live capture server.

---

### Task 8: Anchor lock acquisition to verified directory descriptors

**Files:**
- Modify: `scripts/processamento.py`
- Modify: `scripts/event_deletion.py`
- Test: `scripts/test_processamento.py`
- Test: `scripts/test_event_deletion.py`
- Modify: `docs/superpowers/specs/2026-12-23-dashboard-event-folder-deletion-design.md`
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`

**Interfaces:**
- `submission_lock(project_root)` and `event_lock(project_root, event)` continue to be context managers and yield a guard exposing `assert_current()`.
- Guard validation compares each opened directory and lock file descriptor’s `(st_dev, st_ino)` with the current non-symlink entry reached through its already-open parent descriptor.
- Lock files are opened relative to their verified parent directory with `O_NOFOLLOW`; directory components are opened with `O_DIRECTORY | O_NOFOLLOW`.

- [x] **Step 1: Add race regressions for submission and event lock acquisition**

  Add deterministic tests that replace the material control directory, event directory, or event control directory with an outside symlink exactly while the corresponding lock path is being opened, then restore the original directory before the caller’s subsequent path validation. Assert lock acquisition fails, no outside `submit.lock`/`worker.lock` is created, and no event is removed.

- [x] **Step 2: Run the new lock-race tests and confirm the vulnerable behavior**

  Run: `.venv/bin/python -m pytest scripts/test_processamento.py scripts/test_event_deletion.py -k 'lock_symlink_swap or lock_guard_detects_replacement' -v`

  Expected: the current path-based lock acquisition follows the injected symlink or fails to detect a replaced lock identity.

- [x] **Step 3: Implement descriptor-anchored lock guards**

  Add no-follow directory traversal and secure `openat`-style lock-file creation in `scripts/processamento.py`. Preserve non-blocking event-lock behavior and blocking submission-lock behavior. The guard owns/closes its descriptors and checks directory and lock-file identities before yielding and on explicit `assert_current()`.

- [x] **Step 4: Revalidate both lock guards before event removal**

  In `delete_event_folder`, bind both yielded guards and verify that the event entry matches the held event inode. Move that entry to a unique temporary name, then recursively remove contents through the held event descriptor; do not resolve the original event name again during removal.

- [x] **Step 5: Run the focused lock and deletion suites**

  Run: `.venv/bin/python -m pytest scripts/test_processamento.py scripts/test_event_deletion.py scripts/test_limpar.py server/test_audio_store.py -v`

  Expected: all focused tests pass, including lock collision, capture lifetime, retention, and injected symlink replacement cases.

- [x] **Step 6: Update the security documentation and run full validation**

  Document descriptor-anchored lock behavior in README/mapa and add a unique ROADMAP entry with verification counts. Run the full documented Python and Node suites and `git diff --check`; preserve unrelated user changes and do not restart the capture server.

#### Final review fix pass

- [x] **Post-yield lock replacement:** `create_job`, `launch_job`, worker state/stage transitions, capture start/append/finish, and retention validate guards at mutation boundaries. Job/state/log persistence uses no-follow, descriptor-relative opens where guarded; worker failure handling does not write through an invalid event guard.
- [x] **Event directory replacement:** compare the event entry to the event inode held by its guard, move the entry to a unique quarantine name, and remove its tree through that verified descriptor; do not recursively delete a replacement directory occupying the event name.
- [x] **Regressions:** deterministic lock replacement after context yield for submission and event consumers; capture and retention perform no mutation after initial guard invalidation; a real sibling moved into the event name survives the deletion race.
- [x] **Final validation:** focused Python suites: 132 passed, 1 skipped; full Python: 290 passed, 1 skipped, with the two pre-existing missing-profile failures in `config.yaml`; Node: 106 passed; `git diff --check` clean. The live capture server was not restarted.
