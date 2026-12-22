const POLL_INTERVAL_MS = 3000;
const stateLabels = {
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
const jobsElement = document.querySelector("#jobs");
const warningsElement = document.querySelector("#warnings");
const connectionElement = document.querySelector("#connection-status");
const updatedElement = document.querySelector("#last-updated");
const refreshElement = document.querySelector("#refresh");
const pendingCountElement = document.querySelector("#pending-count");
const pendingEventsElement = document.querySelector("#pending-events");
const periodFilterElement = document.querySelector("#period-filter");
const periodSummaryElement = document.querySelector("#period-summary");
const periodAmountElement = document.querySelector("#period-amount");
const periodUnitElement = document.querySelector("#period-unit");
const periodFromElement = document.querySelector("#period-from");
const periodToElement = document.querySelector("#period-to");
const periodErrorElement = document.querySelector("#period-error");
const statusFilterElement = document.querySelector("#status-filter");
const statusSummaryElement = document.querySelector("#status-filter-summary");

let hasRenderedJobs = false;
let requestSequence = 0;
let activeController = null;
let lastJobs = [];
let dateFrom = "";
let dateTo = "";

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

function renderPendingEvents(events) {
  const pendingEvents = Array.isArray(events)
    ? events.filter((event) => typeof event === "string")
    : [];
  pendingCountElement.textContent = String(pendingEvents.length);
  pendingEventsElement.replaceChildren();
  if (pendingEvents.length === 0) {
    pendingEventsElement.append(
      element("li", "empty", "Nenhum evento pendente."),
    );
    return;
  }
  pendingEvents.forEach((event) => {
    pendingEventsElement.append(element("li", "pending-event", event));
  });
}

function renderArtifacts(container, artifacts) {
  if (!artifacts) return;
  const links = element("div", "links");
  if (artifacts.transcricao) {
    const link = element("a", "", "Abrir transcrição");
    link.href = artifacts.transcricao;
    link.target = "_blank";
    link.rel = "noopener";
    links.append(link);
  }
  if (artifacts.notas) {
    const link = element("a", "", "Abrir notas");
    link.href = artifacts.notas;
    link.target = "_blank";
    link.rel = "noopener";
    links.append(link);
  }
  if (links.childElementCount) container.append(links);
}

function renderEvent(job, eventName) {
  const eventState = (job.events_state || {})[eventName] || {};
  const event = element("article", "event");
  event.append(element("h3", "event-title", eventName));
  const detail = [
    eventState.updated_at ? `Atualizado: ${eventState.updated_at}` : "",
    eventState.completed_stages && eventState.completed_stages.length
      ? `Etapas: ${eventState.completed_stages.join(", ")}`
      : "",
  ].filter(Boolean).join(" · ");
  if (detail) event.append(element("div", "detail", detail));
  if (eventState.current_stage) {
    const status = dashboardFilters.eventFilterStatus(job, eventName);
    const label = stateLabels[status] || status;
    event.append(
      element(
        "div",
        "stage",
        `Etapa atual: ${label} (${eventState.current_stage})`,
      ),
    );
  }
  if (eventState.error) event.append(element("div", "error", eventState.error));
  renderArtifacts(event, (job.artifacts_by_event || {})[eventName]);
  return event;
}

function renderJobs(jobs) {
  jobsElement.replaceChildren();
  if (!jobs || jobs.length === 0) {
    jobsElement.append(element("div", "empty", "Nenhum job encontrado."));
    hasRenderedJobs = true;
    return;
  }

  jobs.forEach((job) => {
    const card = element("article", "job");
    const head = element("div", "job-head");
    const heading = element("div");
    const eventName = (job.events || []).join(" · ") || "Job sem evento";
    heading.append(element("h2", "event-name", eventName));
    heading.append(element("div", "job-id", job.job_id || "ID desconhecido"));
    const status = displayJobStatus(job);
    const badge = element(
      "span",
      `state ${status}`,
      stateLabels[status] || status,
    );
    head.append(heading, badge);
    card.append(head);
    if (job.error) card.append(element("div", "error", job.error));
    const events = element("div", "events");
    (job.events || []).forEach((eventName) => events.append(renderEvent(job, eventName)));
    card.append(events);
    jobsElement.append(card);
  });
  hasRenderedJobs = true;
}

function displayJobStatus(job) {
  if (job.status !== "running") return job.status || "unknown";
  const statuses = new Set(
    (job.events || []).map((eventName) =>
      dashboardFilters.eventFilterStatus(job, eventName),
    ),
  );
  return statuses.size === 1 ? [...statuses][0] : job.status;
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

function renderFilteredJobs() {
  const statuses = [
    ...statusFilterElement.querySelectorAll('input[type="checkbox"]:checked'),
  ].map((checkbox) => checkbox.value);
  statusSummaryElement.textContent = statuses.length
    ? `Status: ${statuses.length} selecionado${statuses.length === 1 ? "" : "s"}`
    : "Status: todos";
  renderJobs(
    dashboardFilters.filterJobs(lastJobs, {
      dateFrom,
      dateTo,
      statuses,
    }),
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
    renderWarnings(payload.warnings || []);
    renderPendingEvents(payload.pending_events || []);
    lastJobs = payload.jobs || [];
    renderFilteredJobs();
    updatedElement.textContent = `Última atualização: ${new Date().toLocaleTimeString()}`;
    setConnection("ok", "Online");
  } catch (error) {
    if (error.name === "AbortError" || requestId !== requestSequence) return;
    setConnection("error", "API indisponível");
    if (!hasRenderedJobs) {
      jobsElement.replaceChildren(
        element("div", "empty", "Não foi possível carregar os jobs. Tentando novamente…"),
      );
    }
  } finally {
    if (activeController === controller) activeController = null;
  }
}

refreshElement.addEventListener("click", refresh);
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
statusFilterElement.addEventListener("change", renderFilteredJobs);
refresh();
window.setInterval(refresh, POLL_INTERVAL_MS);
