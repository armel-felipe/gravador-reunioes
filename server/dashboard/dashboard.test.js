const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const dashboardFilters = require("./dashboard_filters.js");
const dashboardHtml = fs.readFileSync(
  path.join(__dirname, "index.html"),
  "utf8",
);

const dashboardScript = fs.readFileSync(
  path.join(__dirname, "dashboard.js"),
  "utf8",
);

function createElement(tagName = "div") {
  const listeners = new Map();
  return {
    tagName,
    children: [],
    childElementCount: 0,
    textContent: "",
    className: "",
    open: false,
    hidden: false,
    value: "",
    disabled: false,
    type: "",
    attributes: {},
    addEventListener(type, callback) {
      const callbacks = listeners.get(type) || [];
      callbacks.push(callback);
      listeners.set(type, callbacks);
    },
    dispatch(type) {
      const event = {
        type,
        target: this,
        defaultPrevented: false,
        preventDefault() {
          this.defaultPrevented = true;
        },
      };
      for (const callback of listeners.get(type) || []) {
        callback.call(this, event);
      }
      return event;
    },
    async dispatchAsync(type) {
      for (const callback of listeners.get(type) || []) {
        await callback.call(this, { type, target: this });
      }
    },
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
    setAttribute(name, value) {
      this.attributes[name] = String(value);
    },
    focus() {},
    showModal() {
      this.open = true;
    },
    close() {
      this.open = false;
    },
  };
}

const laneIds = [
  "waiting",
  "active",
  "review",
  "done",
  "attention",
];

async function runDashboard(
  payload,
  selectedStatuses = [],
  { clipboard, fetch: fetchOverride, confirm } = {},
) {
  const nodes = new Map();
  let intervalCallback;
  laneIds.forEach((lane) => {
    nodes.set(`lane-${lane}-count`, createElement("span"));
    nodes.set(`lane-${lane}-items`, createElement("ul"));
  });
  const statusFilter = createElement("section");
  statusFilter.querySelectorAll = () =>
    selectedStatuses.map((value) => ({ value }));
  nodes.set("status-filter", statusFilter);
  const document = {
    querySelector(selector) {
      const id = selector.slice(1);
      if (!nodes.has(id)) nodes.set(id, createElement());
      return nodes.get(id);
    },
    createElement(tagName) {
      return createElement(tagName);
    },
    createElementNS(_namespace, tagName) {
      return createElement(tagName);
    },
  };
  const window = {
    dashboardFilters,
    setInterval(callback) {
      intervalCallback = callback;
    },
    confirm: confirm || (() => true),
  };
  const fetch = fetchOverride || (async () => ({
    ok: true,
    json: async () => payload,
  }));

  vm.runInNewContext(dashboardScript, {
    AbortController,
    Date,
    document,
    fetch,
    navigator: { clipboard },
    window,
  });
  await new Promise((resolve) => setImmediate(resolve));
  nodes.refresh = async () => {
    await intervalCallback();
  };
  return nodes;
}

function textOf(node) {
  return [node.textContent, ...node.children.map(textOf)].filter(Boolean).join(" ");
}

function descendants(node) {
  return node.children.flatMap((child) => [child, ...descendants(child)]);
}

function jobWith(
  events,
  eventsState,
  status = "running",
  artifactsByEvent = {},
  jobId = "job-kanban-1",
) {
  return {
    job_id: jobId,
    status,
    events,
    events_state: eventsState,
    artifacts_by_event: artifactsByEvent,
  };
}

test("coloca pendências e eventos queued em Aguardando com rótulos distintos", async () => {
  const queued = "2026_12_21_10_30_entrevista_onboarding";
  const pending = "2026_12_22_09_00_roadmap_q1";
  const nodes = await runDashboard({
    jobs: [jobWith([queued], { [queued]: { status: "queued" } })],
    pending_events: [pending],
    warnings: [],
  });

  const waiting = textOf(nodes.get("lane-waiting-items"));
  assert.equal(nodes.get("lane-waiting-count").textContent, "2");
  assert.match(waiting, /Pendente/);
  assert.match(waiting, /Na fila/);
  assert.match(waiting, /roadmap q1/);
  assert.match(waiting, /entrevista onboarding/);
});

test("mostra lixeira em todos os cards e desabilita eventos em execução ou revisão", async () => {
  const events = {
    queued: "2026_12_20_09_00_na_fila",
    running: "2026_12_20_10_00_em_execucao",
    review: "2026_12_20_11_00_em_revisao",
    completed: "2026_12_20_12_00_concluido",
    failed: "2026_12_20_13_00_falhou",
    pending: "2026_12_20_14_00_pendente",
  };
  const jobs = [
    jobWith([events.queued], { [events.queued]: { status: "queued" } }, "queued"),
    jobWith([events.running], { [events.running]: { status: "running" } }),
    jobWith(
      [events.review],
      { [events.review]: { status: "awaiting_speaker_review" } },
      "awaiting_speaker_review",
    ),
    jobWith(
      [events.completed],
      { [events.completed]: { status: "completed" } },
      "completed",
    ),
    jobWith(
      [events.failed],
      { [events.failed]: { status: "failed" } },
      "failed",
    ),
  ];
  const nodes = await runDashboard({
    jobs,
    pending_events: [events.pending],
    warnings: [],
  });
  const cards = laneIds.flatMap((lane) =>
    nodes.get(`lane-${lane}-items`).children.filter(
      (node) => node.className === "event-card",
    ),
  );
  const buttons = cards.map((card) =>
    descendants(card).find((node) => node.className === "delete-event-button"),
  );

  assert.equal(buttons.length, 6);
  assert.ok(buttons.every(Boolean));
  assert.equal(buttons.filter((button) => button.disabled).length, 3);
  for (const event of [events.queued, events.running, events.review]) {
    const button = buttons.find(
      (candidate) => candidate.attributes["aria-label"].includes(event),
    );
    assert.ok(button.disabled);
    assert.match(button.attributes["aria-label"], /não pode ser excluída/);
  }
  for (const event of [events.completed, events.failed, events.pending]) {
    const button = buttons.find(
      (candidate) => candidate.attributes["aria-label"].includes(event),
    );
    assert.equal(button.disabled, false);
  }
});

test("bloqueia exclusão quando o job está ativo mesmo com evento concluído", async () => {
  const jobs = ["queued", "running", "awaiting_speaker_review"].map(
    (jobStatus, index) => {
      const event = `2026_12_23_10_0${index}_lote_${jobStatus}`;
      return jobWith(
        [event],
        { [event]: { status: "completed" } },
        jobStatus,
        {},
        `job-${jobStatus}`,
      );
    },
  );
  const nodes = await runDashboard({
    jobs,
    pending_events: [],
    warnings: [],
  });
  const buttons = nodes.get("lane-done-items").children.map(
    (card) =>
      descendants(card).find(
        (node) => node.className === "delete-event-button",
      ),
  );

  assert.equal(buttons.length, 3);
  assert.ok(buttons.every((button) => button.disabled));
  assert.ok(
    buttons.every((button) =>
      /não pode ser excluída/.test(button.attributes["aria-label"]),
    ),
  );
});

test("dialog informa a pasta e só habilita confirmação para EXCLUIR exato", async () => {
  const event = "2026_12_23_09_00_reuniao_de_teste";
  const nodes = await runDashboard({
    jobs: [
      jobWith([event], { [event]: { status: "completed" } }, "completed"),
    ],
    pending_events: [],
    warnings: [],
  });
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find(
    (node) => node.className === "delete-event-button",
  );
  const dialog = nodes.get("delete-event-dialog");
  const folderName = nodes.get("delete-event-name");
  const input = nodes.get("delete-confirmation");
  const confirmButton = nodes.get("confirm-delete-event");

  await button.dispatchAsync("click");
  assert.equal(dialog.open, true);
  assert.equal(folderName.textContent, event);
  assert.match(
    dashboardHtml,
    /aria-describedby="delete-event-description delete-event-name"/,
  );
  assert.equal(confirmButton.disabled, true);
  input.value = "excluir";
  input.dispatch("input");
  assert.equal(confirmButton.disabled, true);
  input.value = "EXCLUIR ";
  input.dispatch("input");
  assert.equal(confirmButton.disabled, true);
  input.value = "EXCLUIR";
  input.dispatch("input");
  assert.equal(confirmButton.disabled, false);
  assert.match(dashboardHtml, /apaga permanentemente/i);
  assert.match(dashboardHtml, /áudio,\s*transcrições, notas e estado local/i);
  assert.match(dashboardHtml, /id="delete-event-dialog"/);
});

test("cancelar ou fechar o dialog não envia pedido de exclusão", async () => {
  const event = "2026_12_23_09_00_cancelar_exclusao";
  const requests = [];
  const payload = {
    jobs: [
      jobWith([event], { [event]: { status: "completed" } }, "completed"),
    ],
    pending_events: [],
    warnings: [],
  };
  const nodes = await runDashboard(payload, [], {
    fetch: async (url, options = {}) => {
      requests.push({ url, method: options.method || "GET" });
      return { ok: true, json: async () => payload };
    },
  });
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find(
    (node) => node.className === "delete-event-button",
  );

  await button.dispatchAsync("click");
  await nodes.get("cancel-delete-event").dispatchAsync("click");

  assert.equal(nodes.get("delete-event-dialog").open, false);
  assert.deepEqual(requests.map((request) => request.method), ["GET"]);
});

test("fechar com Escape cancela sem enviar pedido de exclusão", async () => {
  const event = "2026_12_23_09_00_escape_sem_exclusao";
  const requests = [];
  const payload = {
    jobs: [
      jobWith([event], { [event]: { status: "completed" } }, "completed"),
    ],
    pending_events: [],
    warnings: [],
  };
  const nodes = await runDashboard(payload, [], {
    fetch: async (url, options = {}) => {
      requests.push({ url, method: options.method || "GET" });
      return { ok: true, json: async () => payload };
    },
  });
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find(
    (node) => node.className === "delete-event-button",
  );
  await button.dispatchAsync("click");

  const cancelEvent = nodes.get("delete-event-dialog").dispatch("cancel");

  assert.equal(cancelEvent.defaultPrevented, true);
  assert.equal(nodes.get("delete-event-dialog").open, false);
  assert.deepEqual(requests.map((request) => request.method), ["GET"]);
});

test("confirma exclusão, anuncia sucesso e atualiza o quadro", async () => {
  const event = "2026_12_23_09_00_excluir_com_sucesso";
  const requests = [];
  const payload = {
    jobs: [
      jobWith([event], { [event]: { status: "completed" } }, "completed"),
    ],
    pending_events: [],
    warnings: [],
  };
  const nodes = await runDashboard(payload, [], {
    fetch: async (url, options = {}) => {
      requests.push({ url, options });
      return {
        ok: true,
        json: async () =>
          options.method === "POST"
            ? { event, status: "deleted" }
            : payload,
      };
    },
  });
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find(
    (node) => node.className === "delete-event-button",
  );
  const input = nodes.get("delete-confirmation");

  await button.dispatchAsync("click");
  input.value = "EXCLUIR";
  input.dispatch("input");
  await nodes.get("confirm-delete-event").dispatchAsync("click");

  assert.equal(requests[1].url, `/api/events/${encodeURIComponent(event)}/delete`);
  assert.equal(requests[1].options.method, "POST");
  assert.deepEqual(JSON.parse(requests[1].options.body), {
    confirmation: "EXCLUIR",
  });
  assert.equal(nodes.get("delete-event-dialog").open, false);
  assert.match(nodes.get("delete-event-status").textContent, /foi excluída/i);
  assert.equal(requests.filter((request) => !request.options.method).length, 2);
});

test("falha da API mantém diálogo e card e anuncia erro recuperável", async () => {
  const event = "2026_12_23_09_00_excluir_com_erro";
  const payload = {
    jobs: [
      jobWith([event], { [event]: { status: "completed" } }, "completed"),
    ],
    pending_events: [],
    warnings: [],
  };
  const requests = [];
  const nodes = await runDashboard(payload, [], {
    fetch: async (url, options = {}) => {
      requests.push({ url, method: options.method || "GET" });
      return {
        ok: options.method !== "POST",
        json: async () => payload,
      };
    },
  });
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find(
    (node) => node.className === "delete-event-button",
  );
  const input = nodes.get("delete-confirmation");

  await button.dispatchAsync("click");
  input.value = "EXCLUIR";
  input.dispatch("input");
  await nodes.get("confirm-delete-event").dispatchAsync("click");

  assert.equal(nodes.get("delete-event-dialog").open, true);
  assert.equal(nodes.get("lane-done-items").children[0], card);
  assert.match(dashboardHtml, /id="delete-event-error"[\s\S]*?role="alert"/);
  assert.equal(nodes.get("delete-event-error").hidden, false);
  assert.match(nodes.get("delete-event-error").textContent, /não foi possível/i);
  assert.deepEqual(requests.map((request) => request.method), ["GET", "POST"]);
});

test("cliques repetidos durante uma exclusão enviam apenas um pedido", async () => {
  const event = "2026_12_23_09_00_excluir_sem_duplicar";
  const payload = {
    jobs: [
      jobWith([event], { [event]: { status: "completed" } }, "completed"),
    ],
    pending_events: [],
    warnings: [],
  };
  let finishPost;
  let signalPostStarted;
  const postStarted = new Promise((resolve) => {
    signalPostStarted = resolve;
  });
  let postCount = 0;
  const nodes = await runDashboard(payload, [], {
    fetch: async (_url, options = {}) => {
      if (options.method === "POST") {
        postCount += 1;
        signalPostStarted();
        return new Promise((resolve) => {
          finishPost = () => resolve({ ok: true, json: async () => ({ event }) });
        });
      }
      return { ok: true, json: async () => payload };
    },
  });
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find(
    (node) => node.className === "delete-event-button",
  );
  const input = nodes.get("delete-confirmation");
  await button.dispatchAsync("click");
  input.value = "EXCLUIR";
  input.dispatch("input");
  const confirmButton = nodes.get("confirm-delete-event");
  const firstClick = confirmButton.dispatchAsync("click");
  await postStarted;
  await confirmButton.dispatchAsync("click");

  assert.equal(postCount, 1);
  assert.equal(confirmButton.disabled, true);
  assert.equal(nodes.get("cancel-delete-event").disabled, true);
  finishPost();
  await firstClick;
});

test("polling enquanto o dialog está aberto não muda o evento confirmado", async () => {
  const first = "2026_12_23_09_00_evento_alvo";
  const second = "2026_12_24_09_00_evento_novo";
  const payloads = [
    {
      jobs: [
        jobWith([first], { [first]: { status: "completed" } }, "completed"),
      ],
      pending_events: [],
      warnings: [],
    },
    {
      jobs: [
        jobWith([second], { [second]: { status: "completed" } }, "completed"),
      ],
      pending_events: [],
      warnings: [],
    },
  ];
  let getCount = 0;
  const requests = [];
  const nodes = await runDashboard(payloads[0], [], {
    fetch: async (url, options = {}) => {
      requests.push({ url, method: options.method || "GET", body: options.body });
      if (options.method === "POST") {
        return { ok: true, json: async () => ({ event: first, status: "deleted" }) };
      }
      const payload = payloads[Math.min(getCount, payloads.length - 1)];
      getCount += 1;
      return { ok: true, json: async () => payload };
    },
  });
  const firstCard = nodes.get("lane-done-items").children[0];
  const button = descendants(firstCard).find(
    (node) => node.className === "delete-event-button",
  );
  const input = nodes.get("delete-confirmation");

  await button.dispatchAsync("click");
  await nodes.refresh();
  input.value = "EXCLUIR";
  input.dispatch("input");
  await nodes.get("confirm-delete-event").dispatchAsync("click");

  assert.equal(requests[2].url, `/api/events/${encodeURIComponent(first)}/delete`);
  assert.equal(JSON.parse(requests[2].body).confirmation, "EXCLUIR");
});

test("mantém eventos concluídos com áudio removido e exibe o estado de retenção", async () => {
  const event = "2026_12_23_09_00_reuniao_arquivada";
  const nodes = await runDashboard({
    jobs: [
      jobWith(
        [event],
        {
          [event]: {
            status: "completed",
            audio_retention: {
              status: "removed",
              removed_at: "2026-12-23T10:00:00+00:00",
              days: 5,
            },
          },
        },
        "completed",
      ),
    ],
    pending_events: [],
    warnings: [],
  });

  const done = nodes.get("lane-done-items");
  assert.equal(nodes.get("lane-done-count").textContent, "1");
  assert.match(textOf(done), /Áudio removido/);
});

test("links de artefatos viram botões que solicitam abertura no Orca", async () => {
  const event = "2026_12_23_09_00_reuniao_artefatos";
  const artifactLinks = {
    transcricao: `/api/jobs/job-kanban-1/events/${event}/artifacts/transcricao`,
    notas: `/api/jobs/job-kanban-1/events/${event}/artifacts/notas`,
  };
  const requests = [];
  const payload = {
    jobs: [
      jobWith(
        [event],
        { [event]: { status: "completed" } },
        "completed",
        { [event]: artifactLinks },
      ),
    ],
    pending_events: [],
    warnings: [],
  };
  const nodes = await runDashboard(payload, [], {
    fetch: async (url, options = {}) => {
      requests.push({ url, method: options.method || "GET" });
      return {
        ok: true,
        json: async () =>
          options.method === "POST" ? { status: "opening" } : payload,
      };
    },
  });
  const card = nodes.get("lane-done-items").children[0];
  const openButtons = descendants(card).filter(
    (node) =>
      node.tagName === "button" &&
      ["Abrir transcrição", "Abrir notas"].includes(node.textContent),
  );

  assert.deepEqual(
    openButtons.map((button) => button.textContent),
    ["Abrir transcrição", "Abrir notas"],
  );
  assert.ok(openButtons.every((button) => button.type === "button"));
  await openButtons[0].dispatchAsync("click");
  assert.equal(openButtons[0].disabled, false);
  assert.equal(
    descendants(card).find((node) => node.className === "artifact-open-status")
      .textContent,
    "Solicitação de abertura enviada.",
  );
  await openButtons[1].dispatchAsync("click");
  assert.deepEqual(requests.slice(1), [
    { url: `${artifactLinks.transcricao}/open`, method: "POST" },
    { url: `${artifactLinks.notas}/open`, method: "POST" },
  ]);
});

test("abertura no Orca anuncia estado pendente e desabilita o botão até concluir", async () => {
  const event = "2026_12_23_09_00_reuniao_artefatos";
  const artifactLinks = {
    transcricao: `/api/jobs/job-kanban-1/events/${event}/artifacts/transcricao`,
  };
  const payload = {
    jobs: [
      jobWith(
        [event],
        { [event]: { status: "completed" } },
        "completed",
        { [event]: artifactLinks },
      ),
    ],
    pending_events: [],
    warnings: [],
  };
  let finishOpen;
  const nodes = await runDashboard(payload, [], {
    fetch: async (_url, options = {}) => {
      if (options.method !== "POST") {
        return { ok: true, json: async () => payload };
      }
      return new Promise((resolve) => {
        finishOpen = resolve;
      });
    },
  });
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find(
    (node) => node.tagName === "button" && node.textContent === "Abrir transcrição",
  );
  const status = descendants(card).find(
    (node) => node.className === "artifact-open-status",
  );

  const opening = button.dispatchAsync("click");
  assert.equal(button.disabled, true);
  assert.equal(status.attributes.role, "status");
  assert.equal(status.textContent, "Abrindo no Orca…");

  finishOpen({ ok: true });
  await opening;

  assert.equal(button.disabled, false);
  assert.equal(status.textContent, "Solicitação de abertura enviada.");
});

test("falha ao abrir artefato informa erro e reabilita o botão", async () => {
  const event = "2026_12_23_09_00_reuniao_artefatos";
  const artifactLinks = {
    notas: `/api/jobs/job-kanban-1/events/${event}/artifacts/notas`,
  };
  const payload = {
    jobs: [
      jobWith(
        [event],
        { [event]: { status: "completed" } },
        "completed",
        { [event]: artifactLinks },
      ),
    ],
    pending_events: [],
    warnings: [],
  };
  const nodes = await runDashboard(payload, [], {
    fetch: async (_url, options = {}) => ({
      ok: options.method !== "POST",
      json: async () => payload,
    }),
  });
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find(
    (node) => node.tagName === "button" && node.textContent === "Abrir notas",
  );
  const status = descendants(card).find(
    (node) => node.className === "artifact-open-status",
  );

  await button.dispatchAsync("click");

  assert.equal(button.disabled, false);
  assert.equal(status.textContent, "Não foi possível abrir este arquivo.");
  assert.equal(status.className, "artifact-open-status error");
});

test("inicializa dias da retenção uma vez e respeita cancelamento da confirmação", async () => {
  const requests = [];
  const payload = {
    jobs: [],
    pending_events: [],
    warnings: [],
    audio_retention_days: 5,
  };
  const nodes = await runDashboard(payload, [], {
    confirm: () => false,
    fetch: async (url, options = {}) => {
      requests.push({ url, method: options.method || "GET" });
      return { ok: true, json: async () => payload };
    },
  });
  const days = nodes.get("retention-days");
  const button = nodes.get("clean-audio");

  assert.equal(days.value, "5");
  days.value = "2";
  await nodes.refresh();
  assert.equal(days.value, "2");
  await button.dispatchAsync("click");

  assert.equal(button.disabled, false);
  assert.equal(requests.some((request) => request.method === "POST"), false);
});

test("limpeza informa o resultado, desabilita durante a execução e atualiza o painel", async () => {
  const payload = {
    jobs: [],
    pending_events: [],
    warnings: [],
    audio_retention_days: 5,
  };
  let finishCleanup;
  const requests = [];
  const nodes = await runDashboard(payload, [], {
    fetch: async (url, options = {}) => {
      requests.push({ url, method: options.method || "GET" });
      if (options.method === "POST") {
        return new Promise((resolve) => {
          finishCleanup = () =>
            resolve({
              ok: true,
              json: async () => ({
                removed_events: ["reuniao-a"],
                removed_files: ["a.wav", "mic.pcm"],
                ignored_events: [{ event: "reuniao-b", reason: "recente" }],
              }),
            });
        });
      }
      return { ok: true, json: async () => payload };
    },
  });
  const button = nodes.get("clean-audio");
  const status = nodes.get("retention-status");
  const cleaning = button.dispatchAsync("click");
  await new Promise((resolve) => setImmediate(resolve));

  assert.equal(button.disabled, true);
  assert.match(status.textContent, /Verificando/);
  finishCleanup();
  await cleaning;

  assert.equal(button.disabled, false);
  assert.equal(status.attributes.role, "status");
  assert.match(status.textContent, /1 evento/);
  assert.match(status.textContent, /2 arquivos/);
  assert.match(status.textContent, /1 evento preservado/);
  assert.equal(requests.filter((request) => request.method === "GET").length, 2);
});

test("falha na limpeza é anunciada sem marcar sucesso", async () => {
  const payload = {
    jobs: [],
    pending_events: [],
    warnings: [],
    audio_retention_days: 5,
  };
  const nodes = await runDashboard(payload, [], {
    fetch: async (_url, options = {}) => ({
      ok: options.method !== "POST",
      json: async () => payload,
    }),
  });

  await nodes.get("clean-audio").dispatchAsync("click");

  const status = nodes.get("retention-status");
  assert.equal(status.attributes.role, "alert");
  assert.match(status.textContent, /não foi possível/i);
  assert.equal(nodes.get("clean-audio").disabled, false);
});

test("HTML inclui controles de retenção manual junto à atualização", () => {
  const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");

  assert.match(html, /id="retention-days"/);
  assert.match(html, /id="clean-audio"/);
  assert.match(html, /id="retention-status"/);
  assert.match(html, /id="refresh"/);
});

test("exibe nome literal da pasta nos detalhes com e sem job", async () => {
  const jobEvent = "2026_10_20_21_06_consultoria_RALF";
  const pendingEvent = "2026_10_21_09_15_consultoria_RALF";
  const nodes = await runDashboard({
    jobs: [
      jobWith(
        [jobEvent],
        { [jobEvent]: { status: "completed" } },
        "completed",
      ),
    ],
    pending_events: [pendingEvent],
    warnings: [],
  });
  const jobCard = nodes.get("lane-done-items").children[0];
  const pendingCard = nodes.get("lane-waiting-items").children[0];
  const jobDetails = descendants(jobCard).find(
    (node) => node.tagName === "details",
  );
  const pendingDetails = descendants(pendingCard).find(
    (node) => node.tagName === "details",
  );
  const hasFolderDetails = (details, eventName) =>
    Boolean(
      details &&
        textOf(details).includes("Pasta do evento") &&
        textOf(details).includes(eventName),
    );

  assert.deepEqual(
    [
      hasFolderDetails(jobDetails, jobEvent),
      hasFolderDetails(pendingDetails, pendingEvent),
    ],
    [true, true],
  );
  assert.match(textOf(jobDetails), /job-kanban-1/);
});

test("oferece botão acessível para copiar em eventos com e sem job", async () => {
  const jobEvent = "2026_12_23_09_00_reuniao_com_job";
  const pendingEvent = "2026_12_23_10_00_reuniao_pendente";
  const nodes = await runDashboard({
    jobs: [
      jobWith(
        [jobEvent],
        { [jobEvent]: { status: "completed" } },
        "completed",
      ),
    ],
    pending_events: [pendingEvent],
    warnings: [],
  });
  const copyButton = (card) =>
    descendants(card).find((node) => node.tagName === "button");

  for (const card of [
    nodes.get("lane-done-items").children[0],
    nodes.get("lane-waiting-items").children[0],
  ]) {
    const button = copyButton(card);
    assert.ok(button);
    assert.equal(button.type, "button");
    assert.equal(
      button.attributes["aria-label"],
      "Copiar nome da pasta do evento",
    );
  }
});

test("copia o nome literal da pasta e anuncia sucesso", async () => {
  const eventName = "2026_12_23_09_00_reuniao_<img src=x onerror=alert(1)>";
  const copiedValues = [];
  const nodes = await runDashboard(
    {
      jobs: [
        jobWith(
          [eventName],
          { [eventName]: { status: "completed" } },
          "completed",
        ),
      ],
      pending_events: [],
      warnings: [],
    },
    [],
    {
      clipboard: {
        async writeText(value) {
          copiedValues.push(value);
        },
      },
    },
  );
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find((node) => node.tagName === "button");

  await button.dispatchAsync("click");

  assert.deepEqual(copiedValues, [eventName]);
  assert.equal(
    descendants(card).find((node) => node.attributes.role === "status")
      .textContent,
    "Nome da pasta copiado.",
  );
});

test("informa falha quando a API de clipboard está indisponível", async () => {
  const event = "2026_12_23_09_00_clipboard_indisponivel";
  const nodes = await runDashboard({
    jobs: [jobWith([event], { [event]: { status: "completed" } }, "completed")],
    pending_events: [],
    warnings: [],
  });
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find((node) => node.tagName === "button");

  await button.dispatchAsync("click");

  assert.equal(
    descendants(card).find((node) => node.attributes.role === "status")
      .textContent,
    "Não foi possível copiar o nome da pasta.",
  );
});

test("informa falha quando o navegador rejeita a cópia", async () => {
  const event = "2026_12_23_09_00_clipboard_recusado";
  const nodes = await runDashboard(
    {
      jobs: [jobWith([event], { [event]: { status: "completed" } }, "completed")],
      pending_events: [],
      warnings: [],
    },
    [],
    {
      clipboard: {
        async writeText() {
          throw new Error("clipboard permission denied");
        },
      },
    },
  );
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find((node) => node.tagName === "button");

  await button.dispatchAsync("click");

  assert.equal(
    descendants(card).find((node) => node.attributes.role === "status")
      .textContent,
    "Não foi possível copiar o nome da pasta.",
  );
});

test("botão continua copiando depois de uma atualização do painel", async () => {
  const event = "2026_12_23_09_00_copia_apos_poll";
  const copiedValues = [];
  const nodes = await runDashboard(
    {
      jobs: [jobWith([event], { [event]: { status: "completed" } }, "completed")],
      pending_events: [],
      warnings: [],
    },
    [],
    {
      clipboard: {
        async writeText(value) {
          copiedValues.push(value);
        },
      },
    },
  );

  await nodes.refresh();
  const card = nodes.get("lane-done-items").children[0];
  const button = descendants(card).find((node) => node.tagName === "button");
  await button.dispatchAsync("click");

  assert.deepEqual(copiedValues, [event]);
});

test("agrupa eventos de todas as etapas em suas colunas Kanban", async () => {
  const events = {
    queued: "2026_12_21_08_00_queued",
    running: "2026_12_21_08_10_running",
    transcrever: "2026_12_21_08_20_transcrever",
    diarizar: "2026_12_21_08_30_diarizar",
    tratar: "2026_12_21_08_40_tratar_falantes",
    notas: "2026_12_21_08_50_notas",
    review: "2026_12_21_09_00_review",
    completed: "2026_12_21_09_10_completed",
    partial: "2026_12_21_09_20_partial",
    failed: "2026_12_21_09_30_failed",
    interrupted: "2026_12_21_09_40_interrupted",
  };
  const states = {
    [events.queued]: { status: "queued" },
    [events.running]: { status: "running" },
    [events.transcrever]: { current_stage: "transcrever" },
    [events.diarizar]: { current_stage: "diarizar" },
    [events.tratar]: { current_stage: "fundir" },
    [events.notas]: { current_stage: "notas" },
    [events.review]: { status: "awaiting_speaker_review" },
    [events.completed]: { status: "completed" },
    [events.partial]: { status: "completed_with_errors" },
    [events.failed]: { status: "failed", error: "Falha na geração de notas" },
    [events.interrupted]: { status: "interrupted" },
  };
  const nodes = await runDashboard({
    jobs: [jobWith(Object.values(events), states)],
    pending_events: [],
    warnings: [],
  });

  assert.equal(nodes.get("lane-waiting-count").textContent, "1");
  assert.equal(nodes.get("lane-active-count").textContent, "5");
  assert.equal(nodes.get("lane-review-count").textContent, "1");
  assert.equal(nodes.get("lane-done-count").textContent, "1");
  assert.equal(nodes.get("lane-attention-count").textContent, "3");
  assert.match(textOf(nodes.get("lane-active-items")), /Transcrevendo áudio/);
  assert.match(textOf(nodes.get("lane-review-items")), /Aguardando revisão de falantes/);
  assert.match(textOf(nodes.get("lane-attention-items")), /Falha na geração de notas/);
});

test("separa eventos mistos do mesmo job e mantém etapa, erro e artefatos", async () => {
  const completed = "2026_12_18_09_30_daily_produto";
  const failed = "2026_12_17_15_00_revisao_orcamento";
  const nodes = await runDashboard({
    jobs: [
      jobWith(
        [completed, failed],
        {
          [completed]: { status: "completed" },
          [failed]: { status: "failed", error: "Modelo indisponível" },
        },
        "running",
        {
          [completed]: {
            transcricao: "/api/jobs/job-kanban-1/events/daily/artifacts/transcricao",
            notas: "/api/jobs/job-kanban-1/events/daily/artifacts/notas",
          },
        },
      ),
    ],
    pending_events: [],
    warnings: [],
  });

  assert.equal(nodes.get("lane-done-items").children.length, 1);
  assert.equal(nodes.get("lane-attention-items").children.length, 1);
  const completedCard = nodes.get("lane-done-items").children[0];
  const attentionCard = nodes.get("lane-attention-items").children[0];
  assert.match(textOf(completedCard), /daily produto/);
  assert.match(textOf(completedCard), /18\/12 · 09:30/);
  assert.equal(
    descendants(completedCard).filter(
      (node) =>
        node.tagName === "button" &&
        ["Abrir transcrição", "Abrir notas"].includes(node.textContent),
    ).length,
    2,
  );
  assert.match(textOf(attentionCard), /revisao orcamento/);
  assert.match(textOf(attentionCard), /Modelo indisponível/);
  assert.match(textOf(attentionCard), /job-kanban-1/);
});

test("filtros de jobs não removem pending_events do quadro", async () => {
  const pending = "2026_12_22_09_00_evento_pendente";
  const queued = "2026_12_21_10_30_evento_na_fila";
  const nodes = await runDashboard({
    jobs: [jobWith([queued], { [queued]: { status: "queued" } })],
    pending_events: [pending],
    warnings: [],
  }, ["completed"]);

  assert.equal(nodes.get("lane-waiting-count").textContent, "1");
  assert.match(textOf(nodes.get("lane-waiting-items")), /evento pendente/);
  assert.doesNotMatch(textOf(nodes.get("lane-waiting-items")), /evento na fila/);
});

test("não duplica pendência cujo job falho já está visível em Com atenção", async () => {
  const failed = "2026_12_21_14_00_entrevista_falha";
  const nodes = await runDashboard({
    jobs: [
      jobWith(
        [failed],
        { [failed]: { status: "failed", error: "Modelo indisponível" } },
        "failed",
      ),
    ],
    pending_events: [failed],
    warnings: [],
  });

  assert.equal(nodes.get("lane-waiting-count").textContent, "0");
  assert.equal(nodes.get("lane-attention-count").textContent, "1");
  assert.match(textOf(nodes.get("lane-attention-items")), /entrevista falha/);
});

test("mantém em Aguardando pendência do job falho ocultado por filtro", async () => {
  const failed = "2026_12_21_14_00_entrevista_falha";
  const nodes = await runDashboard({
    jobs: [
      jobWith(
        [failed],
        { [failed]: { status: "failed", error: "Modelo indisponível" } },
        "failed",
      ),
    ],
    pending_events: [failed],
    warnings: [],
  }, ["completed"]);

  assert.equal(nodes.get("lane-waiting-count").textContent, "1");
  assert.equal(nodes.get("lane-attention-count").textContent, "0");
  assert.match(textOf(nodes.get("lane-waiting-items")), /entrevista falha/);
});

test("renderiza uma pasta uma vez com o estado do job atualizado mais recentemente", async () => {
  const event = "2026_12_04_13_15_Checkpoint_Raltton";
  const jobs = [
    jobWith(
      [event],
      {
        [event]: {
          status: "completed",
          updated_at: "2026-12-07T09:53:30-03:00",
        },
      },
      "completed",
      {},
      "job-older-completed",
    ),
    jobWith(
      [event],
      {
        [event]: {
          status: "failed",
          current_stage: "revisar_falantes",
          updated_at: "2026-12-08T12:11:12-03:00",
        },
      },
      "failed",
      {},
      "job-failed",
    ),
    jobWith(
      [event],
      {
        [event]: {
          status: "completed",
          updated_at: "2026-12-08T13:47:09-03:00",
        },
      },
      "completed",
      {},
      "job-latest-completed",
    ),
  ];
  const nodes = await runDashboard({
    jobs,
    pending_events: [],
    warnings: [],
  });

  assert.equal(nodes.get("lane-active-count").textContent, "0");
  assert.equal(nodes.get("lane-done-count").textContent, "1");
  assert.equal(nodes.get("lane-attention-count").textContent, "0");
  assert.match(
    textOf(nodes.get("lane-done-items")),
    /job-latest-completed/,
  );

  const failedFilter = await runDashboard(
    {
      jobs,
      pending_events: [],
      warnings: [],
    },
    ["failed"],
  );
  assert.deepEqual(
    laneIds.map((lane) => failedFilter.get(`lane-${lane}-count`).textContent),
    ["0", "0", "0", "0", "0"],
  );
});

test("usa timestamps do job quando updated_at do evento falta ou empata", async () => {
  const event = "2026_12_04_13_15_Checkpoint_Raltton";
  const equalEventTimestamps = [
    {
      ...jobWith(
        [event],
        {
          [event]: {
            status: "completed",
            updated_at: "2026-12-08T12:11:12-03:00",
          },
        },
        "completed",
        {},
        "job-created-first",
      ),
      created_at: "2026-12-08T12:10:00-03:00",
    },
    {
      ...jobWith(
        [event],
        {
          [event]: {
            status: "interrupted",
            updated_at: "2026-12-08T12:11:12-03:00",
          },
        },
        "interrupted",
        {},
        "job-created-later",
      ),
      created_at: "2026-12-08T12:11:00-03:00",
    },
  ];
  const tied = await runDashboard({
    jobs: equalEventTimestamps,
    pending_events: [],
    warnings: [],
  });
  assert.equal(tied.get("lane-done-count").textContent, "0");
  assert.equal(tied.get("lane-attention-count").textContent, "1");
  assert.match(textOf(tied.get("lane-attention-items")), /job-created-later/);

  const missingEventTimestamp = await runDashboard({
    jobs: [
      {
        ...jobWith(
          [event],
          {
            [event]: {
              status: "completed",
              updated_at: "2026-12-08T12:11:12-03:00",
            },
          },
          "completed",
          {},
          "job-with-event-time",
        ),
        created_at: "2026-12-08T12:10:00-03:00",
      },
      {
        ...jobWith(
          [event],
          { [event]: { status: "failed" } },
          "completed_with_errors",
          {},
          "job-with-job-time",
        ),
        updated_at: "2026-12-08T12:12:00-03:00",
        created_at: "2026-12-08T12:11:00-03:00",
      },
    ],
    pending_events: [],
    warnings: [],
  });
  assert.equal(missingEventTimestamp.get("lane-done-count").textContent, "0");
  assert.equal(missingEventTimestamp.get("lane-attention-count").textContent, "1");
  assert.match(
    textOf(missingEventTimestamp.get("lane-attention-items")),
    /job-with-job-time/,
  );
});

test("mantém detalhes abertos entre polls até o usuário fechá-los", async () => {
  const event = "2026_12_04_13_15_Checkpoint_Raltton";
  const nodes = await runDashboard({
    jobs: [
      jobWith(
        [event],
        {
          [event]: {
            status: "completed",
            updated_at: "2026-12-08T13:47:09-03:00",
          },
        },
        "completed",
      ),
    ],
    pending_events: [],
    warnings: [],
  });

  let details = descendants(nodes.get("lane-done-items"))
    .find((node) => node.tagName === "details");
  details.open = true;
  details.dispatch("toggle");
  await nodes.refresh();
  details = descendants(nodes.get("lane-done-items"))
    .find((node) => node.tagName === "details");
  assert.equal(details.open, true);

  details.open = false;
  details.dispatch("toggle");
  await nodes.refresh();
  details = descendants(nodes.get("lane-done-items"))
    .find((node) => node.tagName === "details");
  assert.equal(details.open, false);
});

test("compacta metadados do job e evita repetir a etapa no cartão", async () => {
  const event = "2026_12_10_00_09_aula_de_ingles";
  const nodes = await runDashboard({
    jobs: [
      jobWith(
        [event],
        {
          [event]: {
            current_stage: "notas",
            updated_at: "2026-12-10T00:09:29-03:00",
            completed_stages: ["transcrever", "diarizar"],
          },
        },
      ),
    ],
    pending_events: [],
    warnings: [],
  });

  const card = nodes.get("lane-active-items").children[0];
  const cardText = textOf(card);
  const details = descendants(card).find((node) => node.tagName === "details");
  assert.equal((cardText.match(/Criando nota/g) || []).length, 1);
  assert.ok(details);
  assert.equal(details.children[0].tagName, "summary");
  assert.equal(details.children[0].textContent, "Detalhes do job");
  assert.equal(card.children.some((node) => node.className === "job-id"), false);
  assert.match(textOf(details), /job-kanban-1/);
  assert.match(textOf(details), /10\/12 · 00:09/);
  assert.match(textOf(details), /Transcrevendo áudio, Diarizando/);
});

test("colunas vazias e nomes longos ou sem data continuam legíveis", async () => {
  const unsafeLongName = "<img src=x onerror=alert(1)>_nome_muito_longo";
  const nodes = await runDashboard({
    jobs: [
      jobWith(
        [unsafeLongName],
        { [unsafeLongName]: { status: "completed" } },
        "completed",
      ),
    ],
    pending_events: [],
    warnings: [],
  });

  for (const lane of ["waiting", "active", "review", "attention"]) {
    assert.equal(nodes.get(`lane-${lane}-count`).textContent, "0");
    assert.match(textOf(nodes.get(`lane-${lane}-items`)), /Nenhum evento nesta etapa\./);
  }
  const done = nodes.get("lane-done-items");
  assert.match(textOf(done), /<img src=x onerror=alert\(1\)>_nome_muito_longo/);
  assert.equal(descendants(done).some((node) => node.tagName === "img"), false);
});
