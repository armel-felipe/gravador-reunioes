# Draggable Recording Toaster Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the recording toaster start at the top center, be movable by a dedicated accessible handle, and persist its position without changing recording or timer behavior.

**Architecture:** Keep rendering and pointer/keyboard interaction in `extension/toaster-content.js`. Add a small pure helper module for normalized position calculation and viewport clamping, and test it with Node's built-in test runner. Persist the global preference through `chrome.storage.local`; keep the current background messages and `startTime` flow unchanged. Diagnose the reported missing toaster independently before attributing it to any component.

**Tech Stack:** Chrome Manifest V3 content scripts, `chrome.storage.local`, Pointer Events, plain JavaScript, Node.js built-in test runner.

## Global Constraints

- Do not change, reload, stop, or interact with the active recording or its Chrome tab.
- Do not reload the extension or perform interactive Chrome validation until the user confirms the recording has ended.
- Do not change audio capture, processing, Native Messaging, server behavior, or the meaning of **Parar**.
- The saved position is global, not per site, and uses normalized viewport coordinates.
- Preserve `toaster:show`, `toaster:hide`, and the original `startTime` across movement, hiding, reinjection, and restoration.
- Persistence errors must not block movement or recording; keep the current session's position in memory.
- Run extension tests with `node --test extension/*.test.js`.

---

## File Structure

- Create `extension/toaster-position.js`: pure functions to clamp a rectangle into a viewport, convert between normalized and pixel coordinates, and calculate the initial top-center position. Export functions using the CommonJS pattern already used by testable extension helpers; the content-script loader will consume the global declarations loaded by the manifest.
- Create `extension/toaster-position.test.js`: deterministic tests for defaults, coordinate conversion, clamping, and viewports smaller than the toaster.
- Modify `extension/manifest.json`: load `toaster-position.js` before `toaster-content.js`; the existing `storage` permission already covers `chrome.storage.local`.
- Modify `extension/toaster-content.js`: restore/save position, add a dedicated focusable drag handle, handle Pointer Events and keyboard arrows, and preserve show/hide/timer/stop behavior.
- Create `extension/toaster-content.test.js`: use Node `vm` with a minimal fake DOM and Chrome API to test toaster lifecycle, persistence, movement, storage failures, and timer stability without launching Chrome or touching the live recording.
- Modify `extension/background-start.test.js` or add a focused test only if diagnosis proves a background messaging or injection defect; do not change background behavior speculatively.

## Task 1: Diagnose the missing toaster on a safe reproduction

**Files:**
- Inspect: `extension/background.js`
- Inspect: `extension/toaster-content.js`
- Inspect: `extension/toaster-lifecycle.js`
- Test: existing `extension/background-start.test.js`, `extension/toaster-lifecycle.test.js`

**Interfaces:**
- Consumes: existing `showToaster(tabId)`, `toaster:show`, content-script listener, and `getState` recovery.
- Produces: a written root-cause finding and a failing or passing deterministic regression test before any behavior fix.

- [ ] **Step 1: Wait for explicit confirmation that the current recording has ended.**

  Do not inspect the active tab, reload Chrome/extension, restart the server, or run any command that can stop or alter the recording before the user confirms it has ended.

- [ ] **Step 2: Reproduce in a disposable test tab or test harness.**

  Exercise the existing start path in `extension/background-start.test.js`, then exercise content-script initialization and message delivery in a new `extension/toaster-content.test.js` harness. Record whether `toaster:show` is delivered, whether injection is attempted after `tabs.sendMessage` fails, and whether the toaster becomes visible. Do not assume the server is involved.

- [ ] **Step 3: Add a regression test for the evidenced failure.**

  Make the test assert the specific failed boundary (message delivery, injection, DOM insertion, or visible state). Run:

  ```bash
  node --test extension/toaster-content.test.js extension/background-start.test.js
  ```

  Expected: the new test fails before the root-cause fix and identifies the missing transition.

- [ ] **Step 4: Fix only the evidenced root cause and rerun the focused test.**

  Preserve message names and the `startTime` source. If the existing flow already works in a deterministic reproduction, record that result and do not modify background or lifecycle code merely to explain the user's observation.

- [ ] **Step 5: Commit the diagnosis/regression fix independently.**

  ```bash
  git add extension/background.js extension/background-start.test.js extension/toaster-content.js extension/toaster-content.test.js extension/toaster-lifecycle.js
  git commit -m "fix(extension): address missing recording toaster"
  ```

  Stage only files actually changed for the proven fix; do not stage unchanged files from this command's example list.

## Task 2: Add deterministic position math

**Files:**
- Create: `extension/toaster-position.js`
- Create: `extension/toaster-position.test.js`

**Interfaces:**
- Consumes: viewport `width`/`height`, toaster `width`/`height`, and normalized `{ x, y }`.
- Produces:
  - `posicaoInicial(viewportWidth, viewportHeight, toasterWidth, toasterHeight)` → `{ left, top }`, centered horizontally with a 16px top margin when space permits.
  - `limitarPosicao(left, top, viewportWidth, viewportHeight, toasterWidth, toasterHeight, margem = 8)` → `{ left, top }`, clamped so the full toaster is visible when possible and pinned to the top-left if it is larger than the viewport.
  - `normalizarPosicao(left, top, viewportWidth, viewportHeight, toasterWidth, toasterHeight)` → `{ x, y }`, where each coordinate is in `[0, 1]` and represents the toaster's top-left relative to available travel distance.
  - `desnormalizarPosicao(x, y, viewportWidth, viewportHeight, toasterWidth, toasterHeight)` → clamped `{ left, top }`.

- [ ] **Step 1: Write failing tests for default placement and clamping.**

  Add tests with exact cases:

  ```js
  const assert = require("node:assert/strict");
  const test = require("node:test");
  const {
    limitarPosicao,
    posicaoInicial,
  } = require("./toaster-position.js");

  test("starts centered at the top with a 16px safe margin", () => {
    assert.deepEqual(posicaoInicial(1000, 800, 200, 40), { left: 400, top: 16 });
  });

  test("clamps a dragged toaster to the viewport", () => {
    assert.deepEqual(limitarPosicao(990, 790, 1000, 800, 200, 40), {
      left: 792,
      top: 752,
    });
  });

  test("pins an oversized toaster to the top-left", () => {
    assert.deepEqual(limitarPosicao(40, 40, 100, 50, 200, 80), {
      left: 0,
      top: 0,
    });
  });
  ```

- [ ] **Step 2: Run the position tests and confirm they fail because the module is absent.**

  Run: `node --test extension/toaster-position.test.js`

  Expected: FAIL with `Cannot find module './toaster-position.js'`.

- [ ] **Step 3: Implement the four pure functions and export them.**

  Make the functions deterministic, avoid DOM/Chrome globals, use finite non-negative viewport and toaster dimensions, and clamp normalized inputs to `[0, 1]`. When available travel distance is zero, normalize to `0` and desnormalize to the clamped origin.

- [ ] **Step 4: Add round-trip and zero-travel tests, then run the module tests.**

  Assert that normalized coordinates survive a same-size round trip and that conversion into a smaller viewport remains clamped. Run: `node --test extension/toaster-position.test.js`.

  Expected: all position tests pass.

- [ ] **Step 5: Commit the helper and tests.**

  ```bash
  git add extension/toaster-position.js extension/toaster-position.test.js
  git commit -m "feat(extension): add normalized toaster positioning"
  ```

## Task 3: Add drag handle, keyboard movement, and persistent placement

**Files:**
- Modify: `extension/manifest.json`
- Modify: `extension/toaster-content.js`
- Create: `extension/toaster-content.test.js`
- Reuse: `extension/toaster-position.js`

**Interfaces:**
- Consumes: the four functions from `toaster-position.js`; `chrome.storage.local.get("gravadorToasterPosition")`; `chrome.storage.local.set({ gravadorToasterPosition: { x, y } })`; existing runtime messages.
- Produces: a toaster whose position persists under storage key `gravadorToasterPosition`; a focusable drag handle with `aria-label="Mover painel de gravação"`; pointer drag and arrow-key repositioning without changing `startTime`.

- [ ] **Step 1: Add failing content-script tests for initial position and saved-position restoration.**

  The fake DOM must expose element `style`, `appendChild`, `querySelector`, event listeners, `getBoundingClientRect`, and `setPointerCapture`; the fake Chrome object must expose `runtime.onMessage`, callback-style `runtime.sendMessage`, and promise-style `storage.local.get/set`. Test that `toaster:show` reveals the toaster at top-center with no saved value and that a saved normalized value is restored after dimensions are known.

- [ ] **Step 2: Run the focused tests and confirm the expected failures.**

  Run: `node --test extension/toaster-content.test.js`.

  Expected: FAIL because position restoration and the handle are not implemented.

- [ ] **Step 3: Load the helper before the content script in the manifest.**

  Set the content script file list to:

  ```json
  "js": ["toaster-lifecycle.js", "toaster-position.js", "toaster-content.js"]
  ```

  The background's dynamic injection already lists `toaster-lifecycle.js` and `toaster-content.js`; update that list in `extension/background.js` to insert `toaster-position.js` between them, and extend the background injection test to assert this exact file order.

- [ ] **Step 4: Implement position initialization and storage restoration.**

  Apply default coordinates when there is no valid saved value. For a saved `{ x, y }`, wait until the toaster is attached and measurable, convert it with `desnormalizarPosicao`, clamp it to the current viewport, and set pixel `left`/`top` while clearing `right`/`bottom`. Ignore malformed saved values. Catch storage failures and continue with the default in-memory position.

- [ ] **Step 5: Add the dedicated handle and pointer interaction.**

  Add a visible handle separate from the timer and stop button. On `pointerdown`, record pointer id and the pointer-to-toast offset, call `setPointerCapture`, prevent page text selection, and begin dragging only for the primary pointer. On `pointermove`, update clamped pixel coordinates. On `pointerup`/`pointercancel`, release drag state and save normalized coordinates. Do not attach drag initiation to the stop button or toaster controls.

- [ ] **Step 6: Add keyboard support and viewport resize handling.**

  Make the handle focusable with `tabindex="0"` and an accessible label. Arrow keys move by 10px; Shift+Arrow moves by 1px. Prevent default scrolling only for handled arrow keys, clamp each move, and persist it. On window resize, clamp the current position and persist the new normalized coordinates.

- [ ] **Step 7: Verify stop, timer, persistence, and storage failure behavior in tests.**

  Add assertions that:
  - dragging does not invoke `chrome.runtime.sendMessage({ type: "stop" })`;
  - clicking the existing stop button still sends exactly one stop message;
  - the displayed timer remains based on the original `startTime` after a drag and a hide/show cycle;
  - keyboard arrows move and persist the position;
  - a storage rejection does not throw or hide the toaster;
  - the toaster remains clamped when viewport dimensions shrink below its dimensions.

  Run: `node --test extension/toaster-content.test.js extension/toaster-position.test.js extension/background-start.test.js extension/toaster-lifecycle.test.js`.

  Expected: all focused extension tests pass.

- [ ] **Step 8: Commit the interaction and persistence.**

  ```bash
  git add extension/manifest.json extension/background.js extension/background-start.test.js extension/toaster-content.js extension/toaster-content.test.js
  git commit -m "feat(extension): make recording toaster movable"
  ```

  Include `extension/toaster-position.js` only if Task 2's commit was not created; do not amend or rewrite earlier commits.

## Task 4: Full verification and safe visual acceptance

**Files:**
- Verify: all `extension/*.test.js`
- Verify: `extension/manifest.json`, `extension/background.js`, `extension/toaster-content.js`

**Interfaces:**
- Consumes: completed root-cause fix and toaster positioning behavior.
- Produces: passing automated checks plus visual acceptance only after the user confirms the active recording has ended.

- [ ] **Step 1: Run all extension tests and static checks.**

  Run:

  ```bash
  node --test extension/*.test.js
  node -e "JSON.parse(require('node:fs').readFileSync('extension/manifest.json', 'utf8'))"
  git diff --check
  ```

  Expected: all Node tests pass; manifest JSON parses; `git diff --check` emits no errors.

- [ ] **Step 2: Request explicit confirmation that the current recording has ended.**

  If the user has not confirmed this, stop before reloading Chrome or the extension. Report automated verification only and leave the extension running unchanged.

- [ ] **Step 3: After confirmation, reload the unpacked extension and test on a disposable page.**

  Verify top-center default, drag movement, persistence after hiding and reinjection, keyboard arrows, resize clamping, timer continuity, and the stop button. Do not use a real meeting page or active capture for the visual test.

- [ ] **Step 4: Record the observed result and commit any acceptance-only fixes.**

  Run `git diff --check` and `node --test extension/*.test.js` again after any fix. Commit only the affected toaster files with a focused message.

## Self-Review

- **Spec coverage:** root-cause diagnosis is Task 1; top-center default, normalized global persistence, clamping, drag handle, pointer capture, keyboard accessibility, unchanged timer/stop behavior, storage failure handling, lifecycle compatibility, and visual validation gate are Tasks 2–4.
- **Placeholder scan:** each task names the required action, relevant paths, and a concrete verification command with an expected outcome.
- **Type consistency:** position helper APIs return `{ left, top }` or `{ x, y }`; storage key and drag-handle label are consistent across Tasks 3 and 4.
