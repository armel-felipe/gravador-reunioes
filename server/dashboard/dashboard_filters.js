(function attachDashboardFilters(root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  root.dashboardFilters = api;
})(typeof globalThis === "object" ? globalThis : this, () => {
  const stageFilters = {
    transcrever: "transcrever",
    diarizar: "diarizar",
    fundir: "tratar_falantes",
    mapear: "tratar_falantes",
    revisar_falantes: "tratar_falantes",
    alinhar: "tratar_falantes",
    notas: "notas",
  };
  const aggregateStatuses = new Set([
    "queued",
    "completed",
    "completed_with_errors",
    "failed",
    "interrupted",
  ]);

  function parseEventDate(eventName) {
    if (typeof eventName !== "string") return "";
    const match = /^(\d{4})_(\d{2})_(\d{2})_(\d{2})_(\d{2})(?:_|$)/.exec(
      eventName,
    );
    if (!match) return "";

    const [, year, month, day, hour, minute] = match;
    const date = new Date(
      Date.UTC(
        Number(year),
        Number(month) - 1,
        Number(day),
        Number(hour),
        Number(minute),
      ),
    );
    if (
      date.getUTCFullYear() !== Number(year) ||
      date.getUTCMonth() !== Number(month) - 1 ||
      date.getUTCDate() !== Number(day) ||
      date.getUTCHours() !== Number(hour) ||
      date.getUTCMinutes() !== Number(minute)
    ) {
      return "";
    }
    return `${year}-${month}-${day}`;
  }

  function eventFilterStatus(job, eventName) {
    const state = (job.events_state || {})[eventName] || {};
    if (state.status === "awaiting_speaker_review") {
      return "awaiting_speaker_review";
    }
    if (state.current_stage && stageFilters[state.current_stage]) {
      return stageFilters[state.current_stage];
    }
    return state.status || job.status || "unknown";
  }

  function selectedEvents(job, filters) {
    const date = filters.date || "";
    const status = filters.status || "";
    const events = Array.isArray(job.events) ? job.events : [];
    const byDate = events.filter(
      (eventName) => !date || parseEventDate(eventName) === date,
    );
    if (!status) return byDate;
    if (aggregateStatuses.has(status)) {
      return job.status === status ? byDate : [];
    }
    return byDate.filter(
      (eventName) => eventFilterStatus(job, eventName) === status,
    );
  }

  function restrictJobEvents(job, events) {
    const view = { ...job, events };
    for (const mappingName of [
      "events_state",
      "participants_by_event",
      "artifacts_by_event",
    ]) {
      const mapping = job[mappingName];
      if (!mapping || typeof mapping !== "object") continue;
      view[mappingName] = Object.fromEntries(
        events
          .filter((eventName) => Object.prototype.hasOwnProperty.call(mapping, eventName))
          .map((eventName) => [eventName, mapping[eventName]]),
      );
    }
    return view;
  }

  function filterJobs(jobs, filters = {}) {
    if (!Array.isArray(jobs)) return [];
    return jobs
      .map((job) => {
        const events = selectedEvents(job, filters);
        return events.length ? restrictJobEvents(job, events) : null;
      })
      .filter(Boolean);
  }

  return {
    eventFilterStatus,
    filterJobs,
    parseEventDate,
  };
});
