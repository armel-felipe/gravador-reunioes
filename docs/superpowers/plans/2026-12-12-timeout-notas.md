# Timeout de 20 minutos para notas — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Allow each notes-model response up to 20 minutes while limiting connection establishment to 30 seconds for every provider.

**Architecture:** Update `chamar_ollama` to use a uniform Requests `(connect, read)` timeout tuple. Add tests proving `(30, 1200)` is passed for all providers. Update user-facing provider/timeout documentation and record the change in the roadmap.

**Tech Stack:** Python, `requests`, pytest, YAML, Markdown.

**Spec:** `docs/superpowers/specs/2026-12-12-timeout-modelos-locais-design.md`

## Global Constraints

- Read timeout is 1,200 seconds for all notes providers.
- Connection timeout remains 30 seconds.
- Timeout is per HTTP call, not a total job deadline.
- Do not alter `.env` or expose API keys.
- Preserve existing provider-specific request behavior, including retries and payloads.

## Review Focus

- Every provider uses the longer read timeout, including `ollama-cloud` and `openrouter`.
- The connect timeout remains 30 seconds and is not accidentally raised to 20 minutes.
- Provider retry behavior and payload construction remain unchanged.
- Existing LM Studio timeout configuration does not silently override the new uniform policy.
- Notes job execution has no added whole-job deadline.

---

### Task 1: Apply and test the per-call timeout

**Files:**
- Modify: `scripts/notas.py`
- Modify: `config.yaml`
- Test: `scripts/test_notas.py`

**Interfaces:**
- `chamar_ollama(cfg: dict, prompt: str) -> str` continues passing its timeout to `requests.post`.
- Tests assert `timeout == (30, 1200)` for each configured provider type/profile.

- [x] **Step 1: Add a failing test** in `scripts/test_notas.py` that exercises every configured provider and asserts the HTTP call receives `(30, 1200)`; update the existing LM Studio timeout expectation from 900 to 1,200.
- [x] **Step 2: Run the focused test** with `.venv/bin/python -m pytest scripts/test_notas.py -k timeout -v`; confirm the current implementation fails the new assertions.
- [x] **Step 3: Update `chamar_ollama`** to use the provider's `connect_timeout_seconds` (default 30) and `read_timeout_seconds` (default 1,200) for all profiles; update the explicit LM Studio `read_timeout_seconds` in `config.yaml` to 1,200. Do not change retries or request payloads.
- [x] **Step 4: Run the focused timeout tests** and confirm they pass; run the full `scripts/test_notas.py` suite.

### Task 2: Document and validate the behavior

**Files:**
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`

- [x] **Step 1: Document** the 30-second connection and 20-minute per-request read limits; clarify that the notes job has no overall timeout.
- [x] **Step 2: Add a uniquely numbered completed roadmap entry** with reason, implementation, and test validation.
- [x] **Step 3: Run** `.venv/bin/python -m pytest scripts/ server/ native_host/ -v` and `node --test extension/*.test.js server/dashboard/*.test.js`.
- [x] **Step 4: Check** that the design spec, README, map, and roadmap describe the same behavior.
- [x] **Step 5: Commit** only the timeout implementation, its tests, and timeout design/plan/docs changes; leave unrelated pre-existing changes unstaged.
