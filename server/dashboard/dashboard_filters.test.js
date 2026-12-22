const test = require("node:test");
const assert = require("node:assert/strict");

const {
  eventFilterStatus,
  filterJobs,
  parseEventDate,
  relativeDateRange,
} = require("./dashboard_filters.js");

const TRANSCRIBING_EVENT = "2026_12_04_19_06_english_classes";
const NOTES_EVENT = "2026_12_05_19_06_english_classes";

function jobFixture(overrides = {}) {
  return {
    job_id: "job-1",
    status: "running",
    events: [TRANSCRIBING_EVENT, NOTES_EVENT],
    events_state: {
      [TRANSCRIBING_EVENT]: {
        status: "running",
        current_stage: "fundir",
      },
      [NOTES_EVENT]: {
        status: "running",
        current_stage: "notas",
      },
    },
    participants_by_event: {
      [TRANSCRIBING_EVENT]: ["Ana"],
      [NOTES_EVENT]: ["Bruno"],
    },
    artifacts_by_event: {
      [TRANSCRIBING_EVENT]: { transcricao: "/transcricao-1" },
      [NOTES_EVENT]: { notas: "/notas-1" },
    },
    ...overrides,
  };
}

test("extrai a data do prefixo completo do evento", () => {
  assert.equal(parseEventDate(TRANSCRIBING_EVENT), "2026-12-04");
});

test("recusa evento sem prefixo ou com data/hora inválida", () => {
  assert.equal(parseEventDate("english_classes"), "");
  assert.equal(parseEventDate("2026_13_04_19_06_invalid"), "");
  assert.equal(parseEventDate("2026_12_04_25_06_invalid"), "");
});

test("calcula sete dias inclusivos até a data local de referência", () => {
  assert.deepEqual(relativeDateRange(7, "days", "2026-12-13"), {
    dateFrom: "2026-12-07",
    dateTo: "2026-12-13",
  });
  assert.deepEqual(relativeDateRange(1, "days", "2026-12-13"), {
    dateFrom: "2026-12-13",
    dateTo: "2026-12-13",
  });
});

test("calcula semanas como blocos inclusivos de sete dias", () => {
  assert.deepEqual(relativeDateRange(1, "weeks", "2026-12-13"), {
    dateFrom: "2026-12-07",
    dateTo: "2026-12-13",
  });
  assert.deepEqual(relativeDateRange(2, "weeks", "2026-12-13"), {
    dateFrom: "2026-11-30",
    dateTo: "2026-12-13",
  });
});

test("subtrai mês de calendário e limita ao último dia do mês de destino", () => {
  assert.deepEqual(relativeDateRange(1, "months", "2026-03-31"), {
    dateFrom: "2026-02-28",
    dateTo: "2026-03-31",
  });
  assert.deepEqual(relativeDateRange(1, "months", "2024-03-31"), {
    dateFrom: "2024-02-29",
    dateTo: "2024-03-31",
  });
});

test("calcula dias em anos entre 0001 e 0099 sem deslocar o século", () => {
  assert.deepEqual(relativeDateRange(2, "days", "0099-01-01"), {
    dateFrom: "0098-12-31",
    dateTo: "0099-01-01",
  });
});

test("rejeita quantidade, unidade ou data de referência inválida", () => {
  for (const [amount, unit, today] of [
    [0, "days", "2026-12-13"],
    [1.5, "weeks", "2026-12-13"],
    [2, "years", "2026-12-13"],
    [1, "days", "2026-02-30"],
  ]) {
    assert.equal(relativeDateRange(amount, unit, today), null);
  }
});

test("aplica período relativo pelo mesmo filtro inclusivo de eventos", () => {
  const range = relativeDateRange(1, "days", "2026-12-05");
  const result = filterJobs([jobFixture()], {
    ...range,
    statuses: [],
  });

  assert.deepEqual(result[0].events, [NOTES_EVENT]);
});

test("traduz etapas do pipeline para os filtros do painel", () => {
  const job = jobFixture();
  const states = [
    ["transcrever", "transcrever"],
    ["diarizar", "diarizar"],
    ["fundir", "tratar_falantes"],
    ["mapear", "tratar_falantes"],
    ["alinhar", "tratar_falantes"],
    ["revisar_falantes", "tratar_falantes"],
    ["notas", "notas"],
  ];

  for (const [stage, expected] of states) {
    job.events_state[TRANSCRIBING_EVENT].current_stage = stage;
    assert.equal(eventFilterStatus(job, TRANSCRIBING_EVENT), expected);
  }
});

test("separa revisão de falantes aguardando confirmação", () => {
  const job = jobFixture({
    events_state: {
      [TRANSCRIBING_EVENT]: {
        status: "awaiting_speaker_review",
        current_stage: "revisar_falantes",
      },
    },
  });

  assert.equal(
    eventFilterStatus(job, TRANSCRIBING_EVENT),
    "awaiting_speaker_review",
  );
});

test("status terminal prevalece sobre uma etapa antiga do evento", () => {
  const job = jobFixture({
    events_state: {
      [TRANSCRIBING_EVENT]: {
        status: "failed",
        current_stage: "revisar_falantes",
      },
    },
  });

  assert.equal(eventFilterStatus(job, TRANSCRIBING_EVENT), "failed");
});

test("filtra por intervalo inclusivo e mantém somente os eventos do período", () => {
  const result = filterJobs([jobFixture()], {
    dateFrom: "2026-12-04",
    dateTo: "2026-12-05",
    statuses: [],
  });

  assert.equal(result.length, 1);
  assert.deepEqual(result[0].events, [TRANSCRIBING_EVENT, NOTES_EVENT]);
  assert.deepEqual(Object.keys(result[0].events_state), [
    TRANSCRIBING_EVENT,
    NOTES_EVENT,
  ]);
  assert.deepEqual(Object.keys(result[0].artifacts_by_event), [
    TRANSCRIBING_EVENT,
    NOTES_EVENT,
  ]);
});

test("aceita limite inferior aberto e exclui datas inválidas", () => {
  const invalidEvent = "2026_13_05_19_06_invalid";
  const job = jobFixture({ events: [invalidEvent, TRANSCRIBING_EVENT, NOTES_EVENT] });

  const result = filterJobs([job], { dateFrom: "2026-12-05", dateTo: "", statuses: [] });

  assert.deepEqual(result[0].events, [NOTES_EVENT]);
});

test("aceita limite superior aberto", () => {
  const result = filterJobs([jobFixture()], {
    dateFrom: "",
    dateTo: "2026-12-04",
    statuses: [],
  });

  assert.deepEqual(result[0].events, [TRANSCRIBING_EVENT]);
});

test("intervalo invertido não retorna eventos", () => {
  const result = filterJobs([jobFixture()], {
    dateFrom: "2026-12-06",
    dateTo: "2026-12-04",
    statuses: [],
  });

  assert.deepEqual(result, []);
});

test("filtra por vários status combinados com OR sem duplicar o job", () => {
  const result = filterJobs([jobFixture()], {
    dateFrom: "",
    dateTo: "",
    statuses: ["tratar_falantes", "notas"],
  });

  assert.equal(result.length, 1);
  assert.deepEqual(result[0].events, [TRANSCRIBING_EVENT, NOTES_EVENT]);
});

test("filtra status agregado de concluído parcialmente", () => {
  const result = filterJobs(
    [
      jobFixture({
        status: "completed_with_errors",
        events_state: {
          [TRANSCRIBING_EVENT]: { status: "completed" },
          [NOTES_EVENT]: { status: "failed" },
        },
      }),
    ],
    { dateFrom: "", dateTo: "", statuses: ["completed_with_errors"] },
  );

  assert.equal(result.length, 1);
  assert.deepEqual(result[0].events, [TRANSCRIBING_EVENT, NOTES_EVENT]);
});

test("combina status agregado e status de etapa com OR", () => {
  const result = filterJobs(
    [
      jobFixture({
        status: "completed_with_errors",
        events_state: {
          [TRANSCRIBING_EVENT]: { status: "completed" },
          [NOTES_EVENT]: { status: "failed", current_stage: "notas" },
        },
      }),
    ],
    {
      dateFrom: "",
      dateTo: "",
      statuses: ["notas", "completed_with_errors"],
    },
  );

  assert.equal(result.length, 1);
  assert.deepEqual(result[0].events, [TRANSCRIBING_EVENT, NOTES_EVENT]);
});

test("combina data e múltiplos status com AND e restringe dados por evento", () => {
  const job = jobFixture();
  const result = filterJobs([job], {
    dateFrom: "2026-12-05",
    dateTo: "2026-12-05",
    statuses: ["tratar_falantes", "notas"],
  });

  assert.deepEqual(result[0].events, [NOTES_EVENT]);
  assert.deepEqual(Object.keys(result[0].events_state), [NOTES_EVENT]);
  assert.deepEqual(Object.keys(result[0].participants_by_event), [NOTES_EVENT]);
  assert.deepEqual(Object.keys(result[0].artifacts_by_event), [NOTES_EVENT]);
});
