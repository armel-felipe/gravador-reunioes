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
  const terminalEventStatuses = new Set([
    "completed",
    "completed_with_errors",
    "failed",
    "interrupted",
  ]);

  function localISODate(date = new Date()) {
    const year = String(date.getFullYear()).padStart(4, "0");
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
  }

  function daysInMonth(year, month) {
    const leapYear = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    return [
      31,
      leapYear ? 29 : 28,
      31,
      30,
      31,
      30,
      31,
      31,
      30,
      31,
      30,
      31,
    ][month - 1] || 0;
  }

  function parseISODateParts(value) {
    if (typeof value !== "string") return null;
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
    if (!match) return null;
    const [, yearText, monthText, dayText] = match;
    const year = Number(yearText);
    const month = Number(monthText);
    const day = Number(dayText);
    if (year < 1 || month < 1 || month > 12) return null;
    if (day < 1 || day > daysInMonth(year, month)) return null;
    return { year, month, day };
  }

  function formatUTCDate(date) {
    if (!Number.isFinite(date.getTime())) return "";
    const year = String(date.getUTCFullYear()).padStart(4, "0");
    const month = String(date.getUTCMonth() + 1).padStart(2, "0");
    const day = String(date.getUTCDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
  }

  function utcDate(year, monthIndex, day) {
    const date = new Date(0);
    date.setUTCHours(0, 0, 0, 0);
    date.setUTCFullYear(year, monthIndex, day);
    return date;
  }

  function relativeDateRange(amount, unit, today = localISODate()) {
    if (!Number.isSafeInteger(amount) || amount < 1) return null;
    const parts = parseISODateParts(today);
    if (!parts) return null;

    let startDate;
    if (unit === "days" || unit === "weeks") {
      const days = amount * (unit === "weeks" ? 7 : 1);
      if (!Number.isSafeInteger(days)) return null;
      startDate = utcDate(parts.year, parts.month - 1, parts.day - days + 1);
    } else if (unit === "months") {
      const monthIndex = parts.year * 12 + parts.month - 1 - amount;
      const year = Math.floor(monthIndex / 12);
      const month = ((monthIndex % 12) + 12) % 12 + 1;
      if (year < 1 || year > 9999) return null;
      startDate = utcDate(
        year,
        month - 1,
        Math.min(parts.day, daysInMonth(year, month)),
      );
    } else {
      return null;
    }

    const dateFrom = formatUTCDate(startDate);
    return dateFrom ? { dateFrom, dateTo: today } : null;
  }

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
    if (terminalEventStatuses.has(state.status)) {
      return state.status;
    }
    if (state.status === "awaiting_speaker_review") {
      return "awaiting_speaker_review";
    }
    if (state.current_stage && stageFilters[state.current_stage]) {
      return stageFilters[state.current_stage];
    }
    return state.status || job.status || "unknown";
  }

  function selectedEvents(job, filters) {
    const dateFrom = filters.dateFrom || "";
    const dateTo = filters.dateTo || "";
    const statuses = Array.isArray(filters.statuses)
      ? filters.statuses.filter(Boolean)
      : filters.status
        ? [filters.status]
        : [];
    const events = Array.isArray(job.events) ? job.events : [];
    const byDate = events.filter((eventName) => {
      if (!dateFrom && !dateTo) return true;
      const date = parseEventDate(eventName);
      return Boolean(
        date &&
          (!dateFrom || date >= dateFrom) &&
          (!dateTo || date <= dateTo),
      );
    });
    if (!statuses.length) return byDate;
    const matchingAggregate = statuses.some(
      (status) => aggregateStatuses.has(status) && job.status === status,
    );
    if (matchingAggregate) return byDate;
    return byDate.filter((eventName) =>
      statuses.some(
        (status) =>
          !aggregateStatuses.has(status) &&
          eventFilterStatus(job, eventName) === status,
      ),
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

  function timestamp(value) {
    if (typeof value !== "string") return null;
    const parsed = Date.parse(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function eventUpdatedAt(job, eventName) {
    const state = (job.events_state || {})[eventName] || {};
    for (const value of [state.updated_at, job.updated_at, job.created_at]) {
      const parsed = timestamp(value);
      if (parsed !== null) return parsed;
    }
    return Number.NEGATIVE_INFINITY;
  }

  function latestJobsByEvent(jobs) {
    if (!Array.isArray(jobs)) return [];
    const latestByEvent = new Map();
    jobs.forEach((job) => {
      if (!job || typeof job !== "object") return;
      const events = Array.isArray(job.events) ? job.events : [];
      events.forEach((eventName) => {
        if (typeof eventName !== "string") return;
        const updatedAt = eventUpdatedAt(job, eventName);
        const createdAt = timestamp(job.created_at) ?? Number.NEGATIVE_INFINITY;
        const previous = latestByEvent.get(eventName);
        if (
          previous &&
          (updatedAt < previous.updatedAt ||
            (updatedAt === previous.updatedAt &&
              createdAt <= previous.createdAt))
        ) {
          return;
        }
        latestByEvent.set(eventName, { job, updatedAt, createdAt });
      });
    });
    return [...latestByEvent.entries()].map(([eventName, latest]) =>
      restrictJobEvents(latest.job, [eventName]),
    );
  }

  function filterJobs(jobs, filters = {}) {
    if (!Array.isArray(jobs)) return [];
    if (filters.dateFrom && filters.dateTo && filters.dateFrom > filters.dateTo) {
      return [];
    }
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
    latestJobsByEvent,
    parseEventDate,
    relativeDateRange,
  };
});
