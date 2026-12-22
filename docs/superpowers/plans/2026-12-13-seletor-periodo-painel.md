# Unified Period Selector Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the always-visible date bounds with one period selector that supports relative windows and a custom inclusive range.

**Architecture:** Add a pure date-range helper to `dashboard_filters.js`; keep filtering client-side with the existing `filterJobs`. A native `<details>` popover contains the relative period controls, custom De/Até controls, and a clear-period action.

**Tech Stack:** HTML, CSS, vanilla JavaScript, Node test runner, pytest.

**Spec:** `docs/superpowers/specs/2026-12-13-seletor-periodo-painel-design.md`

## Global Constraints

- Relative ranges end on the user's local current date and are inclusive.
- X days cover X dates; X weeks cover `7 × X` dates.
- X months subtract calendar months; clamp a missing day to the destination month's last day.
- Custom range bounds are inclusive and independently optional.
- An inverted range returns no events.
- Period and status filters remain local; no API, polling, dependency, or persistence changes.
- Preserve aggregate status matching and event mapping restriction.
- Keep the selector keyboard accessible, labeled, and responsive.

## Review Focus

- `X = 1` day/week and leap/end-of-month calendar dates: return the exact inclusive range (test in `dashboard_filters.test.js`).
- Zero, fractional, non-numeric amounts, invalid units, or malformed reference date: reject without producing a bogus range (test in `dashboard_filters.test.js`).
- One custom bound omitted or both omitted: keep open-bound and clear-all behavior (test through `filterJobs`).
- Custom inverted range: produce no jobs and preserve the existing filter contract (test in `dashboard_filters.test.js`).
- Mobile popover: period controls fit the viewport and remain usable (verify HTML/CSS contract in `server/test_dashboard.py`).

---

### Task 1: Build the period selector

**Files:**
- Modify: `server/dashboard/dashboard_filters.js`
- Modify: `server/dashboard/dashboard_filters.test.js`
- Modify: `server/dashboard/index.html`
- Modify: `server/dashboard/dashboard.js`
- Modify: `server/dashboard/dashboard.css`
- Modify: `server/test_dashboard.py`
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`
- Test: `server/dashboard/dashboard_filters.test.js`
- Test: `server/test_dashboard.py`

**Interfaces:**
- Consumes: `filterJobs(jobs, { dateFrom, dateTo, statuses })`.
- Produces: `relativeDateRange(amount, unit, today)` returning `{ dateFrom, dateTo }` or `null`; `unit` is `days`, `weeks`, or `months`, and `today` is an ISO local date for deterministic tests.

- [x] **Step 1: Write failing period arithmetic and integration tests**

Test seven inclusive days, two inclusive weeks, one-month subtraction across a short month, leap day, and invalid inputs. Test relative and custom ranges through `filterJobs`.

- [x] **Step 2: Run Node tests and verify RED**

Run: `node --test server/dashboard/dashboard_filters.test.js`

Expected: tests for `relativeDateRange` fail because the helper does not exist.

- [x] **Step 3: Implement pure relative range calculation**

Implement and export `relativeDateRange(amount, unit, today)` in `dashboard_filters.js`. Validate positive integer amounts, the three supported units, and a valid ISO date. Use UTC arithmetic over date-only values to avoid timezone drift; clamp month subtraction to the destination month's final day.

- [x] **Step 4: Run Node tests and verify GREEN**

Run: `node --test server/dashboard/dashboard_filters.test.js`

Expected: new arithmetic and integration tests pass; existing status/date tests remain green.

- [x] **Step 5: Replace visible date fields with one accessible popover**

Add a **Período** disclosure with relative amount/unit controls, an Apply action, custom De/Até inputs in the same panel, and a clear action. Bind applied bounds to the existing `filterJobs` call. Keep current status behavior and update the summary to describe the selected period.

- [x] **Step 6: Verify the responsive HTML/CSS contract and update docs**

Test that there is one visible period trigger, that relative and custom controls are inside its disclosure, and that mobile CSS keeps the panel within the viewport. Update README/map and add a dated roadmap entry.

- [x] **Step 7: Run complete suites and inspect the rendered panel**

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Run: `node --test extension/*.test.js server/dashboard/*.test.js`

Capture desktop and mobile screenshots and verify the closed and open period selector.
