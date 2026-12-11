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
const dateFilterElement = document.querySelector("#date-filter");
const statusFilterElement = document.querySelector("#status-filter");

let hasRenderedJobs = false;
let requestSequence = 0;
let activeController = null;
let lastJobs = [];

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

function renderFilteredJobs() {
  renderJobs(
    dashboardFilters.filterJobs(lastJobs, {
      date: dateFilterElement.value,
      status: statusFilterElement.value,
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
dateFilterElement.addEventListener("input", renderFilteredJobs);
statusFilterElement.addEventListener("change", renderFilteredJobs);
refresh();
window.setInterval(refresh, POLL_INTERVAL_MS);
