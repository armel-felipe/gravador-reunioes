const POLL_INTERVAL_MS = 3000;
const stateLabels = {
  pending: "Pendente",
  queued: "Na fila",
  running: "Processando",
  transcrever: "Transcrevendo áudio",
  diarizar: "Diarizando",
  tratar_falantes: "Tratando falantes",
  awaiting_speaker_review: "Aguardando revisão de falantes",
  notas: "Criando nota",
  completed: "Concluído",
  completed_with_errors: "Concluído parcialmente",
  failed: "Falhou",
  interrupted: "Interrompido",
};

const dashboardFilters = window.dashboardFilters;
const laneElements = Object.fromEntries(
  ["waiting", "active", "review", "done", "attention"].map((lane) => [
    lane,
    {
      count: document.querySelector(`#lane-${lane}-count`),
      items: document.querySelector(`#lane-${lane}-items`),
    },
  ]),
);
const warningsElement = document.querySelector("#warnings");
const connectionElement = document.querySelector("#connection-status");
const updatedElement = document.querySelector("#last-updated");
const refreshElement = document.querySelector("#refresh");
const retentionDaysElement = document.querySelector("#retention-days");
const cleanAudioElement = document.querySelector("#clean-audio");
const retentionStatusElement = document.querySelector("#retention-status");
const deleteDialogElement = document.querySelector("#delete-event-dialog");
const deleteEventNameElement = document.querySelector("#delete-event-name");
const deleteConfirmationElement = document.querySelector("#delete-confirmation");
const confirmDeleteEventElement = document.querySelector("#confirm-delete-event");
const cancelDeleteEventElement = document.querySelector("#cancel-delete-event");
const deleteEventErrorElement = document.querySelector("#delete-event-error");
const deleteEventStatusElement = document.querySelector("#delete-event-status");
const periodFilterElement = document.querySelector("#period-filter");
const periodSummaryElement = document.querySelector("#period-summary");
const periodAmountElement = document.querySelector("#period-amount");
const periodUnitElement = document.querySelector("#period-unit");
const periodFromElement = document.querySelector("#period-from");
const periodToElement = document.querySelector("#period-to");
const periodErrorElement = document.querySelector("#period-error");
const statusFilterElement = document.querySelector("#status-filter");
const statusSummaryElement = document.querySelector("#status-filter-summary");

let hasRenderedBoard = false;
let requestSequence = 0;
let activeController = null;
let lastJobs = [];
let lastPendingEvents = [];
const expandedDetails = new Set();
let dateFrom = "";
let dateTo = "";
let hasRetentionDefault = false;
let cleanupInFlight = false;
let pendingDeletionEvent = null;
let deletionTrigger = null;
let deletionInFlight = false;

const deletionBlockedStatuses = new Set([
  "queued",
  "running",
  "transcrever",
  "diarizar",
  "tratar_falantes",
  "notas",
  "awaiting_speaker_review",
]);

function text(value) {
  return value === null || value === undefined ? "" : String(value);
}

function element(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content !== undefined) node.textContent = content;
  return node;
}

function renderWarnings(warnings) {
  warningsElement.replaceChildren();
  if (!warnings || warnings.length === 0) {
    warningsElement.hidden = true;
    return;
  }
  warningsElement.hidden = false;
  warningsElement.append(element("strong", "", "Dados incompletos"));
  const list = element("ul");
  warnings.forEach((warning) => list.append(element("li", "", warning)));
  warningsElement.append(list);
}

function eventPresentation(eventName) {
  if (typeof eventName !== "string") {
    return { title: "Evento sem nome", dateTime: "" };
  }
  const match =
    /^(\d{4})_(\d{2})_(\d{2})_(\d{2})_(\d{2})_(.+)$/.exec(eventName);
  if (!match) return { title: eventName, dateTime: "" };

  const [, year, month, day, hour, minute, name] = match;
  const isoDateTime = `${year}-${month}-${day}T${hour}:${minute}:00Z`;
  const parsed = new Date(isoDateTime);
  if (
    !Number.isFinite(parsed.getTime()) ||
    parsed.toISOString().slice(0, 16) !== isoDateTime.slice(0, 16)
  ) {
    return { title: eventName, dateTime: "" };
  }
  return {
    title: name.replaceAll("_", " "),
    dateTime: `${day}/${month} · ${hour}:${minute}`,
  };
}

function formatUpdateTime(value) {
  const raw = text(value);
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(raw);
  if (!match) return raw;
  const [, , month, day, hour, minute] = match;
  return `${day}/${month} · ${hour}:${minute}`;
}

function laneForStatus(status) {
  if (status === "queued") return "waiting";
  if (
    ["running", "transcrever", "diarizar", "tratar_falantes", "notas"]
      .includes(status)
  ) {
    return "active";
  }
  if (status === "awaiting_speaker_review") return "review";
  if (status === "completed") return "done";
  return "attention";
}

function renderArtifacts(container, artifacts) {
  if (!artifacts) return;
  const links = element("div", "links");
  const artifactActions = [
    ["transcricao", "Abrir transcrição"],
    ["notas", "Abrir notas"],
  ];
  artifactActions.forEach(([artifact, label]) => {
    if (!artifacts[artifact]) return;
    const button = element("button", "artifact-open-button", label);
    button.type = "button";
    const status = element("span", "artifact-open-status");
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    button.addEventListener("click", async () => {
      button.disabled = true;
      status.textContent = "Abrindo no aplicativo padrão…";
      try {
        const response = await fetch(`${artifacts[artifact]}/open`, {
          method: "POST",
        });
        if (!response.ok) throw new Error("abertura recusada");
        status.textContent = "Solicitação de abertura enviada.";
      } catch {
        status.className = "artifact-open-status error";
        status.textContent = "Não foi possível abrir este arquivo.";
      } finally {
        button.disabled = false;
      }
    });
    const action = element("div", "artifact-action");
    action.append(button, status);
    links.append(action);
  });
  if (links.childElementCount) container.append(links);
}

function createTrashIcon() {
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("fill", "none");
  icon.setAttribute("stroke", "currentColor");
  icon.setAttribute("stroke-width", "1.7");
  icon.setAttribute("stroke-linecap", "round");
  icon.setAttribute("stroke-linejoin", "round");
  icon.setAttribute("aria-hidden", "true");
  const lid = document.createElementNS("http://www.w3.org/2000/svg", "path");
  lid.setAttribute("d", "M4 7h16M9 7V4h6v3m-9 0 1 13h10l1-13");
  const lines = document.createElementNS("http://www.w3.org/2000/svg", "path");
  lines.setAttribute("d", "M10 11v5m4-5v5");
  icon.append(lid, lines);
  return icon;
}

function openDeleteEventDialog(eventName, trigger) {
  pendingDeletionEvent = eventName;
  deletionTrigger = trigger;
  deletionInFlight = false;
  deleteEventNameElement.textContent = eventName;
  deleteConfirmationElement.value = "";
  deleteConfirmationElement.disabled = false;
  deleteEventErrorElement.hidden = true;
  deleteEventErrorElement.textContent = "";
  deleteEventStatusElement.hidden = true;
  deleteEventStatusElement.textContent = "";
  cancelDeleteEventElement.disabled = false;
  confirmDeleteEventElement.disabled = true;
  deleteDialogElement.showModal();
  deleteConfirmationElement.focus();
}

function clearDeleteEventDialog() {
  pendingDeletionEvent = null;
  deleteConfirmationElement.value = "";
  deleteConfirmationElement.disabled = false;
  deleteEventErrorElement.hidden = true;
  deleteEventErrorElement.textContent = "";
  confirmDeleteEventElement.disabled = true;
  cancelDeleteEventElement.disabled = false;
}

function closeDeleteEventDialog() {
  clearDeleteEventDialog();
  if (deleteDialogElement.open) deleteDialogElement.close();
  if (deletionTrigger?.isConnected) {
    deletionTrigger.focus();
  } else {
    refreshElement.focus();
  }
  deletionTrigger = null;
}

function updateDeleteConfirmationState() {
  confirmDeleteEventElement.disabled =
    deletionInFlight || deleteConfirmationElement.value !== "EXCLUIR";
}

async function confirmDeleteEvent() {
  if (
    deletionInFlight ||
    !pendingDeletionEvent ||
    deleteConfirmationElement.value !== "EXCLUIR"
  ) {
    return;
  }
  const eventName = pendingDeletionEvent;
  deletionInFlight = true;
  confirmDeleteEventElement.disabled = true;
  cancelDeleteEventElement.disabled = true;
  deleteConfirmationElement.disabled = true;
  deleteEventErrorElement.hidden = true;

  try {
    const response = await fetch(
      `/api/events/${encodeURIComponent(eventName)}/delete`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirmation: "EXCLUIR" }),
      },
    );
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    pendingDeletionEvent = null;
    deleteDialogElement.close();
    deletionTrigger = null;
    deleteEventStatusElement.hidden = false;
    deleteEventStatusElement.textContent =
      `A pasta do evento ${eventName} foi excluída permanentemente.`;
    await refresh();
    refreshElement.focus();
  } catch {
    deleteEventErrorElement.textContent =
      "Não foi possível concluir a exclusão. Verifique o estado do evento e tente novamente.";
    deleteEventErrorElement.hidden = false;
    deleteEventErrorElement.focus();
  } finally {
    deletionInFlight = false;
    if (pendingDeletionEvent) {
      deleteConfirmationElement.disabled = false;
      cancelDeleteEventElement.disabled = false;
      updateDeleteConfirmationState();
    }
  }
}

function renderEventCard(job, eventName, status) {
  const eventState = (job?.events_state || {})[eventName] || {};
  const artifacts = (job?.artifacts_by_event || {})[eventName];
  const presentation = eventPresentation(eventName);
  const card = element("li", "event-card");
  const head = element("div", "event-card-head");
  head.append(element("h3", "event-title", presentation.title));
  head.append(
    element(
      "span",
      `state ${status}`,
      stateLabels[status] || "Status desconhecido",
    ),
  );
  card.append(head);

  if (eventState.audio_retention?.status === "removed") {
    card.append(
      element(
        "div",
        "audio-retention-state",
        "Áudio removido · notas preservadas",
      ),
    );
  }
  if (presentation.dateTime) {
    card.append(element("div", "detail event-date", presentation.dateTime));
  }
  if (status === "pending") {
    card.append(element("div", "stage", "Sem processamento ativo"));
  }
  const error = eventState.error || job?.error;
  if (error) card.append(element("div", "error", error));

  const metadata = [["Pasta do evento", eventName]];
  if (job?.job_id) metadata.push(["ID do job", job.job_id]);
  if (eventState.updated_at) {
    metadata.push(["Atualizado", formatUpdateTime(eventState.updated_at)]);
  }
  if (Array.isArray(eventState.completed_stages)) {
    const stages = eventState.completed_stages
      .filter((stage) => typeof stage === "string")
      .map((stage) => stateLabels[stage] || stage.replaceAll("_", " "));
    if (stages.length) metadata.push(["Etapas concluídas", stages.join(", ")]);
  }
  if (metadata.length) {
    const details = element("details", "card-details");
    details.open = expandedDetails.has(eventName);
    details.addEventListener("toggle", () => {
      if (details.open) {
        expandedDetails.add(eventName);
      } else {
        expandedDetails.delete(eventName);
      }
    });
    details.append(element("summary", "details-toggle", "Detalhes do job"));
    const list = element("dl", "detail-list");
    metadata.forEach(([label, value]) => {
      const detailValue = element("dd", "detail-value", value);
      if (label === "Pasta do evento") {
        detailValue.className = "detail-value event-folder-value";
        detailValue.replaceChildren();
        detailValue.append(element("span", "event-folder-name", value));

        const copyButton = element("button", "copy-folder-button");
        copyButton.type = "button";
        copyButton.setAttribute(
          "aria-label",
          "Copiar nome da pasta do evento",
        );
        copyButton.title = "Copiar nome da pasta do evento";
        const copyStatus = element("span", "copy-folder-status");
        copyStatus.setAttribute("role", "status");
        copyStatus.setAttribute("aria-live", "polite");
        copyStatus.setAttribute("aria-atomic", "true");
        copyButton.addEventListener("click", async () => {
          try {
            if (typeof navigator?.clipboard?.writeText !== "function") {
              throw new Error("clipboard indisponível");
            }
            await navigator.clipboard.writeText(eventName);
            copyStatus.className = "copy-folder-status copied";
            copyStatus.textContent = "Nome da pasta copiado.";
          } catch {
            copyStatus.className = "copy-folder-status error";
            copyStatus.textContent = "Não foi possível copiar o nome da pasta.";
          }
        });
        detailValue.append(copyButton, copyStatus);
      }
      list.append(element("dt", "detail-label", label), detailValue);
    });
    details.append(list);
    card.append(details);
  }
  renderArtifacts(card, artifacts);
  const blockingStatus = deletionBlockedStatuses.has(status)
    ? status
    : job?.status;
  const deletionBlocked =
    deletionBlockedStatuses.has(status)
    || deletionBlockedStatuses.has(job?.status);
  const deletionReason = blockingStatus === "awaiting_speaker_review"
    ? "aguardando revisão de falantes"
    : blockingStatus === "queued"
      ? "na fila"
      : "em processamento";
  const deleteButton = element("button", "delete-event-button");
  deleteButton.type = "button";
  deleteButton.disabled = deletionBlocked;
  deleteButton.title = deletionBlocked
    ? `Não é possível excluir enquanto o evento estiver ${deletionReason}.`
    : `Excluir pasta do evento ${eventName}`;
  deleteButton.setAttribute(
    "aria-label",
    deletionBlocked
      ? `A pasta do evento ${eventName} não pode ser excluída enquanto estiver ${deletionReason}.`
      : `Excluir pasta do evento ${eventName}`,
  );
  deleteButton.append(createTrashIcon());
  if (!deletionBlocked) {
    deleteButton.addEventListener("click", () =>
      openDeleteEventDialog(eventName, deleteButton),
    );
  }
  const actions = element("div", "event-card-actions");
  actions.append(deleteButton);
  card.append(actions);
  return card;
}

function renderBoard(jobs, pendingEvents) {
  const cardsByLane = {
    waiting: [],
    active: [],
    review: [],
    done: [],
    attention: [],
  };
  const safeJobs = Array.isArray(jobs) ? jobs : [];
  const visibleJobEvents = new Set(
    safeJobs.flatMap((job) =>
      (Array.isArray(job.events) ? job.events : [])
        .filter((eventName) => typeof eventName === "string"),
    ),
  );
  const safePendingEvents = Array.isArray(pendingEvents)
    ? pendingEvents.filter((event) => typeof event === "string")
    : [];
  safePendingEvents.forEach((eventName) => {
    if (visibleJobEvents.has(eventName)) return;
    cardsByLane.waiting.push(renderEventCard(null, eventName, "pending"));
  });

  safeJobs.forEach((job) => {
    const events = Array.isArray(job.events) ? job.events : [];
    events.forEach((eventName) => {
      if (typeof eventName !== "string") return;
      const status = dashboardFilters.eventFilterStatus(job, eventName);
      const lane = laneForStatus(status);
      cardsByLane[lane].push(renderEventCard(job, eventName, status));
    });
  });

  Object.entries(cardsByLane).forEach(([lane, cards]) => {
    const { count, items } = laneElements[lane];
    count.textContent = String(cards.length);
    items.replaceChildren(
      ...(cards.length
        ? cards
        : [element("li", "empty", "Nenhum evento nesta etapa.")]),
    );
  });
  hasRenderedBoard = true;
}

function dateLabel(value) {
  if (!value) return "";
  const [year, month, day] = value.split("-");
  return `${day}/${month}/${year}`;
}

function customPeriodLabel(dateFrom, dateTo) {
  if (dateFrom && dateTo) {
    return `Período: ${dateLabel(dateFrom)}–${dateLabel(dateTo)}`;
  }
  if (dateFrom) return `Período: desde ${dateLabel(dateFrom)}`;
  if (dateTo) return `Período: até ${dateLabel(dateTo)}`;
  return "Período: todo o período";
}

function applyPeriodRange(range, label) {
  dateFrom = range.dateFrom;
  dateTo = range.dateTo;
  periodFromElement.value = dateFrom;
  periodToElement.value = dateTo;
  periodSummaryElement.textContent = label;
  periodErrorElement.hidden = true;
  periodFilterElement.open = false;
  periodSummaryElement.focus();
  renderFilteredJobs();
}

function applyRelativePeriod() {
  if (!periodAmountElement.reportValidity()) return;
  const amount = Number(periodAmountElement.value);
  const unit = periodUnitElement.value;
  const range = dashboardFilters.relativeDateRange(amount, unit);
  if (!range) {
    periodErrorElement.textContent = "Informe um período válido.";
    periodErrorElement.hidden = false;
    return;
  }

  const unitLabel = {
    days: amount === 1 ? "dia" : "dias",
    weeks: amount === 1 ? "semana" : "semanas",
    months: amount === 1 ? "mês" : "meses",
  }[unit];
  const prefix = amount === 1
    ? unit === "days"
      ? "Último"
      : "Última"
    : "Últimos";
  applyPeriodRange(range, `Período: ${prefix} ${amount} ${unitLabel}`);
}

function applyCustomPeriod() {
  const range = {
    dateFrom: periodFromElement.value,
    dateTo: periodToElement.value,
  };
  if (range.dateFrom && range.dateTo && range.dateFrom > range.dateTo) {
    periodErrorElement.textContent =
      "A data inicial não pode ser posterior à data final.";
    periodErrorElement.hidden = false;
    return;
  }
  applyPeriodRange(range, customPeriodLabel(range.dateFrom, range.dateTo));
}

function renderFilteredBoard() {
  const statuses = [
    ...statusFilterElement.querySelectorAll('input[type="checkbox"]:checked'),
  ].map((checkbox) => checkbox.value);
  statusSummaryElement.textContent = statuses.length
    ? `Status: ${statuses.length} selecionado${statuses.length === 1 ? "" : "s"}`
    : "Status: todos";
  renderBoard(
    dashboardFilters.filterJobs(dashboardFilters.latestJobsByEvent(lastJobs), {
      dateFrom,
      dateTo,
      statuses,
    }),
    lastPendingEvents,
  );
}

function setConnection(kind, label) {
  connectionElement.className = `connection ${kind}`;
  connectionElement.textContent = label;
}

async function refresh() {
  const requestId = ++requestSequence;
  if (activeController) activeController.abort();
  const controller = new AbortController();
  activeController = controller;
  try {
    const response = await fetch("/api/jobs", {
      cache: "no-store",
      signal: controller.signal,
    });
    if (requestId !== requestSequence) return;
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    if (requestId !== requestSequence) return;
    if (
      !hasRetentionDefault &&
      retentionDaysElement.value === "" &&
      Number.isInteger(payload.audio_retention_days) &&
      payload.audio_retention_days >= 1 &&
      payload.audio_retention_days <= 9999
    ) {
      retentionDaysElement.value = String(payload.audio_retention_days);
    }
    hasRetentionDefault = true;
    renderWarnings(payload.warnings || []);
    lastPendingEvents = Array.isArray(payload.pending_events)
      ? payload.pending_events
      : [];
    lastJobs = Array.isArray(payload.jobs) ? payload.jobs : [];
    renderFilteredBoard();
    updatedElement.textContent = `Última atualização: ${new Date().toLocaleTimeString()}`;
    setConnection("ok", "Online");
  } catch (error) {
    if (error.name === "AbortError" || requestId !== requestSequence) return;
    setConnection("error", "API indisponível");
    if (!hasRenderedBoard) {
      updatedElement.textContent =
        "Não foi possível carregar os eventos. Tentando novamente…";
    }
  } finally {
    if (activeController === controller) activeController = null;
  }
}

function setRetentionStatus(message, role = "status") {
  retentionStatusElement.hidden = false;
  retentionStatusElement.setAttribute("role", role);
  retentionStatusElement.className =
    role === "alert" ? "retention-status error" : "retention-status";
  retentionStatusElement.textContent = message;
}

deleteEventErrorElement.hidden = true;
deleteEventStatusElement.hidden = true;
deleteDialogElement.addEventListener("cancel", (event) => {
  if (deletionInFlight) {
    event.preventDefault();
    return;
  }
  event.preventDefault();
  closeDeleteEventDialog();
});
deleteConfirmationElement.addEventListener(
  "input",
  updateDeleteConfirmationState,
);
cancelDeleteEventElement.addEventListener("click", closeDeleteEventDialog);
confirmDeleteEventElement.addEventListener("click", confirmDeleteEvent);

async function removeEligibleAudio() {
  if (cleanupInFlight) return;
  const days = Number(retentionDaysElement.value);
  if (
    retentionDaysElement.value.trim() === "" ||
    !Number.isInteger(days) ||
    days < 1 ||
    days > 9999
  ) {
    setRetentionStatus("Informe um número inteiro entre 1 e 9999 dias.", "alert");
    retentionDaysElement.focus();
    return;
  }
  if (
    !window.confirm(
      `Remover os áudios com mais de ${days} dias que já têm transcrição diarizada e notas?`,
    )
  ) {
    return;
  }

  cleanupInFlight = true;
  cleanAudioElement.disabled = true;
  retentionDaysElement.disabled = true;
  setRetentionStatus(`Verificando áudios com mais de ${days} dias…`);
  try {
    const response = await fetch("/api/audio/retention", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ days }),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const report = await response.json();
    const removedEvents = Array.isArray(report.removed_events)
      ? report.removed_events.length
      : 0;
    const removedFiles = Array.isArray(report.removed_files)
      ? report.removed_files.length
      : 0;
    const ignoredEvents = Array.isArray(report.ignored_events)
      ? report.ignored_events.length
      : 0;
    const eventSummary = removedEvents === 1
      ? "1 evento"
      : `${removedEvents} eventos`;
    const fileSummary = removedFiles === 1
      ? "1 arquivo"
      : `${removedFiles} arquivos`;
    const ignoredSummary = ignoredEvents === 1
      ? "1 evento preservado"
      : `${ignoredEvents} eventos preservados`;
    setRetentionStatus(
      `Limpeza concluída: ${eventSummary}, ${fileSummary} apagados; ${ignoredSummary}.`,
    );
    await refresh();
  } catch {
    setRetentionStatus(
      "Não foi possível concluir a limpeza. Verifique a conexão e tente novamente.",
      "alert",
    );
  } finally {
    cleanupInFlight = false;
    cleanAudioElement.disabled = false;
    retentionDaysElement.disabled = false;
  }
}

refreshElement.addEventListener("click", refresh);
cleanAudioElement.addEventListener("click", removeEligibleAudio);
document
  .querySelector("#apply-relative-period")
  .addEventListener("click", applyRelativePeriod);
document
  .querySelector("#apply-custom-period")
  .addEventListener("click", applyCustomPeriod);
document.querySelector("#clear-period").addEventListener("click", () =>
  applyPeriodRange({ dateFrom: "", dateTo: "" }, "Período: todo o período"),
);
periodFromElement.addEventListener("input", () => {
  periodErrorElement.hidden = true;
});
periodToElement.addEventListener("input", () => {
  periodErrorElement.hidden = true;
});
statusFilterElement.addEventListener("change", renderFilteredBoard);
refresh();
window.setInterval(refresh, POLL_INTERVAL_MS);
