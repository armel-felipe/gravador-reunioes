const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const dashboardScript = fs.readFileSync(
  path.join(__dirname, "dashboard.js"),
  "utf8",
);

function createElement() {
  return {
    children: [],
    childElementCount: 0,
    textContent: "",
    className: "",
    hidden: false,
    addEventListener() {},
    append(...nodes) {
      this.children.push(...nodes);
      this.childElementCount = this.children.length;
    },
    replaceChildren(...nodes) {
      this.children = nodes;
      this.childElementCount = nodes.length;
    },
    querySelectorAll() {
      return [];
    },
    focus() {},
  };
}

async function runDashboard(pendingEvents) {
  const nodes = new Map();
  nodes.set("pending-count", createElement());
  nodes.set("pending-events", createElement());
  const document = {
    querySelector(selector) {
      const id = selector.slice(1);
      if (!nodes.has(id)) nodes.set(id, createElement());
      return nodes.get(id);
    },
    createElement() {
      return createElement();
    },
  };
  const window = {
    dashboardFilters: {
      filterJobs(jobs) {
        return jobs;
      },
      eventFilterStatus() {
        return "";
      },
      relativeDateRange() {
        return null;
      },
    },
    setInterval() {},
  };
  const fetch = async () => ({
    ok: true,
    json: async () => ({ jobs: [], pending_events: pendingEvents, warnings: [] }),
  });

  vm.runInNewContext(dashboardScript, {
    AbortController,
    Date,
    document,
    fetch,
    window,
  });
  await new Promise((resolve) => setImmediate(resolve));
  return nodes;
}

test("renderiza contagem e nomes de pending_events", async () => {
  const events = ["2026_12_20_09_00_reuniao_a", "2026_12_21_09_00_reuniao_b"];
  const nodes = await runDashboard(events);

  assert.equal(nodes.get("pending-count").textContent, "2");
  assert.deepEqual(
    nodes.get("pending-events").children.map((node) => node.textContent),
    events,
  );
});

test("renderiza estado vazio de pending_events", async () => {
  const nodes = await runDashboard([]);

  assert.equal(nodes.get("pending-count").textContent, "0");
  assert.equal(
    nodes.get("pending-events").children[0].textContent,
    "Nenhum evento pendente.",
  );
});
