# Dashboard Filters Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let dashboard users select multiple statuses and filter jobs by an inclusive date range.

**Architecture:** Keep filtering client-side in `dashboard_filters.js`; pass selected statuses plus optional lower/upper date bounds from the dashboard controls. Use a compact disclosure containing accessible checkboxes and two native date inputs.

**Tech Stack:** HTML, CSS, vanilla JavaScript, Node test runner, pytest.

**Spec:** `docs/superpowers/specs/2026-12-12-filtros-painel-design.md`

## Global Constraints

- No selected status means all statuses; selected statuses combine with OR.
- The date range is inclusive; either bound may be blank.
- Date range and status selection combine with AND.
- Inverted date bounds return no events.
- Preserve aggregate job statuses, event-date parsing, and per-event mapping restriction.
- Do not change the API, polling interval, or persist filter values between sessions.
- Keep controls keyboard accessible, labeled, and responsive.

## Review Focus

- Invalid event date prefixes inside a bounded range: exclude those events (test in `dashboard_filters.test.js`).
- Only a lower or upper bound provided: treat the other side as open (test each in `dashboard_filters.test.js`).
- Lower bound after upper bound: return no events (test in `dashboard_filters.test.js`).
- Multiple statuses including aggregate job statuses: return the union of matching events without duplicating jobs (test in `dashboard_filters.test.js`).
- Mobile filter layout: ensure date controls and the status selector remain full-width and usable (verify HTML contract and CSS rule in `server/test_dashboard.py`).

---

### Task 1: Implement multi-status and date-range filters

**Files:**
- Modify: `server/dashboard/index.html`
- Modify: `server/dashboard/dashboard.css`
- Modify: `server/dashboard/dashboard.js`
- Modify: `server/dashboard/dashboard_filters.js`
- Modify: `server/dashboard/dashboard_filters.test.js`
- Modify: `server/test_dashboard.py`
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`
- Test: `server/dashboard/dashboard_filters.test.js`
- Test: `server/test_dashboard.py`

**Interfaces:**
- Consumes: current `filterJobs(jobs, filters)` and `eventFilterStatus(job, eventName)`.
- Produces: `filterJobs(jobs, { dateFrom, dateTo, statuses })`, where `statuses` is an array of selected values.

- [x] **Step 1: Write failing filter behavior tests**

Add tests for inclusive start/end dates, each open bound, reversed range, multiple statuses combined with OR, and status/date combination with AND while restricting per-event mappings.

- [x] **Step 2: Run Node filter tests and verify RED**

Run: `node --test server/dashboard/dashboard_filters.test.js`

Expected: new date-range and multiple-status cases fail against the current single-date/single-status API.

- [x] **Step 3: Implement the filter contract**

Update `filterJobs` to accept `{ dateFrom, dateTo, statuses }`, retain only events whose parsed dates satisfy both supplied bounds, and match an event when any selected status applies. Aggregate statuses continue to match against `job.status`.

- [x] **Step 4: Update accessible dashboard controls and bindings**

Replace the single date input with `date-from` and `date-to`; replace the single select with a compact `<details>` selector containing a checkbox for every existing status. Re-render on either date input or checkbox changes and pass the new filter shape to `filterJobs`.

- [x] **Step 5: Verify dashboard HTML and update documentation**

Test that the served panel includes both range inputs and the labeled status checkbox selector. Update README, map, and roadmap to describe inclusive date range and multi-status behavior.

- [x] **Step 6: Run focused and complete suites**

Run: `node --test server/dashboard/dashboard_filters.test.js`

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Run: `node --test extension/*.test.js server/dashboard/*.test.js`

Expected: all tests pass with only the existing deprecation warning and platform-specific skip.
