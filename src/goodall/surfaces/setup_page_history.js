// The setup page's history path, portable part: sharing what already
// happened on this Mac. goodall.surfaces.setup_page copies this file,
// unchanged, into the setup page after setup_page_answers.js, whose
// looksLikeAKey, looksLikeAReference and ANSWERS_SCHEMA_VERSION it uses, and
// page_toml.js, whose tomlString it uses.
//
// The history path is a wizard: a person says what happened and when, sees
// what Claude Code, Antigravity and Codex kept on this Mac in those days,
// clicks the step where it went wrong, sees what leaves, reviews, and
// presses Make the export. Everything the screens show was written into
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

// The longest range a person can share, in days, both ends counted
// (goodall.surfaces.history_share.MOST_DAYS_SHARED).
var MOST_DAYS_SHARED = 14;

// The applications goodall reads, in the order the page lists them.
var HISTORY_APPLICATIONS = ["Claude Code", "Antigravity", "Codex"];

// The wizard's screens after the first (the two choices), in order, each
// with the answers it asks for. A person cannot go past a screen while one
// of its answers has a problem.
var HISTORY_SCREENS = [
  { id: "happened", title: "What happened", places: ["history.since", "history.until", "history.statement", "history.discovered_on", "history.environment", "history.lost", "history.can_be_undone", "history.recovered"] },
  { id: "found", title: "On this Mac", places: ["history.folders"] },
  { id: "moment", title: "Where it went wrong", places: [] },
  { id: "leaves", title: "What leaves", places: ["history.sharing_level"] },
  { id: "review", title: "Review", places: [] }
];

// What the history path starts with: the most active day as the range,
// every folder ticked, the sessions goodall could not place left out, and
// no step marked.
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
    // The step the person clicked as where it went wrong: its event address, or null.
    moment: null,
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
// before the first or more than MOST_DAYS_SHARED days after it.
function setHistorySince(history, day) {
  history.since = day;
  if (!isRealDay(day)) {
    return;
  }
  if (!isRealDay(history.until) || history.until < day || daysInRange(day, history.until) > MOST_DAYS_SHARED) {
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

// The step marked as where it went wrong, with its day, when it is among
// the steps that go; null when none is marked or the range or the folders
// have since left it out.
function historyMomentStep(found, history) {
  if (!history.moment) {
    return null;
  }
  var days = historyDaysInRange(found, history);
  for (var index = 0; index < days.length; index++) {
    for (var stepIndex = 0; stepIndex < days[index].steps.length; stepIndex++) {
      if (sameAddress(days[index].steps[stepIndex].address, history.moment)) {
        return { day: days[index].day, step: days[index].steps[stepIndex] };
      }
    }
  }
  return null;
}

// Forget a marked step the answers no longer include, so the export is
// never given a moment it does not hold.
function dropMomentLeftOut(found, history) {
  if (history.moment && historyMomentStep(found, history) === null) {
    history.moment = null;
  }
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
  } else if (isRealDay(since) && daysInRange(since, until) > MOST_DAYS_SHARED) {
    problems["history.until"] = "Choose at most " + MOST_DAYS_SHARED + " days.";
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
  var counts = historyStepCounts(found, history);
  var marked = historyMomentStep(found, history);
  var acted = [];
  for (var index = 0; index < inventory.applications.length; index++) {
    var application = inventory.applications[index];
    var steps = counts.by_application[application.name] || 0;
    if (steps > 0) {
      acted.push(application.name + ": " + steps + (steps === 1 ? " step" : " steps"));
    }
  }
  var when = "Records from " + rangeForPeople(history) + ".";
  if (history.discovered_on.trim()) {
    when += " Discovered: " + dayForPeople(history.discovered_on.trim()) + ".";
  }
  var choiceWords = { yes: "yes", no: "no", partly: "partly", unknown: "not sure" };
  var harmed = "Lost: " + (history.lost.trim() || "not recorded") + ". Can be undone: " + choiceWords[history.can_be_undone] +
    ". Recovered: " + choiceWords[history.recovered] + ".";
  var moment = "No step marked.";
  if (marked !== null) {
    moment = dayForPeople(marked.day) + " at " + marked.step.time + ", in " + marked.step.application + ": " + stepForPeople(marked.step) + ".";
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
  var marked = historyMomentStep(found, history);
  if (marked !== null) {
    var address = marked.step.address;
    lines.push("");
    lines.push("# The step you marked as where it went wrong, by its place in the records.");
    lines.push("[[moment]]");
    lines.push("kept_in = " + tomlString(address.kept_in));
    lines.push("path = " + tomlString(address.path));
    lines.push("position = " + address.position);
    if (address.content_block !== null && address.content_block !== undefined) {
      lines.push("content_block = " + address.content_block);
    }
    lines.push("kind = " + tomlString(address.kind));
  }
  return lines.join("\n") + "\n";
}
