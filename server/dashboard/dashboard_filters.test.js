const test = require("node:test");
const assert = require("node:assert/strict");

const {
  eventFilterStatus,
  filterJobs,
  parseEventDate,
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

test("filtra por data e mantém somente os eventos do dia", () => {
  const result = filterJobs([jobFixture()], {
    date: "2026-12-05",
    status: "",
  });

  assert.equal(result.length, 1);
  assert.deepEqual(result[0].events, [NOTES_EVENT]);
  assert.deepEqual(Object.keys(result[0].events_state), [NOTES_EVENT]);
  assert.deepEqual(Object.keys(result[0].artifacts_by_event), [NOTES_EVENT]);
});

test("filtra por etapa sem duplicar o job", () => {
  const result = filterJobs([jobFixture()], {
    date: "",
    status: "tratar_falantes",
  });

  assert.equal(result.length, 1);
  assert.deepEqual(result[0].events, [TRANSCRIBING_EVENT]);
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
    { date: "", status: "completed_with_errors" },
  );

  assert.equal(result.length, 1);
  assert.deepEqual(result[0].events, [TRANSCRIBING_EVENT, NOTES_EVENT]);
});
