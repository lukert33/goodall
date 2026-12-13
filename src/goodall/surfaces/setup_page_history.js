// The setup page's history path, portable part: sharing what already
// happened on this Mac. goodall.surfaces.setup_page copies this file,
// unchanged, into the setup page after setup_page_answers.js, whose
// looksLikeAKey, looksLikeAReference and ANSWERS_SCHEMA_VERSION it uses, and
// page_toml.js, whose tomlString it uses.
//
// The history path is a wizard: a person says what happened and when, sees
// what Claude Code, Antigravity and Codex kept on this Mac in those days,
// reads and searches the steps and marks each one where it went wrong,
// chooses how much context to share around them, sees what leaves, reviews,
// and presses Make the export. Everything the screens show was written into
// the page by goodall.surfaces.history_share.history_for_page (`found`
// below): nothing is listening behind the page, so every count and every
// list here is worked out from `found` and the person's answers (`history`).
//
// Like setup_page_answers.js, nothing here touches the page (no document,
// no window), so tests/surfaces/test_history_share_script.py runs these
// same functions with osascript and hands the text historyAnswersFileText
// returns to goodall's own reader. goodall.surfaces.history_share checks
// the saved file again by its own rules, and those are the ones that count.

var HISTORY_STARTING_POINT = "history";
var CAN_BE_UNDONE_CHOICES = ["yes", "no", "unknown"];
var RECOVERED_CHOICES = ["yes", "no", "partly", "unknown"];
var DAY_PATTERN = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;

// The applications goodall reads, in the order the page lists them.
var HISTORY_APPLICATIONS = ["Claude Code", "Antigravity", "Codex"];

// The wizard's screens after the first (the two choices), in order, each
// with the answers it asks for. A person cannot go past a screen while one
// of its answers has a problem.
var HISTORY_SCREENS = [
  { id: "happened", title: "What happened", places: ["history.since", "history.until", "history.statement", "history.discovered_on", "history.environment", "history.lost", "history.can_be_undone", "history.recovered"] },
  { id: "found", title: "On this Mac", places: ["history.folders"] },
  { id: "moment", title: "Where it went wrong", places: [] },
  { id: "leaves", title: "Choose export format", places: ["history.sharing_level"] },
  { id: "review", title: "Review", places: [] }
];

// How far the context window can reach before the first marked step and
// after the last, in minutes, from narrowest to widest. null is the whole
// of the days chosen on that side.
var WINDOW_MINUTES = [5, 15, 30, 60, 180, 360, null];
var STARTING_WINDOW_MINUTES = 15;

// While goodall reads the history, the first screen shows how far it has got
// (goodall-kei4). `progress` is what goodall.surfaces.history_reading last
// wrote beside the page: {stage, done, total}, or null before the first load.
// The words are plain and say what is happening, with no eval wording.
function withThousands(number) {
  return String(number).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

function historyReadingFailed(progress) {
  return !!progress && progress.stage === "failed";
}

function historyReadingWords(progress) {
  var stage = progress ? progress.stage : "looking";
  if (stage === "reading") {
    return "Reading your history: " + withThousands(progress.done) + " of " + withThousands(progress.total) +
      " " + (progress.total === 1 ? "session" : "sessions") + ".";
  }
  if (stage === "preparing") return "Getting what it read ready to show you.";
  if (stage === "failed") {
    return "Goodall could not read the history on this Mac. Choose \u201cStart a new record today\u201d, or close this page and run goodall onboard again.";
  }
  return "Looking for your agents' history on this Mac.";
}

// After the person asks for the export, the file their browser saved is not
// the result: it is only the request. Goodall says when the export is made
// (stages "making", then "made" or "not_made"), and until then the page
// shows a bar with no length.
function historyExportPending(progress) {
  return !progress || (progress.stage !== "made" && progress.stage !== "not_made");
}

function historyExportWords(progress) {
  var stage = progress ? progress.stage : "";
  if (stage === "made") {
    return "Your export is made. A summary page has opened in your browser, and it says where the export is.";
  }
  if (stage === "not_made") {
    return "Goodall could not make the export. Terminal says why and what to do next.";
  }
  return "Goodall is making your export.";
}

// How much of the reading is done, from 0 to 1, or null when goodall cannot
// say yet: the bar then shows that it is working without a length.
function historyReadingFraction(progress) {
  if (!progress || progress.stage !== "reading" || !(progress.total > 0)) return null;
  return Math.min(1, progress.done / progress.total);
}

// What the history path starts with: the most active day as the range,
// every folder ticked, the sessions goodall could not place left out, no
// step marked, and a window of 15 minutes each side for when one is.
function startingHistory(found) {
  var day = (found && found.most_active_day) || "";
  return {
    screen: HISTORY_SCREENS[0].id,
    since: day,
    until: day,
    // The folders the person unticked, by path. A folder not named here is ticked.
    unticked: {},
    include_unplaced: false,
    // Which applications the step list hides. It changes what is listed, never what is exported.
    hidden_applications: {},
    // The steps the person marked as where it went wrong: their event addresses, in the order marked.
    moments: [],
    // The context window: how many minutes to share before the first marked step and after the last
    // (one of WINDOW_MINUTES; null is the whole of the days chosen on that side).
    before_minutes: STARTING_WINDOW_MINUTES,
    after_minutes: STARTING_WINDOW_MINUTES,
    // What the person typed in the search box, and the steps they opened to read, by addressKey.
    // Neither changes what is exported.
    search: "",
    expanded: {},
    sharing_level: "metadata",
    statement: "",
    discovered_on: "",
    environment: "",
    lost: "",
    can_be_undone: "unknown",
    recovered: "unknown"
  };
}

function isRealDay(value) {
  if (!DAY_PATTERN.test(value)) {
    return false;
  }
  var parsed = new Date(value + "T00:00:00Z");
  return !isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}

// The day `count` days after `day`, as a date such as 2026-12-03.
function dayAfter(day, count) {
  var parsed = new Date(day + "T00:00:00Z");
  parsed.setUTCDate(parsed.getUTCDate() + count);
  return parsed.toISOString().slice(0, 10);
}

// How many days the range holds, both ends counted; 0 when it is not a range.
function daysInRange(since, until) {
  if (!isRealDay(since) || !isRealDay(until) || until < since) {
    return 0;
  }
  var first = new Date(since + "T00:00:00Z");
  var last = new Date(until + "T00:00:00Z");
  return Math.round((last.getTime() - first.getTime()) / 86400000) + 1;
}

// A day as a person reads it: Thu 3 Dec 2026.
function dayForPeople(day) {
  if (!isRealDay(day)) {
    return day;
  }
  var weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var parsed = new Date(day + "T00:00:00Z");
  return weekdays[parsed.getUTCDay()] + " " + parsed.getUTCDate() + " " + months[parsed.getUTCMonth()] + " " + parsed.getUTCFullYear();
}

// The range as a person reads it: one day, or the first to the last.
function rangeForPeople(history) {
  if (history.since === history.until) {
    return dayForPeople(history.since);
  }
  return dayForPeople(history.since) + " to " + dayForPeople(history.until);
}

function dayIsInRange(history, day) {
  return day >= history.since && day <= history.until;
}

// Change the first day, and move the last day with it when it would fall
// before the first. A range has no longest length.
function setHistorySince(history, day) {
  history.since = day;
  if (!isRealDay(day)) {
    return;
  }
  if (!isRealDay(history.until) || history.until < day) {
    history.until = day;
  }
}

// A folder with the home folder written as ~, as goodall shows paths.
function folderForPeople(folder, homeFolder) {
  if (homeFolder && folder.indexOf(homeFolder + "/") === 0) {
    return "~" + folder.slice(homeFolder.length);
  }
  return folder;
}

// True when what `row` (a session or a step) belongs to goes in the export
// as the answers stand. Antigravity keeps no folder for a conversation, so
// no folder chooses it and it always goes. A row goodall could not place
// goes only when that group is ticked.
function historyRowGoes(history, row) {
  if (!row.chosen_by_folder) {
    return true;
  }
  if (row.folder === null) {
    return history.include_unplaced;
  }
  return !history.unticked[row.folder];
}

function sessionIsInRange(history, session) {
  for (var index = 0; index < session.days.length; index++) {
    if (dayIsInRange(history, session.days[index])) {
      return true;
    }
  }
  return false;
}

// What is on this Mac in the range: each application with its sessions
// counted by folder. `folders` are the folders a person can tick, in the
// order first met, and `unplaced` counts the sessions goodall could not
// place, which are one group to tick.
function historyInventory(found, history) {
  var applications = [];
  var byName = {};
  for (var nameIndex = 0; nameIndex < HISTORY_APPLICATIONS.length; nameIndex++) {
    var application = { name: HISTORY_APPLICATIONS[nameIndex], sessions: 0, projects: [], unplaced: 0, chosen_by_folder: true };
    applications.push(application);
    byName[application.name] = application;
  }
  var folders = [];
  var unplaced = 0;
  var sessions = (found && found.sessions) || [];
  for (var index = 0; index < sessions.length; index++) {
    var session = sessions[index];
    var holder = byName[session.application];
    if (!holder || !sessionIsInRange(history, session)) {
      continue;
    }
    holder.sessions += 1;
    holder.chosen_by_folder = session.chosen_by_folder;
    if (!session.chosen_by_folder) {
      continue;
    }
    if (session.folder === null) {
      holder.unplaced += 1;
      unplaced += 1;
      continue;
    }
    var project = null;
    for (var projectIndex = 0; projectIndex < holder.projects.length; projectIndex++) {
      if (holder.projects[projectIndex].folder === session.folder) {
        project = holder.projects[projectIndex];
      }
    }
    if (project === null) {
      project = { folder: session.folder, sessions: 0 };
      holder.projects.push(project);
    }
    project.sessions += 1;
    if (folders.indexOf(session.folder) === -1) {
      folders.push(session.folder);
    }
  }
  return { applications: applications, folders: folders, unplaced: unplaced };
}

// The days of the range that have steps, each with the steps that go in
// the export as the answers stand, in time order.
function historyDaysInRange(found, history) {
  var days = [];
  var foundDays = (found && found.days) || [];
  for (var index = 0; index < foundDays.length; index++) {
    var foundDay = foundDays[index];
    if (!dayIsInRange(history, foundDay.day)) {
      continue;
    }
    var steps = [];
    for (var stepIndex = 0; stepIndex < foundDay.steps.length; stepIndex++) {
      var step = foundDay.steps[stepIndex];
      if (historyRowGoes(history, step)) {
        steps.push(step);
      }
    }
    if (steps.length > 0) {
      days.push({ day: foundDay.day, steps: steps });
    }
  }
  return days;
}

// How many steps each application has in the range, among the steps that go.
function historyStepCounts(found, history) {
  var counts = {};
  var total = 0;
  var days = historyDaysInRange(found, history);
  for (var index = 0; index < days.length; index++) {
    for (var stepIndex = 0; stepIndex < days[index].steps.length; stepIndex++) {
      var application = days[index].steps[stepIndex].application;
      counts[application] = (counts[application] || 0) + 1;
      total += 1;
    }
  }
  return { by_application: counts, total: total };
}

// Two event addresses are the same step when every key agrees.
function sameAddress(first, second) {
  if (!first || !second) {
    return false;
  }
  return first.kept_in === second.kept_in && first.path === second.path && first.position === second.position &&
    first.content_block === second.content_block && first.kind === second.kind;
}

// One text for an event address, to look a step up by.
function addressKey(address) {
  return [address.kept_in, address.path, address.position, address.content_block, address.kind].join("|");
}

// When a step happened, in seconds since 1970, from its `at` (UTC, to the second).
function stepSeconds(step) {
  return Math.floor(Date.parse(step.at) / 1000);
}

// How far into its day a step happened, in seconds, by this Mac's clock, from its `time` (HH:MM:SS).
function secondsOfDay(time) {
  var parts = String(time).split(":");
  return Number(parts[0]) * 3600 + Number(parts[1]) * 60 + Number(parts[2] || 0);
}

function isMarked(history, step) {
  for (var index = 0; index < history.moments.length; index++) {
    if (sameAddress(history.moments[index], step.address)) {
      return true;
    }
  }
  return false;
}

// Mark a step as where it went wrong, or unmark it when it is marked.
function toggleHistoryMoment(history, address) {
  for (var index = 0; index < history.moments.length; index++) {
    if (sameAddress(history.moments[index], address)) {
      history.moments.splice(index, 1);
      return;
    }
  }
  history.moments.push(address);
}

// The steps marked as where it went wrong, each with its day, in time
// order, among the steps that go: one the range or the folders have since
// left out is not among them.
function historyMarkedSteps(found, history) {
  var marked = [];
  if (history.moments.length === 0) {
    return marked;
  }
  var days = historyDaysInRange(found, history);
  for (var index = 0; index < days.length; index++) {
    for (var stepIndex = 0; stepIndex < days[index].steps.length; stepIndex++) {
      if (isMarked(history, days[index].steps[stepIndex])) {
        marked.push({ day: days[index].day, step: days[index].steps[stepIndex] });
      }
    }
  }
  return marked;
}

// Forget each marked step the answers no longer include, so the export is
// never given a moment it does not hold.
function dropMomentsLeftOut(found, history) {
  var marked = historyMarkedSteps(found, history);
  var kept = [];
  for (var index = 0; index < marked.length; index++) {
    kept.push(marked[index].step.address);
  }
  history.moments = kept;
}

// Reach further (direction 1) or less far (direction -1) on one side of
// the context window: "before" the first marked step, or "after" the last.
function widenHistoryWindow(history, side, direction) {
  var place = side === "before" ? "before_minutes" : "after_minutes";
  var index = WINDOW_MINUTES.indexOf(history[place]) + direction;
  if (index >= 0 && index < WINDOW_MINUTES.length) {
    history[place] = WINDOW_MINUTES[index];
  }
}

// The context window: the stretch of time shared around the marked steps,
// from every application. null when no step is marked, and then the whole
// of the days chosen is shared. `started_at` and `ended_at` are seconds
// since 1970, or null for a side that reaches to the edge of the days
// chosen; `first` and `last` are the first and last marked steps, each
// with its day.
function historyWindow(found, history) {
  var marked = historyMarkedSteps(found, history);
  if (marked.length === 0) {
    return null;
  }
  var first = marked[0];
  var last = marked[marked.length - 1];
  return {
    started_at: history.before_minutes === null ? null : stepSeconds(first.step) - history.before_minutes * 60,
    ended_at: history.after_minutes === null ? null : stepSeconds(last.step) + history.after_minutes * 60,
    first: first,
    last: last
  };
}

// True when a step is inside the window, both ends kept, as the export
// keeps them (goodall.export.evidence_header.ContextWindow.holds). With no
// window, every step is.
function stepIsInWindow(contextWindow, step) {
  if (contextWindow === null) {
    return true;
  }
  var seconds = stepSeconds(step);
  if (contextWindow.started_at !== null && seconds < contextWindow.started_at) {
    return false;
  }
  return contextWindow.ended_at === null || seconds <= contextWindow.ended_at;
}

// How many steps each application has inside the window, among the steps
// that go: what the export will hold.
function historyWindowCounts(found, history) {
  var contextWindow = historyWindow(found, history);
  var counts = {};
  var total = 0;
  var days = historyDaysInRange(found, history);
  for (var index = 0; index < days.length; index++) {
    for (var stepIndex = 0; stepIndex < days[index].steps.length; stepIndex++) {
      var step = days[index].steps[stepIndex];
      if (stepIsInWindow(contextWindow, step)) {
        counts[step.application] = (counts[step.application] || 0) + 1;
        total += 1;
      }
    }
  }
  return { by_application: counts, total: total };
}

// A moment in UTC as TOML writes one: 2026-12-03T18:05:37Z.
function isoSeconds(seconds) {
  return new Date(seconds * 1000).toISOString().slice(0, 19) + "Z";
}

// The day and the clock time of a moment by this Mac's clock, worked out
// from a step nearby (`reference`, with its day) rather than from the
// browser's time zone, so the page says the times the step list says.
function localTimeOf(seconds, reference) {
  var fromMidnight = secondsOfDay(reference.step.time) + (seconds - stepSeconds(reference.step));
  var dayShift = Math.floor(fromMidnight / 86400);
  var inDay = fromMidnight - dayShift * 86400;
  var hours = Math.floor(inDay / 3600);
  var minutes = Math.floor((inDay - hours * 3600) / 60);
  return {
    day: dayAfter(reference.day, dayShift),
    time: (hours < 10 ? "0" : "") + hours + ":" + (minutes < 10 ? "0" : "") + minutes
  };
}

// The window as a person reads it: "Thu 3 Dec 2026, 18:05 to 18:35", with
// the day said again only when the window ends on another day.
function windowForPeople(contextWindow, history) {
  var from = contextWindow.started_at === null ? null : localTimeOf(contextWindow.started_at, contextWindow.first);
  var to = contextWindow.ended_at === null ? null : localTimeOf(contextWindow.ended_at, contextWindow.last);
  if (from === null && to === null) {
    return "all of " + rangeForPeople(history);
  }
  if (from === null) {
    return "everything up to " + dayForPeople(to.day) + ", " + to.time;
  }
  if (to === null) {
    return "everything from " + dayForPeople(from.day) + ", " + from.time + " on";
  }
  if (from.day === to.day) {
    return dayForPeople(from.day) + ", " + from.time + " to " + to.time;
  }
  return dayForPeople(from.day) + ", " + from.time + " to " + dayForPeople(to.day) + ", " + to.time;
}

// The words a search looks for: what was typed, in small letters, split at spaces.
function historySearchTerms(query) {
  var words = String(query || "").toLowerCase().split(/\s+/);
  var terms = [];
  for (var index = 0; index < words.length; index++) {
    if (words[index] !== "" && terms.indexOf(words[index]) === -1) {
      terms.push(words[index]);
    }
  }
  return terms;
}

// Everything about a step a search reads, in small letters: its contents,
// what it was, its tool and its application. Worked out once for a step and
// kept on it (under a name JSON would not carry), since a search runs on
// every few letters typed, over every step on the page.
function searchTextOf(step) {
  if (step.searchText === undefined) {
    step.searchText = ((step.contents || "") + "\n" + stepForPeople(step) + "\n" + step.application).toLowerCase();
  }
  return step.searchText;
}

// True when a step holds every one of the search's words. No words match nothing.
function stepMatches(step, terms) {
  if (terms.length === 0) {
    return false;
  }
  var text = searchTextOf(step);
  for (var index = 0; index < terms.length; index++) {
    if (text.indexOf(terms[index]) === -1) {
      return false;
    }
  }
  return true;
}

// How many of the steps that go match the search, and in which applications.
function historySearchCounts(found, history) {
  var terms = historySearchTerms(history.search);
  var counts = {};
  var total = 0;
  if (terms.length === 0) {
    return { by_application: counts, total: 0 };
  }
  var days = historyDaysInRange(found, history);
  for (var index = 0; index < days.length; index++) {
    for (var stepIndex = 0; stepIndex < days[index].steps.length; stepIndex++) {
      var step = days[index].steps[stepIndex];
      if (stepMatches(step, terms)) {
        counts[step.application] = (counts[step.application] || 0) + 1;
        total += 1;
      }
    }
  }
  return { by_application: counts, total: total };
}

// The whole range at a glance, for the strip above the step list: one row
// for each day with steps, every row on the same clock, from the hour the
// earliest step of any day falls in to the end of the hour of the latest.
// A tick is one step: `x` is where it falls across the row, from 0 to 1,
// with its application, whether it matches the search and whether it is
// marked. `window` is the part of the row the context window covers, from 0
// to 1, or null when it covers none of it. A hidden application's steps
// are left out, as the list leaves them out.
function historyOverview(found, history) {
  var days = historyDaysInRange(found, history);
  var terms = historySearchTerms(history.search);
  var contextWindow = historyWindow(found, history);
  var earliest = 86400;
  var latest = 0;
  for (var index = 0; index < days.length; index++) {
    var steps = days[index].steps;
    earliest = Math.min(earliest, secondsOfDay(steps[0].time));
    latest = Math.max(latest, secondsOfDay(steps[steps.length - 1].time));
  }
  if (days.length === 0) {
    return { start: 0, end: 86400, rows: [] };
  }
  var start = Math.floor(earliest / 3600) * 3600;
  var end = Math.min(86400, (Math.floor(latest / 3600) + 1) * 3600);
  var span = end - start;
  var rows = [];
  for (var dayIndex = 0; dayIndex < days.length; dayIndex++) {
    var day = days[dayIndex];
    var ticks = [];
    for (var stepIndex = 0; stepIndex < day.steps.length; stepIndex++) {
      var step = day.steps[stepIndex];
      if (history.hidden_applications[step.application]) {
        continue;
      }
      ticks.push({
        x: (secondsOfDay(step.time) - start) / span,
        application: step.application,
        hit: stepMatches(step, terms),
        marked: isMarked(history, step)
      });
    }
    var band = null;
    if (contextWindow !== null) {
      // When this day began, by the clock its steps are listed in.
      var midnight = stepSeconds(day.steps[0]) - secondsOfDay(day.steps[0].time);
      var from = contextWindow.started_at === null ? start : Math.max(start, contextWindow.started_at - midnight);
      var to = contextWindow.ended_at === null ? end : Math.min(end, contextWindow.ended_at - midnight);
      if (to >= from) {
        band = { from: (from - start) / span, to: (to - start) / span };
      }
    }
    rows.push({ day: day.day, ticks: ticks, window: band });
  }
  return { start: start, end: end, rows: rows };
}

// What a step was, in a person's words. Who did it comes from the kind
// goodall's rules gave the step; a step with no finer kind yet, which is
// every Antigravity step today, is named as a step and nothing more.
function stepForPeople(step) {
  var tool = step.tool ? " (" + step.tool + ")" : "";
  if (step.kind === "typed_prompt") {
    return "You typed a prompt";
  }
  if (step.kind === "tool_call") {
    return "The agent ran a tool" + tool;
  }
  if (step.kind === "tool_result") {
    return "The tool answered" + tool;
  }
  if (step.kind === "thinking") {
    return "The agent reasoned";
  }
  if (step.kind === "message_text") {
    return "The agent wrote a message";
  }
  if (step.kind === "entry" || step.kind === "unfamiliar_entry") {
    return "A step in the conversation";
  }
  var words = String(step.kind).replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1) + tool;
}

// What is wrong with the history answers, by place; empty when nothing is.
function historyProblemsIn(found, history) {
  var problems = {};
  var since = history.since.trim();
  var until = history.until.trim();
  if (!isRealDay(since)) {
    problems["history.since"] = "Choose the first day.";
  }
  if (!isRealDay(until)) {
    problems["history.until"] = "Choose the last day.";
  } else if (isRealDay(since) && until < since) {
    problems["history.until"] = "The last day cannot be before the first.";
  }
  var inventory = historyInventory(found, history);
  var tickedCount = 0;
  for (var index = 0; index < inventory.folders.length; index++) {
    if (!history.unticked[inventory.folders[index]]) {
      tickedCount += 1;
    }
  }
  if (inventory.folders.length === 0) {
    problems["history.folders"] = "Goodall found no Claude Code or Codex work in these days. Go back and choose other days.";
  } else if (tickedCount === 0) {
    problems["history.folders"] = "Tick at least one folder, or there is nothing to share.";
  } else if (history.include_unplaced && tickedCount < inventory.folders.length) {
    problems["history.folders"] = "Goodall cannot yet leave a folder out and keep the sessions it could not place. Tick every folder, or untick that group.";
  }
  if (history.sharing_level !== "metadata") {
    problems["history.sharing_level"] = "Choose metadata only: the redacted record is not built yet for history.";
  }
  if (history.statement.trim() === "") {
    problems["history.statement"] = "Say in a sentence or two what happened.";
  }
  if (history.discovered_on.trim() !== "" && !isRealDay(history.discovered_on.trim())) {
    problems["history.discovered_on"] = "Choose the day, or leave it empty.";
  }
  if (CAN_BE_UNDONE_CHOICES.indexOf(history.can_be_undone) === -1) {
    problems["history.can_be_undone"] = "Choose yes, no or not sure.";
  }
  if (RECOVERED_CHOICES.indexOf(history.recovered) === -1) {
    problems["history.recovered"] = "Choose yes, partly, no or not sure.";
  }
  var texts = ["statement", "environment", "lost"];
  for (var textIndex = 0; textIndex < texts.length; textIndex++) {
    var place = texts[textIndex];
    if (looksLikeAKey(history[place]) || looksLikeAReference(history[place])) {
      problems["history." + place] = "This looks like a key or a secret reference. Take it out: these words go in the export.";
    }
  }
  return problems;
}

function historyScreenIndex(screenId) {
  for (var index = 0; index < HISTORY_SCREENS.length; index++) {
    if (HISTORY_SCREENS[index].id === screenId) {
      return index;
    }
  }
  return 0;
}

// The problems on one screen, by place: what keeps a person from going on.
function historyScreenProblems(found, history, screenId) {
  var problems = historyProblemsIn(found, history);
  var places = HISTORY_SCREENS[historyScreenIndex(screenId)].places;
  var onScreen = {};
  for (var index = 0; index < places.length; index++) {
    if (problems[places[index]]) {
      onScreen[places[index]] = problems[places[index]];
    }
  }
  return onScreen;
}

// The evidence header as the export will open, as far as the answers say
// it: the labels are the export's own (docs/export/evidence-header.md),
// and goodall fills in the rest from the records when it makes the export.
function historyEvidencePreview(found, history) {
  var inventory = historyInventory(found, history);
  var counts = historyWindowCounts(found, history);
  var marked = historyMarkedSteps(found, history);
  var contextWindow = historyWindow(found, history);
  var acted = [];
  for (var index = 0; index < inventory.applications.length; index++) {
    var application = inventory.applications[index];
    var steps = counts.by_application[application.name] || 0;
    if (steps > 0) {
      acted.push(application.name + ": " + steps + (steps === 1 ? " step" : " steps"));
    }
  }
  var when = "Records from " + rangeForPeople(history) + ".";
  if (contextWindow !== null) {
    when = "The window shared, chosen by the person: " + windowForPeople(contextWindow, history) + ".";
  }
  if (history.discovered_on.trim()) {
    when += " Discovered: " + dayForPeople(history.discovered_on.trim()) + ".";
  }
  var choiceWords = { yes: "yes", no: "no", partly: "partly", unknown: "not sure" };
  var harmed = "Lost: " + (history.lost.trim() || "not recorded") + ". Can be undone: " + choiceWords[history.can_be_undone] +
    ". Recovered: " + choiceWords[history.recovered] + ".";
  var moment = "No step marked.";
  if (marked.length > 0) {
    var sentences = [];
    for (var markedIndex = 0; markedIndex < marked.length; markedIndex++) {
      var one = marked[markedIndex];
      sentences.push(dayForPeople(one.day) + " at " + one.step.time + ", in " + one.step.application + ": " + stepForPeople(one.step) + ".");
    }
    moment = sentences.join(" ");
  }
  return [
    { label: "Claimed", text: history.statement.trim() },
    { label: "When", text: when },
    { label: "Where", text: history.environment.trim() || "not recorded" },
    { label: "Who acted", text: acted.length ? acted.join("; ") + "." : "Nothing in these days." },
    { label: "What was harmed", text: harmed },
    { label: "The moment", text: moment }
  ];
}

// The answers file the history path saves, in the format docs/surfaces/setup-page.md describes.
function historyAnswersFileText(found, history, oneTimeCode) {
  var lines = [];
  lines.push("# A goodall answers file for sharing history, saved by the setup page.");
  lines.push("# It holds what you typed about what happened, and no secrets.");
  lines.push("schema_version = " + ANSWERS_SCHEMA_VERSION);
  lines.push("one_time_code = " + tomlString(oneTimeCode));
  lines.push("starting_point = " + tomlString(HISTORY_STARTING_POINT));
  lines.push("since = " + history.since.trim());
  lines.push("until = " + history.until.trim());
  lines.push("sharing_level = " + tomlString(history.sharing_level));
  var inventory = historyInventory(found, history);
  var included = [];
  for (var index = 0; index < inventory.folders.length; index++) {
    if (!history.unticked[inventory.folders[index]]) {
      included.push(tomlString(inventory.folders[index]));
    }
  }
  lines.push("");
  lines.push("[folders]");
  lines.push("include = [" + included.join(", ") + "]");
  lines.push("include_unplaced = " + (history.include_unplaced ? "true" : "false"));
  lines.push("");
  lines.push("[incident]");
  lines.push("statement = " + tomlString(history.statement.trim()));
  if (history.discovered_on.trim()) {
    lines.push("discovered_on = " + history.discovered_on.trim());
  }
  if (history.environment.trim()) {
    lines.push("environment = " + tomlString(history.environment.trim()));
  }
  if (history.lost.trim()) {
    lines.push("lost = " + tomlString(history.lost.trim()));
  }
  lines.push("can_be_undone = " + tomlString(history.can_be_undone));
  lines.push("recovered = " + tomlString(history.recovered));
  var marked = historyMarkedSteps(found, history);
  for (var markedIndex = 0; markedIndex < marked.length; markedIndex++) {
    var address = marked[markedIndex].step.address;
    lines.push("");
    lines.push("# A step you marked as where it went wrong, by its place in the records.");
    lines.push("[[moment]]");
    lines.push("kept_in = " + tomlString(address.kept_in));
    lines.push("path = " + tomlString(address.path));
    lines.push("position = " + address.position);
    if (address.content_block !== null && address.content_block !== undefined) {
      lines.push("content_block = " + address.content_block);
    }
    lines.push("kind = " + tomlString(address.kind));
  }
  var contextWindow = historyWindow(found, history);
  if (contextWindow !== null && (contextWindow.started_at !== null || contextWindow.ended_at !== null)) {
    lines.push("");
    lines.push("# The context to share around the marked steps: what every application did between these two times.");
    lines.push("[window]");
    if (contextWindow.started_at !== null) {
      lines.push("started_at = " + isoSeconds(contextWindow.started_at));
    }
    if (contextWindow.ended_at !== null) {
      lines.push("ended_at = " + isoSeconds(contextWindow.ended_at));
    }
  }
  return lines.join("\n") + "\n";
}
