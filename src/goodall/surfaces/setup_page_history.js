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

// The agent apps goodall reads, in the order the page lists them (page_agent_apps.js).
var HISTORY_APPLICATIONS = agentAppNames();

// The wizard's screens after the first (the two choices), in order, each
// with the answers it asks for. A person cannot go past a screen while one
// of its answers has a problem.
var HISTORY_SCREENS = [
  { id: "happened", title: "What happened", places: ["history.since", "history.until", "history.statement", "history.discovered_on", "history.environment", "history.lost", "history.can_be_undone", "history.recovered"] },
  { id: "found", title: "On this Mac", places: ["history.folders"] },
  { id: "moment", title: "Mark areas of special concern", places: [] },
  { id: "leaves", title: "Choose export format", places: ["history.sharing_level"] },
  { id: "review", title: "Review", places: [] }
];

// How far a highlight's context can reach before its first step and after
// its last, in minutes, from narrowest to widest. null is the whole of the
// days chosen on that side.
var WINDOW_MINUTES = [5, 15, 30, 60, 180, 360, null];
// The export formats goodall can make from history today, lowest first (goodall.surfaces.history_share,
// SHARING_LEVELS_BUILT): "metadata" opens with what the person wrote on these pages, "notes_and_mistakes"
// adds the annotations (notes, and mistakes marked) they recorded with goodall in the days chosen, and
// "redacted_highlights" adds the redacted records of the steps they highlighted (goodall-3upe).
var SHARING_LEVELS_BUILT = ["metadata", "notes_and_mistakes", "redacted_highlights"];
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
// shows a bar with no length. The page's folder is removed when goodall
// onboard ends, so goodall lingers a few seconds after "made" (setup_page.py),
// and a page that still cannot load the file calls its own stage "gone":
// the bar must stop either way (goodall-pkjl).
function historyExportPending(progress) {
  var stage = progress ? progress.stage : "";
  return stage !== "made" && stage !== "not_made" && stage !== "gone";
}

// True once goodall has said the export is made: the page then shows its basic Done screen.
function historyExportDone(progress) {
  return !!progress && progress.stage === "made";
}

function historyExportWords(progress) {
  var stage = progress ? progress.stage : "";
  if (stage === "made") {
    return "Your export is made. A summary page has opened in your browser, and it says where the export is.";
  }
  if (stage === "not_made") {
    return "Goodall could not make the export. Terminal says why and what to do next.";
  }
  if (stage === "gone") {
    return "Goodall has stopped waiting for this page. Look at the Terminal window where you ran goodall onboard to see whether the export was made.";
  }
  return "Goodall is making your export.";
}

// True when goodall has said it could not make the export: the page then shows its error line.
function historyExportFailed(progress) {
  return !!progress && progress.stage === "not_made";
}

// How much of the reading is done, from 0 to 1, or null when goodall cannot
// say yet: the bar then shows that it is working without a length.
function historyReadingFraction(progress) {
  if (!progress || progress.stage !== "reading" || !(progress.total > 0)) return null;
  return Math.min(1, progress.done / progress.total);
}

// What the history path starts with: the most active day as the range,
// every folder ticked, the sessions goodall could not place left out, and no
// step highlighted (each highlight starts with 15 minutes of context each side).
function startingHistory(found) {
  var day = (found && found.most_active_day) || "";
  return {
    screen: HISTORY_SCREENS[0].id,
    since: day,
    until: day,
    // The folders the person unticked, by path. A folder not named here is ticked.
    unticked: {},
    include_unplaced: false,
    // The agent apps the person left out whole, by name. An app not named here goes.
    agent_apps_left_out: {},
    // True when the person unticked "Include ActivityWatch". Their own activity from ActivityWatch is not an
    // agent app and is not a step: it has its own box and its own answer (goodall-cw4m.2).
    activity_left_out: false,
    // Which applications the step list hides. It changes what is listed, never what is exported.
    hidden_applications: {},
    // The highlights, in the order the person made them (their number is their place in this list). Each is a
    // step or a range of steps, `first` and `last` as event addresses (the same step for one step), with how
    // many minutes to share before it and after it (one of WINDOW_MINUTES; null is the whole of the days
    // chosen on that side).
    highlights: [],
    // The number of the highlight whose context and note are open in the tray; the others are one line each.
    // It changes nothing that is exported.
    open_highlight: 1,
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
// as the answers stand. An agent app left out goes nowhere, whatever its
// folders. Antigravity keeps no folder for a conversation, so nothing else
// chooses it. A row goodall could not place goes only when that group is
// ticked.
function historyRowGoes(history, row) {
  if (history.agent_apps_left_out[row.application]) {
    return false;
  }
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

// The agent apps with any history on this Mac, as a person reads them: "Claude Code, Antigravity and Codex".
// Before the history has been read, or when it holds none, nothing is known to name.
function historyAgentAppsForPeople(found) {
  var sessions = (found && found.sessions) || [];
  var names = [];
  for (var nameIndex = 0; nameIndex < HISTORY_APPLICATIONS.length; nameIndex++) {
    for (var index = 0; index < sessions.length; index++) {
      if (sessions[index].application === HISTORY_APPLICATIONS[nameIndex]) {
        names.push(HISTORY_APPLICATIONS[nameIndex]);
        break;
      }
    }
  }
  if (names.length === 0) {
    return "your agent apps";
  }
  return namesInWords(names, "and");
}

// What is on this Mac in the range: each application with its sessions
// counted by folder, and whether the person left it out. `folders` are the
// folders a person can tick, in the order first met, and `unplaced` counts
// the sessions goodall could not place, which are one group to tick. Both
// are of the applications that go: a folder of one left out is not shown, so
// it is not asked about.
function historyInventory(found, history) {
  var applications = [];
  var byName = {};
  for (var nameIndex = 0; nameIndex < HISTORY_APPLICATIONS.length; nameIndex++) {
    var application = { name: HISTORY_APPLICATIONS[nameIndex], sessions: 0, projects: [], unplaced: 0, chosen_by_folder: true, left_out: !!history.agent_apps_left_out[HISTORY_APPLICATIONS[nameIndex]] };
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
      unplaced += holder.left_out ? 0 : 1;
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
    if (!holder.left_out && folders.indexOf(session.folder) === -1) {
      folders.push(session.folder);
    }
  }
  return { applications: applications, folders: folders, unplaced: unplaced };
}

// The person's own activity from ActivityWatch inside their work blocks, for the days chosen, or null when
// goodall holds none there. `found.activity` is what goodall.surfaces.history_share.activity_for_page wrote:
// each day's seconds by application and away from the keyboard, as `goodall export metadata --activity` holds
// them, so the page and the export give one set of figures. This adds those day totals for the days chosen and
// nothing more; it never adds up time itself. Every part of the page that mentions ActivityWatch asks this
// first and says nothing when it is null (the owner's rule, 2026-12-15). `others_seconds` is the time in
// applications goodall has no name for in the export (`other_application`): they are never named here.
function historyActivity(found, history) {
  var activity = found && found.activity;
  if (!activity) {
    return null;
  }
  var byApplication = {};
  var seconds = 0;
  var away = 0;
  var others = 0;
  var named = [];
  for (var dayIndex = 0; dayIndex < activity.days.length; dayIndex++) {
    var day = activity.days[dayIndex];
    if (!dayIsInRange(history, day.day)) {
      continue;
    }
    away += day.away_seconds;
    var names = Object.keys(day.applications);
    for (var nameIndex = 0; nameIndex < names.length; nameIndex++) {
      var name = names[nameIndex];
      seconds += day.applications[name];
      if (name === "other_application") {
        others += day.applications[name];
        continue;
      }
      byApplication[name] = (byApplication[name] || 0) + day.applications[name];
    }
  }
  if (seconds === 0 && away === 0) {
    return null;
  }
  var listed = Object.keys(byApplication);
  for (var listedIndex = 0; listedIndex < listed.length; listedIndex++) {
    named.push({ name: listed[listedIndex], seconds: byApplication[listed[listedIndex]] });
  }
  named.sort(function (first, second) {
    return second.seconds - first.seconds || (first.name < second.name ? -1 : 1);
  });
  return { left_out: !!history.activity_left_out, at_the_keyboard_seconds: seconds, away_seconds: away, applications: named, others_seconds: others };
}

// The activity that goes in the export as the answers stand: null when there is none in the days or it is left out.
function historyActivityThatGoes(found, history) {
  var activity = historyActivity(found, history);
  return activity === null || activity.left_out ? null : activity;
}

// "5 h 10 min", "2 h", "40 min", or "under 1 min", rounded to the minute.
function durationForPeople(seconds) {
  var minutes = Math.round(seconds / 60);
  if (minutes === 0) {
    return "under 1 min";
  }
  var hours = Math.floor(minutes / 60);
  var rest = minutes % 60;
  if (hours === 0) {
    return rest + " min";
  }
  return hours + " h" + (rest === 0 ? "" : " " + rest + " min");
}

// The same length for a sentence, with the units written out: "5 hours and 10 minutes", "1 hour", "40 minutes",
// or "under 1 minute". Labels, chips and cards use durationForPeople above.
function durationInWords(seconds) {
  var minutes = Math.round(seconds / 60);
  if (minutes === 0) {
    return "under 1 minute";
  }
  var hours = Math.floor(minutes / 60);
  var rest = minutes % 60;
  if (hours === 0) {
    return unitsOf(rest, "minute");
  }
  if (rest === 0) {
    return unitsOf(hours, "hour");
  }
  return unitsOf(hours, "hour") + " and " + unitsOf(rest, "minute");
}

// "1 hour", "5 minutes": the unit made plural unless the count is one.
function unitsOf(count, unit) {
  return count + " " + unit + (count === 1 ? "" : "s");
}

// How many applications the activity was in, without naming an application goodall has no name for.
function activityApplicationsWords(activity) {
  var named = activity.applications.length;
  if (named === 0) {
    return "other applications";
  }
  return named + (named === 1 ? " application" : " applications") + (activity.others_seconds > 0 ? " and others" : "");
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

// How many notes and how many mistakes the person recorded with goodall in the days chosen. The page is given
// each one's kind and day and never its words (goodall.export.notes_and_mistakes.days_recorded), and counts
// by day as the export chooses them, so the number said here is the number the export holds. No folder
// chooses a note: it is about a moment, not a session.
function historyNotesAndMistakes(found, history) {
  var counts = { notes: 0, mistakes: 0 };
  var recorded = (found && found.notes_and_mistakes) || [];
  for (var index = 0; index < recorded.length; index++) {
    if (!dayIsInRange(history, recorded[index].day)) {
      continue;
    }
    if (recorded[index].kind === "mistake") {
      counts.mistakes += 1;
    } else {
      counts.notes += 1;
    }
  }
  return counts;
}

// Those counts in words, "3 annotations (2 notes and 1 mistake marked)", or "" when there are none. A note and
// a marked mistake are both annotations: the person recorded them, and the words never say whose mistake it
// was (the owner's review of goodall-kmq9, 2026-12-14).
function annotationsCounted(counts) {
  var parts = [];
  if (counts.notes > 0) {
    parts.push(counts.notes + (counts.notes === 1 ? " note" : " notes"));
  }
  if (counts.mistakes > 0) {
    parts.push(counts.mistakes + (counts.mistakes === 1 ? " mistake marked" : " mistakes marked"));
  }
  var total = counts.notes + counts.mistakes;
  if (total === 0) {
    return "";
  }
  return total + (total === 1 ? " annotation (" : " annotations (") + parts.join(" and ") + ")";
}

// The format the export will be made in. The format with annotations exists only while the days chosen hold
// some, so a person who chose it and then chose other days is back on the first format rather than on one
// the page no longer shows.
function historySharingLevel(found, history) {
  var counts = historyNotesAndMistakes(found, history);
  if (history.sharing_level === "notes_and_mistakes" && counts.notes + counts.mistakes === 0) {
    return "metadata";
  }
  return history.sharing_level;
}

// "Choose export format" as one table: a column for each format, least shared first, and a row for each
// thing a format can include, so nothing a later format shares with an earlier one is said twice. `marks`
// has one true or false for each column. The format with annotations, and its row, are there only when the
// days chosen hold annotations. The format not built yet is shown and cannot be chosen, which says where
// goodall is going (goodall-q55e).
function historyFormatTable(found, history) {
  var counted = annotationsCounted(historyNotesAndMistakes(found, history));
  var chosen = historySharingLevel(found, history);
  var formats = [
    { level: "metadata", name: "Metadata with export notes", built: true, includes: 2 }
  ];
  var rows = [
    { words: "Times, kinds of step, tools and agent apps, for everything in the days you chose.", from: 1 },
    { words: "What you wrote in this export summary: what happened, what was lost, and each highlight with its context and your note.", from: 1 }
  ];
  if (historyActivityThatGoes(found, history) !== null) {
    rows.push({
      words: "Your own activity from ActivityWatch during your work blocks: which application was in front, and when you were away.",
      from: 1
    });
  }
  if (counted !== "") {
    formats.push({
      level: "notes_and_mistakes",
      name: "Metadata with export notes and contemporaneous notes you added during work blocks",
      built: true
    });
    rows.push({
      // "On the days selected", because the day chooses an annotation: unticking a folder leaves none of them out.
      words: "The " + counted + " you recorded on the days selected, redacted to protect privacy.",
      from: formats.length
    });
  }
  formats.push({
    level: "redacted_highlights",
    name: "Redacted records of highlighted steps, metadata only for the rest of the selected range.",
    built: true
  });
  // Redaction policy 0 leaves file names, paths and project names in a step's tool input and output
  // (docs/export/redaction-rules.md), so the row says they can go.
  rows.push({
    words: "Rich transcripts for only the steps you highlighted, redacted to protect privacy. " +
      "They can hold file names, folder paths and commands.",
    from: formats.length
  });
  formats.push({ level: "redacted", name: "A redacted record", built: false });
  rows.push({ words: "Rich transcripts for all sessions selected, redacted to protect privacy.", from: formats.length });

  var table = { columns: [], rows: [] };
  for (var index = 0; index < formats.length; index++) {
    table.columns.push({
      level: formats[index].level,
      name: formats[index].name,
      built: formats[index].built,
      chosen: formats[index].level === chosen
    });
  }
  for (var rowIndex = 0; rowIndex < rows.length; rowIndex++) {
    var marks = [];
    // A row's `from` is the first column, counted from 1, that includes it: every later format does too.
    for (var column = 1; column <= formats.length; column++) {
      marks.push(column >= rows[rowIndex].from);
    }
    table.rows.push({ words: rows[rowIndex].words, marks: marks });
  }
  return table;
}

// The lines of Review's two lists. What the person wrote comes first, then the metadata in one line; the
// annotations go only when the format chosen holds them, and are named as excluded otherwise.
function historyReviewLists(found, history) {
  var counts = historyStepCounts(found, history);
  var agentApps = Object.keys(counts.by_application).length;
  var lists = {
    goes: [
      "What you wrote in this export summary, first in the export",
      "Metadata about " + counts.total + (counts.total === 1 ? " step" : " steps") + " across " +
        agentApps + (agentApps === 1 ? " agent app" : " agent apps")
    ],
    stays: []
  };
  var counted = annotationsCounted(historyNotesAndMistakes(found, history));
  var level = historySharingLevel(found, history);
  // The format with the highlighted steps' records holds the annotations too: each format holds the one
  // before it (docs/export/metadata-export.md, "The tiers").
  if (counted !== "" && (level === "notes_and_mistakes" || level === "redacted_highlights")) {
    lists.goes.push("The " + counted + " you recorded on the days selected, redacted to protect privacy");
  } else {
    lists.stays.push("Notes and mistakes you marked during work blocks");
  }
  if (level === "redacted_highlights") {
    lists.goes.push("Rich transcripts of only the steps you highlighted, redacted to protect privacy");
    // A highlighted step carries its tool input and output, which redaction leaves file names and paths in.
    lists.goes.push("File names, folder paths and commands in the steps you highlighted");
  }
  var activity = historyActivityThatGoes(found, history);
  if (activity !== null) {
    lists.goes.push("Your own activity from ActivityWatch during your work blocks: " + durationInWords(activity.at_the_keyboard_seconds) +
      " in " + activityApplicationsWords(activity));
    lists.stays.push("Window titles and web addresses from ActivityWatch");
  }
  if (level === "redacted_highlights") {
    lists.stays.push("File names, folder paths and project names in the steps you did not highlight");
    lists.stays.push("Rich transcripts of the steps you did not highlight");
  } else {
    lists.stays.push("File names, folder paths and project names");
    lists.stays.push("Rich transcripts of any steps");
  }
  return lists;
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

// The most highlights a person can make, as many as goodall.surfaces.history_share reads (MOST_MOMENTS).
var MOST_HIGHLIGHTS = 50;

// Every step that goes, across the days, in the order the list shows them. The steps of a highlight's range
// are the ones from its `first` to its `last` in this order, whatever application took them.
function historyStepOrder(found, history) {
  var order = [];
  var days = historyDaysInRange(found, history);
  for (var index = 0; index < days.length; index++) {
    for (var stepIndex = 0; stepIndex < days[index].steps.length; stepIndex++) {
      order.push({ day: days[index].day, step: days[index].steps[stepIndex] });
    }
  }
  return order;
}

// Where a step is in `order`, or -1 when it is not among the steps that go.
function placeInOrder(order, address) {
  for (var index = 0; index < order.length; index++) {
    if (sameAddress(order[index].step.address, address)) {
      return index;
    }
  }
  return -1;
}

// The places in `order` where each highlight starts and ends: [{ from, to }], one for each highlight, in the
// order made. A highlight with an end among the steps that no longer go has -1 for it.
function highlightPlaces(order, history) {
  var places = [];
  for (var index = 0; index < history.highlights.length; index++) {
    places.push({ from: placeInOrder(order, history.highlights[index].first), to: placeInOrder(order, history.highlights[index].last) });
  }
  return places;
}

// Highlight a step, or take it back out of the highlights.
//  - A step in no highlight: when it is right next to a highlight's range (the step before its first or after
//    its last), the range grows to hold it, and joins the next highlight when the two now touch; otherwise it
//    is a new highlight, numbered after the others.
//  - The first or last step of a longer range: the range gets shorter by that step.
//  - The only step of a highlight, or a step inside a range: the whole highlight goes, and the ones after it
//    are numbered again.
function toggleHistoryHighlight(found, history, address) {
  var order = historyStepOrder(found, history);
  var place = placeInOrder(order, address);
  if (place === -1) {
    return;
  }
  var places = highlightPlaces(order, history);
  for (var index = 0; index < places.length; index++) {
    if (place < places[index].from || place > places[index].to) {
      continue;
    }
    var highlight = history.highlights[index];
    if (places[index].from === places[index].to) {
      history.highlights.splice(index, 1);
    } else if (place === places[index].from) {
      highlight.first = order[place + 1].step.address;
    } else if (place === places[index].to) {
      highlight.last = order[place - 1].step.address;
    } else {
      history.highlights.splice(index, 1);
    }
    return;
  }
  if (history.highlights.length >= MOST_HIGHLIGHTS) {
    return;
  }
  for (var nextIndex = 0; nextIndex < places.length; nextIndex++) {
    if (places[nextIndex].to === place - 1) {
      history.highlights[nextIndex].last = address;
      joinHighlightsThatTouch(order, history, nextIndex);
      return;
    }
    if (places[nextIndex].from === place + 1) {
      history.highlights[nextIndex].first = address;
      joinHighlightsThatTouch(order, history, nextIndex);
      return;
    }
  }
  history.highlights.push({ first: address, last: address, note: "", before_minutes: STARTING_WINDOW_MINUTES, after_minutes: STARTING_WINDOW_MINUTES });
}

// After a highlight grew, join it with a highlight it now touches: the one made first keeps its number and
// the context it chose on the outer sides.
function joinHighlightsThatTouch(order, history, index) {
  var places = highlightPlaces(order, history);
  for (var other = 0; other < places.length; other++) {
    if (other === index) {
      continue;
    }
    var earlier = places[other].from < places[index].from ? other : index;
    var later = earlier === other ? index : other;
    if (places[earlier].to + 1 !== places[later].from) {
      continue;
    }
    var keep = Math.min(index, other);
    var drop = Math.max(index, other);
    var kept = history.highlights[keep];
    kept.first = history.highlights[earlier].first;
    kept.last = history.highlights[later].last;
    kept.before_minutes = history.highlights[earlier].before_minutes;
    kept.after_minutes = history.highlights[later].after_minutes;
    // Both notes stay, the earlier one first.
    var notes = [history.highlights[earlier].note, history.highlights[later].note].filter(function (note) { return note.trim() !== ""; });
    kept.note = notes.join(" ");
    history.highlights.splice(drop, 1);
    return;
  }
}

// The number of the highlight a step is in, or 0 when it is in none; `numbers` is from highlightNumbers.
function highlightNumbers(found, history) {
  var order = historyStepOrder(found, history);
  var places = highlightPlaces(order, history);
  var numbers = {};
  for (var index = 0; index < places.length; index++) {
    if (places[index].from === -1 || places[index].to === -1) {
      continue;
    }
    for (var place = places[index].from; place <= places[index].to; place++) {
      if (!numbers[addressKey(order[place].step.address)]) {
        numbers[addressKey(order[place].step.address)] = index + 1;
      }
    }
  }
  return numbers;
}

// How many looks the page has for telling highlights apart (highlight-look-1 and on, setup_page.html). After the
// last one they start again, so the number, which is always shown beside the look, is what tells them apart.
var HIGHLIGHT_LOOKS = 4;

function highlightLook(number) {
  return "highlight-look-" + ((number - 1) % HIGHLIGHT_LOOKS + 1);
}

// The highlights that still hold, each with its number (the order made), its first and last steps (each with
// its day), how many steps its range holds, and the stretch of time it shares: `started_at` and `ended_at`
// are seconds since 1970, or null for a side that reaches to the edge of the days chosen. A highlight with an
// end the answers no longer include is not among them.
function historyHighlights(found, history) {
  var order = historyStepOrder(found, history);
  var places = highlightPlaces(order, history);
  var highlights = [];
  for (var index = 0; index < places.length; index++) {
    if (places[index].from === -1 || places[index].to === -1 || places[index].to < places[index].from) {
      continue;
    }
    var chosen = history.highlights[index];
    var first = order[places[index].from];
    var last = order[places[index].to];
    highlights.push({
      number: index + 1,
      first: first,
      last: last,
      step_count: places[index].to - places[index].from + 1,
      note: chosen.note.trim(),
      before_minutes: chosen.before_minutes,
      after_minutes: chosen.after_minutes,
      started_at: chosen.before_minutes === null ? null : stepSeconds(first.step) - chosen.before_minutes * 60,
      ended_at: chosen.after_minutes === null ? null : stepSeconds(last.step) + chosen.after_minutes * 60
    });
  }
  return highlights;
}

// Forget each highlight the answers no longer include, so the export is never given a step it does not hold.
// A range that lost only some of its steps is forgotten whole.
function dropHighlightsLeftOut(found, history) {
  var order = historyStepOrder(found, history);
  var places = highlightPlaces(order, history);
  var kept = [];
  for (var index = 0; index < places.length; index++) {
    if (places[index].from !== -1 && places[index].to !== -1 && places[index].from <= places[index].to) {
      kept.push(history.highlights[index]);
    }
  }
  history.highlights = kept;
  history.open_highlight = Math.max(1, Math.min(history.open_highlight, kept.length));
}

// Reach further (direction 1) or less far (direction -1) on one side of one highlight's context: "before" its
// first step, or "after" its last. `index` is the highlight's place in history.highlights (its number less one).
function widenHistoryWindow(history, index, side, direction) {
  var highlight = history.highlights[index];
  var place = side === "before" ? "before_minutes" : "after_minutes";
  var at = WINDOW_MINUTES.indexOf(highlight[place]) + direction;
  if (at >= 0 && at < WINDOW_MINUTES.length) {
    highlight[place] = WINDOW_MINUTES[at];
  }
}

// True when a step is inside any highlight's context, both ends kept, as the export keeps them
// (goodall.export.evidence_header.ContextWindow.holds). With no highlight, every step is.
function stepIsInWindow(highlights, step) {
  if (highlights.length === 0) {
    return true;
  }
  var seconds = stepSeconds(step);
  for (var index = 0; index < highlights.length; index++) {
    var started = highlights[index].started_at;
    var ended = highlights[index].ended_at;
    if ((started === null || seconds >= started) && (ended === null || seconds <= ended)) {
      return true;
    }
  }
  return false;
}

// The highlights whose context holds a step, in the order made; none when there is no highlight.
function highlightsAround(highlights, step) {
  var around = [];
  for (var index = 0; index < highlights.length; index++) {
    if (stepIsInWindow([highlights[index]], step)) {
      around.push(highlights[index]);
    }
  }
  return around;
}

// How many steps each application has inside the highlights' context, among the steps that go: what the
// export will hold.
function historyWindowCounts(found, history) {
  var highlights = historyHighlights(found, history);
  var counts = {};
  var total = 0;
  var days = historyDaysInRange(found, history);
  for (var index = 0; index < days.length; index++) {
    for (var stepIndex = 0; stepIndex < days[index].steps.length; stepIndex++) {
      var step = days[index].steps[stepIndex];
      if (stepIsInWindow(highlights, step)) {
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

// One highlight's context as a person reads it: "Thu 3 Dec 2026, 18:05 to 18:35", with
// the day said again only when it ends on another day.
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
// highlighted (the number of its highlight, or 0). `windows` are the parts of the row each highlight's
// context covers, from 0 to 1, as many as cover any of it. A hidden application's steps
// are left out, as the list leaves them out.
function historyOverview(found, history) {
  var days = historyDaysInRange(found, history);
  var terms = historySearchTerms(history.search);
  var highlights = historyHighlights(found, history);
  var numbers = highlightNumbers(found, history);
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
        marked: numbers[addressKey(step.address)] || 0
      });
    }
    var bands = [];
    // When this day began, by the clock its steps are listed in.
    var midnight = stepSeconds(day.steps[0]) - secondsOfDay(day.steps[0].time);
    for (var highlightIndex = 0; highlightIndex < highlights.length; highlightIndex++) {
      var from = highlights[highlightIndex].started_at === null ? start : Math.max(start, highlights[highlightIndex].started_at - midnight);
      var to = highlights[highlightIndex].ended_at === null ? end : Math.min(end, highlights[highlightIndex].ended_at - midnight);
      if (to >= from) {
        bands.push({ from: (from - start) / span, to: (to - start) / span, number: highlights[highlightIndex].number });
      }
    }
    rows.push({ day: day.day, ticks: ticks, windows: bands, activity: activityLane(found, history, day.day, start, span) });
  }
  return { start: start, end: end, rows: rows, has_activity: historyActivityThatGoes(found, history) !== null && !history.hidden_applications.ActivityWatch };
}

// The activity lane of one day's row: where, from 0 to 1 across the row, the person was at the keyboard or
// away, clipped to the hours the row shows. Empty when the activity is left out, hidden or none that day.
function activityLane(found, history, day, start, span) {
  var lane = [];
  if (historyActivityThatGoes(found, history) === null || history.hidden_applications.ActivityWatch) {
    return lane;
  }
  var spans = found.activity.spans;
  for (var index = 0; index < spans.length; index++) {
    if (spans[index].day !== day) {
      continue;
    }
    var from = Math.max(spans[index].from, start);
    var to = Math.min(spans[index].to, start + span);
    if (to > from) {
      lane.push({ from: (from - start) / span, to: (to - start) / span, away: spans[index].kind === "away_from_keyboard" });
    }
  }
  return lane;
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

// The most characters a highlight's note can hold, as goodall.surfaces.history_share reads (MAXIMUM_WORDS_CHARACTERS).
var MOST_NOTE_CHARACTERS = 1000;

// The place a highlight's note is named by in the problems: its number, as the person sees it.
function highlightNotePlace(number) {
  return "history.highlight_note." + number;
}

// What is wrong with one highlight's note, or "" when nothing is. The words go in the export, so a key is refused.
function highlightNoteProblem(note) {
  if (looksLikeAKey(note) || looksLikeAReference(note)) {
    return "This looks like a key or a secret reference. Take it out: these words go in the export.";
  }
  if (note.length > MOST_NOTE_CHARACTERS) {
    return "A note can hold at most " + MOST_NOTE_CHARACTERS + " characters. Shorten it.";
  }
  return "";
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
  var withWork = 0;
  var going = 0;
  var folderAppsGoing = [];
  for (var appIndex = 0; appIndex < inventory.applications.length; appIndex++) {
    var application = inventory.applications[appIndex];
    if (application.sessions === 0) {
      continue;
    }
    withWork += 1;
    if (application.left_out) {
      continue;
    }
    going += 1;
    if (AGENT_APPS[appIndex].arranged_in_folders) {
      folderAppsGoing.push(application.name);
    }
  }
  var unplacedGoes = history.include_unplaced && inventory.unplaced > 0;
  if (withWork === 0) {
    problems["history.folders"] = "Goodall found no " + namesInWords(agentAppNames(), "or") + " work in these days. Go back and choose other days.";
  } else if (going === 0) {
    problems["history.folders"] = "Include at least one agent app, or there is nothing to share.";
  } else if (folderAppsGoing.length > 0 && tickedCount === 0 && !unplacedGoes) {
    problems["history.folders"] = "Tick at least one folder, or leave out " + namesInWords(folderAppsGoing, "and") + ".";
  } else if (unplacedGoes && tickedCount < inventory.folders.length) {
    problems["history.folders"] = "Goodall cannot yet leave a folder out and keep the sessions it could not place. Tick every folder, or untick that group.";
  }
  var sharingLevel = historySharingLevel(found, history);
  if (SHARING_LEVELS_BUILT.indexOf(sharingLevel) === -1) {
    problems["history.sharing_level"] = "Choose a format that can be chosen: a redacted record is not built yet for history.";
  } else if (sharingLevel === "redacted_highlights" && historyHighlights(found, history).length === 0) {
    // goodall.surfaces.history_share refuses this too (no_highlight_failure): the highlights say whose records go.
    problems["history.sharing_level"] = "Highlight the step where it went wrong, or choose another format: this one shares only the records of the steps you highlight.";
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
  var highlights = historyHighlights(found, history);
  for (var highlightIndex = 0; highlightIndex < highlights.length; highlightIndex++) {
    var noteProblem = highlightNoteProblem(highlights[highlightIndex].note);
    if (noteProblem) {
      problems[highlightNotePlace(highlights[highlightIndex].number)] = noteProblem;
    }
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
  var places = HISTORY_SCREENS[historyScreenIndex(screenId)].places.slice();
  if (screenId === "moment") {
    // The notes on the highlights are on this screen; how many there are depends on the highlights.
    for (var place in problems) {
      if (place.indexOf("history.highlight_note.") === 0) {
        places.push(place);
      }
    }
  }
  var onScreen = {};
  for (var index = 0; index < places.length; index++) {
    if (problems[places[index]]) {
      onScreen[places[index]] = problems[places[index]];
    }
  }
  return onScreen;
}

// One highlight in a sentence: its step, or its first and last steps.
function highlightForPeople(highlight) {
  var first = highlight.first;
  var last = highlight.last;
  if (highlight.step_count === 1) {
    return dayForPeople(first.day) + " at " + first.step.time + ", in " + first.step.application + ": " + stepForPeople(first.step) + ".";
  }
  var to = first.day === last.day ? last.step.time : dayForPeople(last.day) + " at " + last.step.time;
  return highlight.step_count + " steps from " + dayForPeople(first.day) + " at " + first.step.time + " to " + to +
    ", starting in " + first.step.application + ": " + stepForPeople(first.step) + ".";
}

// The evidence header as the export will open, as far as the answers say
// it: the labels are the export's own (docs/export/evidence-header.md),
// and goodall fills in the rest from the records when it makes the export.
function historyEvidencePreview(found, history) {
  var inventory = historyInventory(found, history);
  var counts = historyWindowCounts(found, history);
  var highlights = historyHighlights(found, history);
  var acted = [];
  for (var index = 0; index < inventory.applications.length; index++) {
    var application = inventory.applications[index];
    var steps = counts.by_application[application.name] || 0;
    if (steps > 0) {
      acted.push(application.name + ": " + steps + (steps === 1 ? " step" : " steps"));
    }
  }
  // The export holds the whole range, and the context only marks it (goodall-5cxp), so the range is always said.
  var when = "Records from " + rangeForPeople(history) + ".";
  if (highlights.length === 1) {
    when = "The context chosen by the person: " + windowForPeople(highlights[0], history) + ". " + when;
  } else if (highlights.length > 1) {
    var windows = [];
    for (var windowIndex = 0; windowIndex < highlights.length; windowIndex++) {
      windows.push("highlight " + highlights[windowIndex].number + ", " + windowForPeople(highlights[windowIndex], history));
    }
    when = "The context chosen by the person: " + windows.join("; ") + ". " + when;
  }
  if (history.discovered_on.trim()) {
    when += " Discovered: " + dayForPeople(history.discovered_on.trim()) + ".";
  }
  var choiceWords = { yes: "yes", no: "no", partly: "partly", unknown: "not sure" };
  var harmed = "Lost: " + (history.lost.trim() || "not recorded") + ". Can be undone: " + choiceWords[history.can_be_undone] +
    ". Recovered: " + choiceWords[history.recovered] + ".";
  var moment = "No step highlighted.";
  if (highlights.length > 0) {
    var sentences = [];
    for (var highlightIndex = 0; highlightIndex < highlights.length; highlightIndex++) {
      sentences.push("Highlight " + highlights[highlightIndex].number + ": " + highlightForPeople(highlights[highlightIndex]));
    }
    moment = sentences.join(" ");
    for (var noteIndex = 0; noteIndex < highlights.length; noteIndex++) {
      if (highlights[noteIndex].note !== "") {
        moment += " Note on highlight " + highlights[noteIndex].number + ": \u201c" + highlights[noteIndex].note + "\u201d";
      }
    }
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

// A step's event address as a TOML inline table: { kept_in = "...", path = "...", position = 11, kind = "tool_call" }.
function addressInlineTable(address) {
  var parts = ["kept_in = " + tomlString(address.kept_in), "path = " + tomlString(address.path), "position = " + address.position];
  if (address.content_block !== null && address.content_block !== undefined) {
    parts.push("content_block = " + address.content_block);
  }
  parts.push("kind = " + tomlString(address.kind));
  return "{ " + parts.join(", ") + " }";
}

// The answers file the history path saves, in the format docs/surfaces/setup-page.md describes.
// The sources of the agent apps the export is to leave out. They are the ones the person left out. When no app with
// folders goes, those are named too, so that the file, which then names no folder, can never be read as "every folder".
function historyAgentAppsLeftOut(inventory) {
  var folderAppsGo = false;
  for (var index = 0; index < inventory.applications.length; index++) {
    if (AGENT_APPS[index].arranged_in_folders && !inventory.applications[index].left_out && inventory.applications[index].sessions > 0) {
      folderAppsGo = true;
    }
  }
  var sources = [];
  for (var appIndex = 0; appIndex < AGENT_APPS.length; appIndex++) {
    if (inventory.applications[appIndex].left_out || (AGENT_APPS[appIndex].arranged_in_folders && !folderAppsGo)) {
      sources.push(AGENT_APPS[appIndex].source);
    }
  }
  return sources;
}

function historyAnswersFileText(found, history, oneTimeCode) {
  var lines = [];
  lines.push("# A goodall answers file for sharing history, saved by the setup page.");
  lines.push("# It holds what you typed about what happened, and no secrets.");
  lines.push("schema_version = " + ANSWERS_SCHEMA_VERSION);
  lines.push("one_time_code = " + tomlString(oneTimeCode));
  lines.push("starting_point = " + tomlString(HISTORY_STARTING_POINT));
  lines.push("since = " + history.since.trim());
  lines.push("until = " + history.until.trim());
  lines.push("sharing_level = " + tomlString(historySharingLevel(found, history)));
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
  lines.push("include_unplaced = " + (history.include_unplaced && inventory.unplaced > 0 ? "true" : "false"));
  var leftOut = historyAgentAppsLeftOut(inventory);
  for (var leftIndex = 0; leftIndex < leftOut.length; leftIndex++) {
    leftOut[leftIndex] = tomlString(leftOut[leftIndex]);
  }
  lines.push("agent_apps_left_out = [" + leftOut.join(", ") + "]");
  // Said only when goodall holds activity in the days chosen: with none, the page never mentioned it.
  var activity = historyActivity(found, history);
  if (activity !== null) {
    lines.push("");
    lines.push("[activity]");
    lines.push("include = " + (activity.left_out ? "false" : "true"));
  }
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
  var highlights = historyHighlights(found, history);
  for (var highlightIndex = 0; highlightIndex < highlights.length; highlightIndex++) {
    var highlight = highlights[highlightIndex];
    lines.push("");
    lines.push("# Highlight " + highlight.number + ": a step, or a range of steps, where it went wrong, by its place in the records.");
    lines.push("[[highlight]]");
    lines.push("first = " + addressInlineTable(highlight.first.step.address));
    if (highlight.step_count > 1) {
      lines.push("last = " + addressInlineTable(highlight.last.step.address));
    }
    if (highlight.note !== "") {
      lines.push("note = " + tomlString(highlight.note));
    }
    if (highlight.started_at !== null || highlight.ended_at !== null) {
      lines.push("# The context to share around it: what every application did between these two times.");
      lines.push("[highlight.window]");
      if (highlight.started_at !== null) {
        lines.push("started_at = " + isoSeconds(highlight.started_at));
      }
      if (highlight.ended_at !== null) {
        lines.push("ended_at = " + isoSeconds(highlight.ended_at));
      }
    }
  }
  return lines.join("\n") + "\n";
}
