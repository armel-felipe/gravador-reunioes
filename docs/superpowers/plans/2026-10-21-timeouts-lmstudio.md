# LM Studio Notes Timeout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Allow the `llm-studio` notes provider to wait up to 900 seconds for model output without changing timeout behavior for other providers.

**Architecture:** Store connection/read timeout seconds on the existing LM Studio provider profile in `config.yaml`. In `chamar_ollama`, translate that profile’s values into the `(connect, read)` tuple accepted by `requests`; profiles without these fields keep the current scalar timeout of 600 seconds. The request remains JSON/non-streaming and `llm.active` remains unchanged.

**Tech Stack:** Python 3.9, `requests`, YAML provider configuration, pytest.

## Global Constraints

- Only the `llm-studio` profile receives `connect_timeout_seconds: 30` and `read_timeout_seconds: 900`.
- Keep `stream: false`; do not add SSE parsing or change the active provider.
- Keep all other providers' existing `timeout=600` behavior.
- Do not edit `.env` or read/print credential values.

---

## File Map

- Modify `config.yaml`: add provider-specific connect/read timeout values under `llm-studio` only.
- Modify `scripts/notas.py`: use configured timeout values for the `llm-studio` request; preserve the existing 600-second scalar for every other provider.
- Modify `scripts/test_notas.py`: assert the LM Studio timeout tuple and verify a non-LM-Studio provider still receives 600.

## Interfaces

- `chamar_ollama(cfg: dict, prompt: str) -> str` remains unchanged externally.
- The timeout passed to `requests.post` is `tuple[float, float]` for `llm-studio` and integer `600` for other profiles.

## Task 1: Apply and test provider-specific timeouts

**Files:**
- Modify: `config.yaml`
- Modify: `scripts/notas.py`
- Modify: `scripts/test_notas.py`

- [ ] **Step 1: Add a failing timeout assertion for LM Studio.** Update the existing LM Studio provider test in `scripts/test_notas.py` so its captured request verifies both the tuple and payload mode:

```python
assert chamadas["timeout"] == (30, 900)
assert chamadas["json"]["stream"] is False
```

- [ ] **Step 2: Run the targeted test and confirm RED.** Run `.venv/bin/python -m pytest scripts/test_notas.py -q -k lmstudio`; expected: the current implementation reports `timeout == 600`, not `(30, 900)`.

- [ ] **Step 3: Add the timeout configuration to the LM Studio profile only.** In `config.yaml`, keep the current URL and model, and add:

```yaml
    llm-studio:
      type: "openai"
      base_url: "http://100.87.71.48:1234/v1"
      model: "qwen3.8-27b-splash"
      connect_timeout_seconds: 30
      read_timeout_seconds: 900
```

- [ ] **Step 4: Implement the provider-specific Requests timeout.** In `scripts/notas.py`, compute the request timeout after profile/header construction and before the retry loop:

```python
    if provider == "llm-studio":
        timeout = (
            profile.get("connect_timeout_seconds", 30),
            profile.get("read_timeout_seconds", 900),
        )
    else:
        timeout = 600

    tentativas = profile.get("retries", 1)
    for tentativa in range(tentativas):
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
```

- [ ] **Step 5: Verify the focused regression test is GREEN.** Run `.venv/bin/python -m pytest scripts/test_notas.py -q -k lmstudio`; expected: LM Studio captures `(30, 900)` and the payload remains non-streaming.

- [ ] **Step 6: Verify other providers remain unchanged.** Run `.venv/bin/python -m pytest scripts/test_notas.py -q`; expected: the existing llama.cpp test still captures `600`, and all notes tests pass.

- [ ] **Step 7: Run the project test suites.** Run `.venv/bin/python -m pytest scripts/ server/ native_host/ -v` and `node --test extension/*.test.js`; expected: all tests pass.

## Plan Self-Review

- **Spec coverage:** The config-only LM Studio values, 900-second read timeout, 30-second connect timeout, non-streaming behavior, unchanged active provider, unchanged timeouts for other profiles, and regression tests are all covered in Task 1.
- **Placeholder scan:** No TBD/TODO or unspecified implementation steps remain.
- **Interface consistency:** `chamar_ollama(cfg, prompt)` remains unchanged; the same `timeout` value is applied on each retry and tests assert the configured provider's exact `requests` argument.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-10-21-timeouts-lmstudio.md`. Choose execution mode: subagent-driven (recommended) or inline in this conversation.
