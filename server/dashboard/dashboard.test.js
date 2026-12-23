const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const dashboardFilters = require("./dashboard_filters.js");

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
    attributes: {},
    addEventListener(type, callback) {
      const callbacks = listeners.get(type) || [];
      callbacks.push(callback);
      listeners.set(type, callbacks);
    },
    dispatch(type) {
      for (const callback of listeners.get(type) || []) {
        callback.call(this, { type, target: this });
      }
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
  };
}

const laneIds = [
  "waiting",
  "active",
  "review",
  "done",
  "attention",
];

async function runDashboard(payload, selectedStatuses = [], { clipboard } = {}) {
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
  };
  const window = {
    dashboardFilters,
    setInterval(callback) {
      intervalCallback = callback;
    },
  };
  const fetch = async () => ({
    ok: true,
    json: async () => payload,
  });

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
    descendants(completedCard).filter((node) => node.tagName === "a").length,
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
