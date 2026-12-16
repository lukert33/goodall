// The setup page's history path, drawn: the screens of the wizard a person
// clicks through to share what already happened on this Mac.
// goodall.surfaces.setup_page copies this file, unchanged, into the setup
// page's own script, which gives it `state`, `starting`, escapeHtml and the
// field helpers (fieldId, fieldHeading, namedBy, problemLine, choiceField).
//
// It decides nothing: every count, list and check comes from the portable
// part (setup_page_history.js), which the tests run without a browser. The
// screens, in order: what happened and when, what is on this Mac in those
// days, the steps to read, search and mark with the context to share around
// them, what leaves, and the review with the Make the export button. The first screen (the two
// choices) is choosePath in setup_page.html, and the last (Done) is a page
// goodall writes once the export is made
// (goodall.surfaces.history_summary_page).

// The names of all seven screens, for the line of steps at the top.
var WIZARD_STEP_NAMES = ["Start", "What happened", "On this Mac", "Mark areas of special concern", "Choose export format", "Review", "Done"];

function found() {
  return starting.history;
}

function countOf(number, one, many) {
  return number + " " + (number === 1 ? one : many);
}

// The line of steps: where the person is among the seven screens, `current` counting from 0.
function wizardSteps(current) {
  var html = '<ol class="wizard-steps" aria-label="Steps">';
  for (var index = 0; index < WIZARD_STEP_NAMES.length; index++) {
    var kind = index < current ? "done" : index === current ? "now" : "";
    var name = WIZARD_STEP_NAMES[index];
    // A screen already completed on the history path can be gone back to by its name (the first name is the
    // two choices, which Back reaches; the screens are 1 to 5 and the last name is the Done page).
    if (index < current && index >= 1 && index <= HISTORY_SCREENS.length && state.path === HISTORY_STARTING_POINT) {
      name = '<button class="step-name" data-action="history-goto" data-screen="' + HISTORY_SCREENS[index - 1].id + '">' + name + "</button>";
    }
    html += '<li class="' + kind + '"' + (index === current ? ' aria-current="step"' : "") + '><span class="num">' + (index + 1) + "</span> " + name + "</li>";
  }
  return html + "</ol>";
}

// Back and Next. Back on the first screen returns to the two choices.
function wizardButtons(screenId, nextWords) {
  var index = historyScreenIndex(screenId);
  var html = '<div class="wizard-buttons"><button class="plain" data-action="history-back">Back</button>';
  if (index < HISTORY_SCREENS.length - 1) {
    html += '<button class="finish-button" data-action="history-next">' + (nextWords || "Next") + "</button>";
  }
  return html + "</div>";
}

function dateField(place, name, help, earliest, latest) {
  var id = fieldId(place);
  return '<div class="field">' + fieldHeading(id, name, help) +
    '<input type="date"' + namedBy(id) + ' data-field="' + place + '" value="' + escapeHtml(valueAt(place)) + '" min="' + escapeHtml(earliest) + '" max="' + escapeHtml(latest) + '">' +
    problemLine(place) + "</div>";
}

function textAreaField(place, name, help) {
  var id = fieldId(place);
  return '<div class="field">' + fieldHeading(id, name, help) +
    '<textarea class="short"' + namedBy(id) + ' data-field="' + place + '">' + escapeHtml(valueAt(place)) + "</textarea>" +
    problemLine(place) + "</div>";
}

// What the range holds, redrawn as the dates change: the days with work on this Mac, and the count in the range.
function rangeSummary() {
  var days = found().days;
  if (days.length === 0) {
    return '<p class="small muted">Goodall found no ' + filledInWords("agent apps", namesInWords(agentAppNames(), "or")) + ' history on this Mac.</p>';
  }
  var html = '<p class="small muted" id="history-days-name">Days your agents worked on this Mac.</p><div class="day-chips" role="group" aria-labelledby="history-days-name">';
  for (var index = 0; index < days.length; index++) {
    var inRange = dayIsInRange(state.history, days[index].day);
    html += '<button class="day-chip' + (inRange ? " on" : "") + '" data-action="history-day" data-day="' + days[index].day + '" aria-pressed="' + (inRange ? "true" : "false") + '">' +
      "<strong>" + escapeHtml(dayForPeople(days[index].day).replace(/ [0-9]{4}$/, "")) + "</strong> " + countOf(days[index].steps.length, "step", "steps") + "</button>";
  }
  html += "</div>";
  var counts = historyStepCounts(found(), state.history);
  var inventory = historyInventory(found(), state.history);
  var sessions = 0;
  var names = [];
  for (var applicationIndex = 0; applicationIndex < inventory.applications.length; applicationIndex++) {
    sessions += inventory.applications[applicationIndex].sessions;
    if (inventory.applications[applicationIndex].sessions > 0) {
      names.push(inventory.applications[applicationIndex].name);
    }
  }
  if (sessions === 0) {
    return html + '<p class="range-total">Nothing was recorded in this range.</p>';
  }
  return html + '<p class="range-total"><strong>' + escapeHtml(rangeForPeople(state.history)) + ":</strong> " + countOf(counts.total, "step", "steps") + " in " +
    countOf(sessions, "session", "sessions") + ", from " + filledInWords("agent apps", namesInWords(names, "and")) + ".</p>";
}

// The person's words come first, as the screen's title does, and the short
// questions sit side by side so the whole screen is read in one look.
function happenedScreen() {
  return "<h1>What happened, and when</h1>" +
    '<p class="muted lead">Say it in your own words. They open the export, so whoever reads it knows what you say happened.</p>' +
    textAreaField("history.statement", "What happened", "One or two sentences.") +
    '<div class="field-pair">' +
    textField("history.environment", "Where it happened", "Optional. A few words about the system.") +
    textField("history.lost", "What was lost", "Optional. A few words.") +
    "</div>" +
    '<div class="quick-row">' +
    dateField("history.discovered_on", "The day you found out", "Optional.", found().first_day, found().last_day) +
    '<div class="quick"><h3 id="history-undone-question" class="name">Can it be undone?</h3>' +
    choiceField("can_be_undone", "history.can_be_undone", [
      { value: "yes", title: "Yes", note: "", text: "" },
      { value: "no", title: "No", note: "", text: "" },
      { value: "unknown", title: "Not sure", note: "", text: "" }
    ], "history-undone-question") + "</div>" +
    '<div class="quick"><h3 id="history-recovered-question" class="name">Was it recovered?</h3>' +
    choiceField("recovered", "history.recovered", [
      { value: "yes", title: "Yes", note: "", text: "" },
      { value: "partly", title: "Partly", note: "", text: "" },
      { value: "no", title: "No", note: "", text: "" },
      { value: "unknown", title: "Not sure", note: "", text: "" }
    ], "history-recovered-question") + "</div>" +
    "</div>" +
    "<h2>Which days to share</h2>" +
    '<div class="date-pair">' +
    dateField("history.since", "From", "The first day to share.", found().first_day, found().last_day) +
    dateField("history.until", "To", "The last day to share.", state.history.since || found().first_day, found().last_day) +
    "</div>" +
    '<div data-live="history-range">' + rangeSummary() + "</div>" +
    wizardButtons("happened");
}

// One tick box of the found screen. The same folder can be listed under two
// applications; either box ticks it for both, because the export chooses by folder.
function folderTick(id, attribute, ticked, name, sessions) {
  return '<div class="found-row"><input type="checkbox" id="' + id + '" aria-labelledby="' + id + '-name" aria-describedby="' + id + '-help" ' + attribute +
    (ticked ? " checked" : "") + '><label for="' + id + '" id="' + id + '-name">' + name + '</label><span class="count" id="' + id + '-help">' + sessions + "</span></div>";
}

// The ActivityWatch card, drawn only when goodall holds activity from inside a work block on the days chosen
// (historyActivity is null otherwise). It is not an agent app: its box is its own, and with it unticked the
// card stays and says "Left out", as an agent app's card does. Applications goodall has no name for are summed
// in one line that names none.
function activityCard(activity) {
  var html = '<div class="found-card"><div class="found-head"><span class="app-name app-activity">ActivityWatch</span><span class="count">' +
    (activity.left_out ? "Left out" : "<strong>" + durationForPeople(activity.at_the_keyboard_seconds) + "</strong> at the keyboard") + "</span></div>" +
    folderTick("found-aw", "data-history-activity", !activity.left_out, "Include ActivityWatch", activityApplicationsWords(activity));
  if (activity.left_out) {
    return html + "</div>";
  }
  html += '<ul class="by-day">';
  var shown = activity.applications.slice(0, 3);
  var rest = activity.applications.slice(3);
  for (var index = 0; index < shown.length; index++) {
    html += "<li><span>" + escapeHtml(shown[index].name) + "</span><span>" + durationForPeople(shown[index].seconds) + "</span></li>";
  }
  var restSeconds = activity.others_seconds;
  for (var restIndex = 0; restIndex < rest.length; restIndex++) {
    restSeconds += rest[restIndex].seconds;
  }
  if (restSeconds > 0) {
    var restName = rest.length > 0 && activity.others_seconds === 0 ? countOf(rest.length, "other", "others") : "Other applications";
    html += "<li><span>" + restName + "</span><span>" + durationForPeople(restSeconds) + "</span></li>";
  }
  return html + "</ul>" + '<p class="muted found-note">What you were doing yourself during your work blocks: which application was in front and when you were away. ' +
    "Window titles and web addresses stay on this Mac.</p></div>";
}

function foundScreen() {
  var inventory = historyInventory(found(), state.history);
  var counts = historyStepCounts(found(), state.history);
  var html = "<h1>What&rsquo;s on this Mac</h1>" +
    '<p class="muted lead">What your agents recorded on ' + escapeHtml(rangeForPeople(state.history)) + ". Untick an agent app or a folder to leave it out.</p>";
  for (var index = 0; index < inventory.applications.length; index++) {
    var application = inventory.applications[index];
    var unit = AGENT_APPS[index].unit;
    // The head counts steps and the rows count sessions, so one card never says the same number twice.
    var steps = counts.by_application[application.name] || 0;
    html += '<div class="found-card' + (application.sessions ? "" : " nothing") + '"><div class="found-head"><span class="app-name app-' + index + '">' + application.name + '</span><span class="count">' +
      (!application.sessions ? "Nothing in these days" : application.left_out ? "Left out" : "<strong>" + steps + "</strong> " + (steps === 1 ? "step" : "steps")) + "</span></div>";
    if (application.sessions > 0) {
      html += folderTick("found-" + index + "-all", 'data-history-agent-app="' + application.name + '"', !application.left_out,
        "Include " + application.name, countOf(application.sessions, unit[0], unit[1]));
    }
    // The folders of an app left out are not shown: nothing in them goes from this app, ticked or not.
    for (var projectIndex = 0; !application.left_out && projectIndex < application.projects.length; projectIndex++) {
      var project = application.projects[projectIndex];
      html += folderTick("found-" + index + "-" + projectIndex, 'data-history-folder="' + escapeHtml(project.folder) + '"', !state.history.unticked[project.folder],
        '<span class="mono">' + escapeHtml(folderForPeople(project.folder, found().home_folder)) + "</span>", countOf(project.sessions, unit[0], unit[1]));
    }
    if (!application.left_out && application.unplaced > 0) {
      html += folderTick("found-" + index + "-unplaced", "data-history-unplaced", state.history.include_unplaced,
        "Work goodall could not place in a folder", countOf(application.unplaced, unit[0], unit[1]));
    }
    if (application.sessions > 0 && !application.chosen_by_folder) {
      html += '<p class="muted found-note">' + application.name + " does not arrange sessions in folders, so you can only filter out dates, or leave " +
        application.name + " out of this export entirely.</p>";
    }
    html += "</div>";
  }
  var activity = historyActivity(found(), state.history);
  if (activity !== null) {
    html += activityCard(activity);
  }
  html += problemLine("history.folders");
  if (activity !== null && !activity.left_out) {
    html += '<p class="range-total"><strong>' + countOf(counts.total, "step", "steps") + " and " + durationForPeople(activity.at_the_keyboard_seconds) +
      " of your own activity during your work blocks go in the export.</strong> For each step: when it happened, what kind of step it was, and which tool. " +
      "For your own activity: the application and the times. No prompts, replies, commands or window titles.</p>";
  } else {
    html += '<p class="range-total"><strong>' + countOf(counts.total, "step goes", "steps go") + " in the export.</strong> " +
      "For each one: when it happened, what kind of step it was, and which tool. No prompts, replies or commands.</p>";
  }
  return html + wizardButtons("found");
}

function applicationClass(name) {
  return "app-" + HISTORY_APPLICATIONS.indexOf(name);
}

// ---------------------------------------------------------------------------
// Screen 4, "Mark areas of special concern": the timeline at two levels at once.
//
// Above, the overview: the whole range as a strip, one row a day, each
// step a tick in its application's color, so busy stretches read as dense
// ones. It shows where the search's matches and the marked steps are, the
// context window as a band, and a box for the part of the list on screen.
// Clicking or dragging on it moves the list to that time.
//
// Below, the list: every step, to open and read, and to mark. A search
// opens the steps that match and folds the runs between them into a line.
//
// The search box is drawn once and kept, so the cursor stays in it; what
// depends on the answers (the overview, the list, the tray) is redrawn by
// refreshMoment. Nothing here decides anything: which steps match, which
// are in the window and where a tick falls all come from the portable part.

// The longest line of a step's contents shown beside it while it is closed.
var PREVIEW_CHARACTERS = 110;

function stepKey(step) {
  return addressKey(step.address);
}

// `text` safe for the page, with every place one of the search's words is found marked.
function highlighted(text, terms) {
  if (terms.length === 0) {
    return escapeHtml(text);
  }
  var lower = text.toLowerCase();
  // Each place a word is found, as [start, end), then joined where they touch or overlap.
  var found = [];
  for (var termIndex = 0; termIndex < terms.length; termIndex++) {
    var from = lower.indexOf(terms[termIndex]);
    while (from !== -1) {
      found.push([from, from + terms[termIndex].length]);
      from = lower.indexOf(terms[termIndex], from + terms[termIndex].length);
    }
  }
  found.sort(function (first, second) { return first[0] - second[0]; });
  var html = "";
  var written = 0;
  for (var index = 0; index < found.length; index++) {
    var start = Math.max(found[index][0], written);
    var end = found[index][1];
    if (end <= start) {
      continue;
    }
    html += escapeHtml(text.slice(written, start)) + "<mark>" + escapeHtml(text.slice(start, end)) + "</mark>";
    written = end;
  }
  return html + escapeHtml(text.slice(written));
}

// One line of a step's contents, to show beside it while it is closed. A
// tool call's contents open with the tool's name, which the row says already.
function previewOf(step) {
  var text = step.contents || "";
  if (step.kind === "tool_call" && text.indexOf("\n") !== -1) {
    // The line after the tool's name is the command, or the start of what the tool was given.
    text = text.split("\n")[1];
  }
  text = text.replace(/\s+/g, " ").trim();
  if (text.length > PREVIEW_CHARACTERS) {
    text = text.slice(0, PREVIEW_CHARACTERS) + "…";
  }
  return text;
}

// A step's contents, opened: the text goodall read from the record, and a line when it is not all of it.
function contentsBlock(step, terms) {
  if (step.contents === null || step.contents === undefined) {
    return '<div class="step-contents"><p class="small muted">Goodall has no text to show for this step.</p></div>';
  }
  return '<div class="step-contents"><pre>' + highlighted(step.contents, terms) + "</pre>" +
    (step.shown_in_part ? '<p class="small muted">Shown in part. The rest of this step is in ' + step.application + "&rsquo;s own record on this Mac.</p>" : "") + "</div>";
}

// One step's row: a button that opens it, and a button that highlights it (or takes it out of its highlight).
function stepRow(step, dayIndex, stepIndex, terms, highlights, numbers) {
  var number = numbers[addressKey(step.address)] || 0;
  var marked = number > 0;
  var hit = stepMatches(step, terms);
  var open = hit || !!state.history.expanded[stepKey(step)];
  var around = highlightsAround(highlights, step);
  var inWindow = around.length > 0;
  // A step in a highlight has that highlight's look, and one in the context around some has the first one's.
  var look = marked ? " " + highlightLook(number) : inWindow ? " " + highlightLook(around[0].number) : "";
  var where = 'data-day="' + dayIndex + '" data-step="' + stepIndex + '"';
  var named = step.time + ", " + step.application + ", " + stepForPeople(step);
  return '<li class="step-row' + (marked ? " marked" : "") + (inWindow ? " in-window" : "") + (open ? " open" : "") + (hit ? " hit" : "") + look + '" ' + where + ' data-seconds="' + secondsOfDay(step.time) + '">' +
    '<div class="step-line">' +
    '<button class="step" data-action="history-open" ' + where + ' aria-expanded="' + (open ? "true" : "false") + '">' +
    '<span class="chevron" aria-hidden="true">&#9656;</span>' +
    '<span class="time">' + step.time + "</span>" +
    '<span class="words">' + escapeHtml(stepForPeople(step)) + "</span>" +
    '<span class="preview">' + (open ? "" : escapeHtml(previewOf(step))) + "</span></button>" +
    '<button class="mark-button' + (marked ? " on" : "") + '" data-action="history-highlight" ' + where + ' aria-pressed="' + (marked ? "true" : "false") + '" aria-label="' + (marked ? "Remove from highlight " + number : "Highlight") + " " + escapeHtml(named) + '">' +
    (marked ? "Highlight " + number + " &#10003;" : "Highlight") + "</button></div>" +
    (open ? contentsBlock(step, terms) : "") + "</li>";
}

// The steps of one day as stretches: the steps in a row that one
// application took, which is how a person remembers a day ("then I went to
// Codex"). A hidden application's steps are skipped. While a search is on,
// only the steps that match and the highlighted ones are rows; each run of the
// others is one quiet line saying how many it folds away. `edge` is carried
// from day to day: it remembers which highlights' context the last step was
// in, so a line can say where each one's context starts and ends.
function stretchesOf(day, dayIndex, terms, highlights, numbers, edge) {
  var stretches = [];
  var current = null;
  var folded = 0;
  function closeFold() {
    if (folded > 0 && current !== null) {
      current.rows.push('<li class="folded">' + countOf(folded, "step", "steps") + " without a match</li>");
    }
    folded = 0;
  }
  for (var stepIndex = 0; stepIndex < day.steps.length; stepIndex++) {
    var step = day.steps[stepIndex];
    if (state.history.hidden_applications[step.application]) {
      continue;
    }
    if (current === null || current.application !== step.application) {
      closeFold();
      current = { application: step.application, started: step.time, rows: [], steps: 0 };
      stretches.push(current);
    }
    current.steps += 1;
    for (var highlightIndex = 0; highlightIndex < highlights.length; highlightIndex++) {
      var highlight = highlights[highlightIndex];
      var inside = stepIsInWindow([highlight], step);
      if (inside !== !!edge.inside[highlight.number]) {
        closeFold();
        current.rows.push('<li class="window-edge ' + highlightLook(highlight.number) + '">Context for highlight ' + highlight.number + (inside ? " starts here" : " ends here") + "</li>");
        edge.inside[highlight.number] = inside;
      }
    }
    if (terms.length > 0 && !stepMatches(step, terms) && !numbers[addressKey(step.address)]) {
      folded += 1;
      continue;
    }
    closeFold();
    current.rows.push(stepRow(step, dayIndex, stepIndex, terms, highlights, numbers));
  }
  closeFold();
  return stretches;
}

// The list: every day's stretches, and where the highlights' context starts and ends among them.
function stepsList() {
  var days = historyDaysInRange(found(), state.history);
  var terms = historySearchTerms(state.history.search);
  var highlights = historyHighlights(found(), state.history);
  var numbers = highlightNumbers(found(), state.history);
  var html = "";
  var edge = { inside: {} };
  for (var dayIndex = 0; dayIndex < days.length; dayIndex++) {
    var stretches = stretchesOf(days[dayIndex], dayIndex, terms, highlights, numbers, edge);
    html += '<section class="day"><h2 class="day-heading">' + escapeHtml(dayForPeople(days[dayIndex].day)) + "</h2>";
    for (var stretchIndex = 0; stretchIndex < stretches.length; stretchIndex++) {
      var stretch = stretches[stretchIndex];
      html += '<div class="stretch ' + applicationClass(stretch.application) + '">' +
        '<div class="stretch-head"><span class="dot"></span><strong>' + stretch.application + '</strong><span class="count">from ' + stretch.started.slice(0, 5) + ", " + countOf(stretch.steps, "step", "steps") + "</span></div>" +
        '<ol class="steps-list">' + stretch.rows.join("") + "</ol></div>";
    }
    html += "</section>";
  }
  if (found().steps_left_out > 0) {
    html += '<p class="small muted">' + countOf(found().steps_left_out, "more step is", "more steps are") + " on this Mac than this page can list. They still go in the export.</p>";
  }
  return html;
}

// What the search found, in a line beside its box.
function searchLine() {
  var terms = historySearchTerms(state.history.search);
  if (terms.length === 0) {
    return "Searches what you typed, what your agents wrote and ran, and what the tools answered.";
  }
  var counts = historySearchCounts(found(), state.history);
  if (counts.total === 0) {
    return "No step matches.";
  }
  var parts = [];
  for (var nameIndex = 0; nameIndex < HISTORY_APPLICATIONS.length; nameIndex++) {
    var name = HISTORY_APPLICATIONS[nameIndex];
    if (counts.by_application[name]) {
      parts.push(counts.by_application[name] + " in " + name);
    }
  }
  return "<strong>" + countOf(counts.total, "step matches", "steps match") + "</strong>: " + parts.join(", ") + ". They are open below.";
}

// The hours under the overview, few enough to read: every hour, or every second or third on a long day.
function overviewHours(overview) {
  var hours = (overview.end - overview.start) / 3600;
  var every = hours <= 10 ? 1 : hours <= 16 ? 2 : 3;
  var html = "";
  for (var hour = 0; hour <= hours; hour += every) {
    var clock = overview.start / 3600 + hour;
    html += '<span style="left:' + (100 * hour / hours).toFixed(3) + '%">' + (clock < 10 ? "0" : "") + clock + ":00</span>";
  }
  return html;
}

// The overview: a row for each day, each step a tick. With up to three days
// each application has a lane of its own, so two working at once are both
// seen; with more, a row is one thin lane, to keep the whole range in view.
function overviewStrip() {
  var overview = historyOverview(found(), state.history);
  if (overview.rows.length === 0) {
    return "";
  }
  var searching = historySearchTerms(state.history.search).length > 0;
  var lanes = overview.rows.length <= 3;
  // The activity's lane is under the agents' lanes, and only where each application has a lane of its own.
  var withActivity = lanes && overview.has_activity;
  var html = '<div class="overview' + (lanes ? "" : " compact") + (searching ? " searching" : "") + (withActivity ? " with-activity" : "") + '">';
  for (var rowIndex = 0; rowIndex < overview.rows.length; rowIndex++) {
    var row = overview.rows[rowIndex];
    var ticks = "";
    var pins = "";
    var pinned = {};
    for (var tickIndex = 0; tickIndex < row.ticks.length; tickIndex++) {
      var tick = row.ticks[tickIndex];
      var lane = lanes ? HISTORY_APPLICATIONS.indexOf(tick.application) : 0;
      var x = (1000 * tick.x).toFixed(1);
      ticks += '<rect class="' + applicationClass(tick.application) + (tick.hit ? " hit" : "") + '" x="' + x + '" y="' + (8 + lane * 9) + '" width="2" height="8"></rect>';
      if (tick.hit) {
        pins += '<span class="hit-pin" style="left:' + (100 * tick.x).toFixed(3) + '%"></span>';
      }
      if (tick.marked) {
        // A range has one numbered pin, at its first step in the row.
        if (pinned[tick.marked]) {
          continue;
        }
        pinned[tick.marked] = true;
        pins += '<span class="pin ' + highlightLook(tick.marked) + '" style="left:' + (100 * tick.x).toFixed(3) + '%" title="Highlight ' + tick.marked + '">' + tick.marked + "</span>";
      }
    }
    if (withActivity) {
      for (var laneIndex = 0; laneIndex < row.activity.length; laneIndex++) {
        var piece = row.activity[laneIndex];
        ticks += '<rect class="app-activity' + (piece.away ? " away" : "") + '" x="' + (1000 * piece.from).toFixed(1) + '" y="' + (8 + HISTORY_APPLICATIONS.length * 9) +
          '" width="' + Math.max(1, 1000 * (piece.to - piece.from)).toFixed(1) + '" height="8"></rect>';
      }
    }
    var band = "";
    for (var bandIndex = 0; bandIndex < row.windows.length; bandIndex++) {
      var one = row.windows[bandIndex];
      band += '<span class="band ' + highlightLook(one.number) + '" style="left:' + (100 * one.from).toFixed(3) + "%;width:" + (100 * (one.to - one.from)).toFixed(3) + '%"></span>';
    }
    html += '<div class="overview-row"><span class="overview-day">' + escapeHtml(dayForPeople(row.day).replace(/ [0-9]{4}$/, "")) + "</span>" +
      '<div class="overview-track" data-overview-day="' + rowIndex + '">' + band +
      '<svg viewBox="0 0 1000 ' + (lanes ? (withActivity ? 45 : 35) : 17) + '" preserveAspectRatio="none" aria-hidden="true">' + ticks + "</svg>" + pins +
      '<span class="here" hidden></span></div></div>';
  }
  return html + '<div class="overview-row"><span class="overview-day"></span><div class="overview-hours" aria-hidden="true">' + overviewHours(overview) + "</div></div></div>";
}

// What the overview shows, said for someone who cannot see it. The list below holds the same steps.
function overviewWords() {
  var counts = historyStepCounts(found(), state.history);
  return "The whole of " + rangeForPeople(state.history) + " at a glance: " + countOf(counts.total, "step", "steps") + " by time of day. Click a time to move the list to it.";
}

// The tray at the bottom: the highlights, numbered in the order they were made, each with its own context
// to share before and after it, and a way to take it out.
function trayBlock() {
  var highlights = historyHighlights(found(), state.history);
  var html = '<div class="tray-marked"><strong class="tray-name" id="history-highlights-name">Highlights</strong>';
  if (highlights.length === 0) {
    html += '<span class="muted">Nothing yet. Open a step to read it, and highlight each step or range of steps that was part of what went wrong. Steps right next to a highlight join it.</span></div>';
  } else {
    html += '<span class="small muted">' + countOf(highlights.length, "highlight", "highlights") + ".</span></div>" +
      '<ol class="highlight-list" aria-labelledby="history-highlights-name">';
    var all = historyStepCounts(found(), state.history);
    for (var index = 0; index < highlights.length; index++) {
      html += highlightItem(highlights[index]);
    }
    // The export holds the whole range; the highlights and their context only mark it (goodall-5cxp).
    html += "</ol>" +
      '<p class="window-says">All ' + countOf(all.total, "step", "steps") + " go in the export. " + highlightedStepsWords(highlights) + ", with the context chosen around each.</p>";
  }
  return html + wizardButtons("moment", highlights.length === 0 ? "Go on without highlights" : "Next");
}

// One highlight in the tray. Every highlight has its number and steps, a way to find it in the list and a way to
// remove it. The one being worked on is open, with how far its context reaches and its note. The others are one line
// each, so several can be seen at once and told apart; pressing Edit opens one in place of the one that was open.
function highlightItem(highlight) {
  var first = highlight.first.step;
  var last = highlight.last.step;
  var number = highlight.number;
  var words = highlight.step_count === 1 ? first.time + " " + stepForPeople(first) : highlight.step_count + " steps, " + first.time + " to " + last.time;
  var isOpen = state.history.open_highlight === number;
  var id = "highlight-" + number;
  var html = '<li class="highlight-item ' + (isOpen ? "open " : "") + highlightLook(number) + '"><div class="highlight-head">' +
    '<span class="highlight-number" aria-hidden="true">' + number + "</span>" +
    '<button class="marked-jump" data-action="history-show" data-key="' + escapeHtml(stepKey(first)) + '" title="Show this highlight in the list"><span class="sr-only">Highlight ' + number + ": </span>" +
    escapeHtml(words) + "</button>" +
    (isOpen ? "" : '<button class="highlight-edit" data-action="history-edit-highlight" data-number="' + number + '" aria-label="Edit highlight ' + number + '">Edit</button>') +
    '<button class="marked-remove" data-action="history-unhighlight" data-number="' + number + '" aria-label="Remove highlight ' + number + '">&times;</button></div>';
  if (!isOpen) {
    // A closed highlight still says what is wrong with its note, or Next would stop with no reason in sight.
    var problem = currentProblems()[highlightNotePlace(number)] || "";
    return html + '<p class="small muted highlight-says">' + escapeHtml(windowForPeople(highlight, state.history)) +
      (highlight.note === "" ? "" : ". Your note: " + escapeHtml(highlight.note)) + "</p>" +
      (problem === "" ? "" : '<div class="problem">' + escapeHtml(problem) + "</div>") + "</li>";
  }
  return html + '<div class="window-controls" role="group" aria-label="Context for highlight ' + number + '">' +
    windowStepper(number, "before", highlight.before_minutes, highlight.step_count === 1 ? "before it" : "before the first") +
    windowStepper(number, "after", highlight.after_minutes, highlight.step_count === 1 ? "after it" : "after the last") + "</div>" +
    '<p class="small muted highlight-says" id="' + id + '-says">' + escapeHtml(windowForPeople(highlight, state.history)) + "</p>" +
    highlightNoteBox(highlight) + "</li>";
}

// Open in the tray the highlight that holds the step at `address`; the last one when none does.
function openHighlightOf(address) {
  state.history.open_highlight = highlightNumbers(found(), state.history)[addressKey(address)] || state.history.highlights.length;
}

// How far one side of the window reaches, in words: "15 min", "3 hours", "everything".
function minutesForPeople(minutes) {
  if (minutes === null) {
    return "everything";
  }
  if (minutes < 60) {
    return minutes + " min";
  }
  return countOf(minutes / 60, "hour", "hours");
}

// The optional note on one highlight. Typing changes no other part of the tray (see historyInput), so the box
// keeps the cursor; its problem line is the one place that changes as the person types.
function highlightNoteBox(highlight) {
  var place = highlightNotePlace(highlight.number);
  var id = "highlight-" + highlight.number + "-note";
  return '<div class="highlight-note"><label class="small" for="' + id + '" id="' + id + '-label">Note (optional)</label>' +
    '<textarea class="short" id="' + id + '" data-highlight-note="' + highlight.number + '" aria-describedby="' + id + '-problem">' +
    escapeHtml(state.history.highlights[highlight.number - 1].note) + "</textarea>" +
    '<div class="problem" id="' + id + '-problem" data-problem="' + place + '">' + escapeHtml(currentProblems()[place] || "") + "</div></div>";
}

// How many of the steps the highlights hold, in words. Highlights never overlap: steps next to one join it.
function highlightedStepsWords(highlights) {
  var steps = 0;
  for (var index = 0; index < highlights.length; index++) {
    steps += highlights[index].step_count;
  }
  return countOf(steps, "step is", "steps are") + " highlighted";
}

// One side of one highlight's context: how far it reaches, with a button for less and one for more.
function windowStepper(number, side, minutes, words) {
  var index = WINDOW_MINUTES.indexOf(minutes);
  var named = " " + words + ", highlight " + number;
  var data = ' data-number="' + number + '" data-side="' + side + '"';
  return '<span class="stepper"><button class="plain" data-action="history-window"' + data + ' data-direction="-1" aria-label="Less context' + named + '"' + (index <= 0 ? " disabled" : "") + ">&minus;</button>" +
    '<span class="reach"><strong>' + minutesForPeople(minutes) + "</strong> " + words + "</span>" +
    '<button class="plain" data-action="history-window"' + data + ' data-direction="1" aria-label="More context' + named + '"' + (index >= WINDOW_MINUTES.length - 1 ? " disabled" : "") + ">+</button></span>";
}

function momentScreen() {
  var counts = historyStepCounts(found(), state.history);
  var html = "<h1>Mark areas of special concern</h1>" +
    '<p class="muted lead">Search for what you remember, open a step to read it, and highlight it for investigators. You can also include context from before and after the highlighted step(s). You can choose to include more data from highlighted ranges. Nothing on this screen leaves your Mac.</p>' +
    '<div class="timeline-top"><div class="search-row">' +
    '<input type="search" id="history-search" data-history-search aria-label="Search the steps" aria-describedby="history-search-says" value="' + escapeHtml(state.history.search) + '" autocomplete="off" spellcheck="false">' +
    '<span class="small muted search-says" id="history-search-says" data-live="history-search" aria-live="polite">' + searchLine() + "</span></div>" +
    '<div class="show-row"><span class="small muted" id="history-shown-name">Show</span><div class="day-chips" role="group" aria-labelledby="history-shown-name">';
  for (var nameIndex = 0; nameIndex < HISTORY_APPLICATIONS.length; nameIndex++) {
    var name = HISTORY_APPLICATIONS[nameIndex];
    var steps = counts.by_application[name] || 0;
    if (steps === 0) {
      continue;
    }
    var shown = !state.history.hidden_applications[name];
    html += '<button class="day-chip' + (shown ? " on" : "") + '" data-action="history-application" data-application="' + name + '" aria-pressed="' + (shown ? "true" : "false") + '">' +
      '<span class="dot ' + applicationClass(name) + '"></span><strong>' + name + "</strong> " + countOf(steps, "step", "steps") + "</button>";
  }
  // The person's own activity is shown or hidden like an agent app, but it is not one, and its seconds are not steps.
  var activity = historyActivityThatGoes(found(), state.history);
  if (activity !== null) {
    var activityShown = !state.history.hidden_applications.ActivityWatch;
    html += '<button class="day-chip' + (activityShown ? " on" : "") + '" data-action="history-application" data-application="ActivityWatch" aria-pressed="' + (activityShown ? "true" : "false") + '">' +
      '<span class="dot app-activity"></span><strong>Your own activity during your work blocks</strong> ' + durationForPeople(activity.at_the_keyboard_seconds) + "</button>";
  }
  html += "</div></div>" +
    '<div role="img" aria-label="' + escapeHtml(overviewWords()) + '" data-live="history-overview">' + overviewStrip() + "</div></div>" +
    '<div data-live="history-steps">' + stepsList() + "</div>" +
    '<div class="marked-bar" data-live="history-tray">' + trayBlock() + "</div>";
  return html;
}

// Redraw what depends on the answers on the moment screen, leaving the search box as it is.
function refreshMoment() {
  var overview = document.querySelector('[data-live="history-overview"]');
  if (!overview) {
    return;
  }
  overview.innerHTML = overviewStrip();
  document.querySelector('[data-live="history-steps"]').innerHTML = stepsList();
  document.querySelector('[data-live="history-tray"]').innerHTML = trayBlock();
  document.querySelector('[data-live="history-search"]').innerHTML = searchLine();
  momentDrawn();
}

// After the moment screen is drawn or redrawn: note its rows, and show on the overview which of them are on screen.
function momentDrawn() {
  stepRows = document.querySelectorAll(".step-row");
  // The tray scrolls when it holds many highlights; the open one, with its note, is the one to see whole.
  var tray = document.querySelector(".highlight-list");
  var open = document.querySelector(".highlight-item.open");
  if (tray && open) {
    tray.scrollTop = open.offsetTop + open.offsetHeight - tray.offsetTop - tray.clientHeight;
  }
  measureTheBar();
  showWhereTheListIs();
}

// Tell the style sheet how tall the sticky bar is, so a day heading sticks just below it and is never covered.
function measureTheBar() {
  var bar = document.querySelector(".timeline-top");
  if (bar) {
    document.documentElement.style.setProperty("--timeline-top-height", bar.getBoundingClientRect().height + "px");
  }
}
// A resize reaches the bar through the scroll listener below too, since the page redraws the bar then.

// The rows of the list as last drawn, in order, for finding the ones on screen and the one nearest a time.
var stepRows = [];

// The row of the step with this key, or null when it is not drawn (folded by a search, or its application hidden).
function rowOfKey(key) {
  var days = historyDaysInRange(found(), state.history);
  for (var index = 0; index < stepRows.length; index++) {
    var row = stepRows[index];
    if (stepKey(days[Number(row.getAttribute("data-day"))].steps[Number(row.getAttribute("data-step"))]) === key) {
      return row;
    }
  }
  return null;
}

// Bring a row to the middle of the list's part of the screen.
function showRow(row, smoothly) {
  if (row && row.scrollIntoView) {
    row.scrollIntoView({ block: "center", behavior: smoothly ? "smooth" : "auto" });
  }
}

// Move the list to the step nearest a time on one day's row of the overview.
function jumpToOverview(track, clientX) {
  var box = track.getBoundingClientRect();
  if (box.width === 0) {
    return;
  }
  var overview = historyOverview(found(), state.history);
  var across = Math.min(1, Math.max(0, (clientX - box.left) / box.width));
  var wanted = overview.start + across * (overview.end - overview.start);
  var day = track.getAttribute("data-overview-day");
  var nearest = null;
  var nearestDistance = Infinity;
  for (var index = 0; index < stepRows.length; index++) {
    if (stepRows[index].getAttribute("data-day") !== day) {
      continue;
    }
    var distance = Math.abs(Number(stepRows[index].getAttribute("data-seconds")) - wanted);
    if (distance < nearestDistance) {
      nearest = stepRows[index];
      nearestDistance = distance;
    }
  }
  showRow(nearest, false);
}

// The first row at or below a height on the screen, by halving: the rows are in order down the page.
function firstRowBelow(top) {
  var low = 0;
  var high = stepRows.length;
  while (low < high) {
    var middle = Math.floor((low + high) / 2);
    if (stepRows[middle].getBoundingClientRect().bottom < top) {
      low = middle + 1;
    } else {
      high = middle;
    }
  }
  return low;
}

// Draw the "you are here" box on the overview: the times of the rows now on
// screen, between the overview above the list and the tray below it.
function showWhereTheListIs() {
  var boxes = document.querySelectorAll(".overview-track .here");
  if (boxes.length === 0) {
    return;
  }
  var top = document.querySelector(".timeline-top").getBoundingClientRect().bottom;
  var bottom = document.querySelector(".marked-bar").getBoundingClientRect().top;
  var first = firstRowBelow(top);
  var last = firstRowBelow(bottom) - 1;
  var overview = historyOverview(found(), state.history);
  var span = overview.end - overview.start;
  // The earliest and latest time on screen for each day's row.
  var shown = {};
  for (var index = first; index <= last && index < stepRows.length; index++) {
    var day = stepRows[index].getAttribute("data-day");
    var seconds = Number(stepRows[index].getAttribute("data-seconds"));
    if (!shown[day]) {
      shown[day] = [seconds, seconds];
    }
    shown[day][1] = seconds;
  }
  for (var boxIndex = 0; boxIndex < boxes.length; boxIndex++) {
    var range = shown[boxes[boxIndex].parentNode.getAttribute("data-overview-day")];
    boxes[boxIndex].hidden = !range;
    if (range) {
      boxes[boxIndex].style.left = (100 * (range[0] - overview.start) / span).toFixed(3) + "%";
      boxes[boxIndex].style.width = (100 * (range[1] - range[0]) / span).toFixed(3) + "%";
    }
  }
}

// What a click on one of the moment screen's own controls does; true when the action was one of them.
function momentClick(action, target) {
  var history = state.history;
  if (action !== "history-highlight" && action !== "history-open" && action !== "history-unhighlight" && action !== "history-show" && action !== "history-window" && action !== "history-edit-highlight") {
    return false;
  }
  if (action === "history-show") {
    var shownRow = rowOfKey(target.getAttribute("data-key"));
    if (shownRow === null && history.search !== "") {
      // A search folded it away: the highlighted step matters more than the search.
      history.search = "";
      document.getElementById("history-search").value = "";
      refreshMoment();
      shownRow = rowOfKey(target.getAttribute("data-key"));
    }
    showRow(shownRow, true);
    return true;
  }
  var again = null;
  if (action === "history-unhighlight") {
    var removed = Number(target.getAttribute("data-number"));
    history.highlights.splice(removed - 1, 1);
    // The ones after it are numbered again, and the one that was open stays open.
    if (removed < history.open_highlight || history.open_highlight > history.highlights.length) {
      history.open_highlight = Math.max(1, history.open_highlight - 1);
    }
  } else if (action === "history-edit-highlight") {
    history.open_highlight = Number(target.getAttribute("data-number"));
    again = '[data-highlight-note="' + history.open_highlight + '"]';
  } else if (action === "history-window") {
    widenHistoryWindow(history, Number(target.getAttribute("data-number")) - 1, target.getAttribute("data-side"), Number(target.getAttribute("data-direction")));
    again = '[data-action="history-window"][data-number="' + target.getAttribute("data-number") + '"][data-side="' + target.getAttribute("data-side") + '"][data-direction="' + target.getAttribute("data-direction") + '"]';
  } else {
    var days = historyDaysInRange(found(), history);
    var step = days[Number(target.getAttribute("data-day"))].steps[Number(target.getAttribute("data-step"))];
    if (action === "history-highlight") {
      toggleHistoryHighlight(found(), history, step.address);
      openHighlightOf(step.address);
    } else {
      history.expanded[stepKey(step)] = !history.expanded[stepKey(step)];
    }
    again = '[data-action="' + action + '"][data-day="' + target.getAttribute("data-day") + '"][data-step="' + target.getAttribute("data-step") + '"]';
  }
  // The tray grows and shrinks as steps are highlighted, so the row clicked is
  // put back where it was on the screen rather than left to slide.
  var anchor = again === null ? null : document.querySelector(again);
  var anchorTop = anchor === null ? 0 : anchor.getBoundingClientRect().top;
  refreshMoment();
  var redrawn = again === null ? null : document.querySelector(again);
  if (redrawn) {
    if (anchor !== null && target.closest(".step-row")) {
      window.scrollBy(0, redrawn.getBoundingClientRect().top - anchorTop);
    }
    if (redrawn.focus && !redrawn.disabled) redrawn.focus({ preventScroll: true });
  }
  return true;
}

// Typing in the search box: the list follows a moment after the last letter, so a fast typist is not slowed.
var searchTimer = null;
function historyInput(target) {
  if (target.hasAttribute && target.hasAttribute("data-highlight-note")) {
    var number = Number(target.getAttribute("data-highlight-note"));
    state.history.highlights[number - 1].note = target.value;
    var place = highlightNotePlace(number);
    var problemLineElement = document.querySelector('[data-problem="' + place + '"]');
    if (problemLineElement) {
      problemLineElement.textContent = currentProblems()[place] || "";
    }
    return true;
  }
  if (!target.hasAttribute || !target.hasAttribute("data-history-search")) {
    return false;
  }
  state.history.search = target.value;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(function () {
    refreshMoment();
    var firstHit = document.querySelector(".step-row.hit");
    if (firstHit && firstHit.getBoundingClientRect().top > window.innerHeight) {
      showRow(firstHit, false);
    }
  }, 120);
  return true;
}

// The overview answers a click and a drag; the list's own scrolling moves the overview's box.
var overviewDragging = null;
document.addEventListener("pointerdown", function (event) {
  var track = event.target.closest ? event.target.closest(".overview-track") : null;
  if (track) {
    overviewDragging = track;
    jumpToOverview(track, event.clientX);
    event.preventDefault();
  }
});
document.addEventListener("pointermove", function (event) {
  if (overviewDragging !== null) {
    jumpToOverview(overviewDragging, event.clientX);
  }
});
document.addEventListener("pointerup", function () {
  overviewDragging = null;
});
// A scroll of the page reaches the document, so no listener needs the window itself.
var whereTimer = null;
document.addEventListener("scroll", function () {
  if (whereTimer === null) {
    whereTimer = requestAnimationFrame(function () {
      whereTimer = null;
      measureTheBar();
      showWhereTheListIs();
    });
  }
}, { passive: true });

// The ids of the formats' radios, which the page's tests and styles know them by.
var FORMAT_RADIO_IDS = {
  metadata: "sharing-metadata",
  notes_and_mistakes: "sharing-notes-and-mistakes",
  redacted_highlights: "sharing-redacted-highlights",
  redacted: "sharing-redacted"
};

// "Choose export format" as a table (the owner's review of goodall-kmq9): a column for each format, headed by
// its radio and its name, and a row for each thing a format can include, with a check or a cross. What goes
// in it is historyFormatTable's; this only draws it. A mark is a picture for the eye, so each has its words
// beside it for a screen reader.
function formatTable() {
  var table = historyFormatTable(found(), state.history);
  var html = '<table class="formats" role="radiogroup" aria-labelledby="history-sharing-question">' +
    '<thead><tr><td></td>';
  for (var index = 0; index < table.columns.length; index++) {
    var column = table.columns[index];
    var id = FORMAT_RADIO_IDS[column.level];
    var classes = (column.chosen ? "on" : "") + (column.built ? "" : " unavailable");
    html += '<th scope="col" class="' + classes + '"><label for="' + id + '">' +
      '<input type="radio" id="' + id + '" name="sharing_level" value="' + column.level + '"' +
      (column.built ? ' data-choice="history.sharing_level"' : " disabled") +
      (column.chosen ? " checked" : "") + ">" +
      '<span class="format-name">' + escapeHtml(column.name) + "</span>" +
      (column.built ? "" : '<span class="small muted not-built">Not built yet for history.</span>') +
      "</label></th>";
  }
  html += "</tr></thead><tbody>";
  for (var rowIndex = 0; rowIndex < table.rows.length; rowIndex++) {
    var row = table.rows[rowIndex];
    html += '<tr><th scope="row">' + escapeHtml(row.words) + "</th>";
    for (var markIndex = 0; markIndex < row.marks.length; markIndex++) {
      var cellClasses = (table.columns[markIndex].chosen ? "on" : "") + (table.columns[markIndex].built ? "" : " unavailable");
      if (row.marks[markIndex]) {
        html += '<td class="yes ' + cellClasses + '"><span aria-hidden="true">\u2713</span><span class="sr-only">Included</span></td>';
      } else {
        html += '<td class="no ' + cellClasses + '"><span aria-hidden="true">\u2717</span><span class="sr-only">Not included</span></td>';
      }
    }
    html += "</tr>";
  }
  return html + "</tbody></table>";
}

function leavesScreen() {
  return "<h1>Choose secure export format</h1>" +
    '<p class="muted lead">Nothing is automatically shared. Goodall will save the secure export to your device.</p>' +
    '<h3 id="history-sharing-question" class="name">How much to share</h3>' +
    formatTable() + problemLine("history.sharing_level") +
    wizardButtons("leaves");
}

// Lines of one of Review's lists, each a list item.
function reviewLines(lines) {
  var html = "";
  for (var index = 0; index < lines.length; index++) {
    html += "<li>" + escapeHtml(lines[index]) + "</li>";
  }
  return html;
}

function reviewScreen() {
  var rows = historyEvidencePreview(found(), state.history);
  var highlights = historyHighlights(found(), state.history);
  var html = "<h1>Review</h1>" +
    '<p class="muted lead">This is how the export opens. Goodall fills in the rest from the records.</p>' +
    '<div class="found-card evidence"><dl>';
  for (var index = 0; index < rows.length; index++) {
    // The last row is the highlights, the point of the whole export.
    var rowClass = index === rows.length - 1 && highlights.length ? ' class="moment"' : "";
    html += "<dt" + rowClass + ">" + rows[index].label + "</dt><dd" + rowClass + ">" + escapeHtml(rows[index].text) + "</dd>";
  }
  html += "</dl></div>";
  if (highlights.length > 0) {
    html += '<div class="found-card"><h3 id="review-highlights-name">' + countOf(highlights.length, "highlight", "highlights") + '</h3><ol class="review-highlights" aria-labelledby="review-highlights-name">';
    for (var highlightIndex = 0; highlightIndex < highlights.length; highlightIndex++) {
      var highlight = highlights[highlightIndex];
      html += '<li><strong>' + escapeHtml(highlightForPeople(highlight)) + "</strong><br>" +
        '<span class="small muted">Context: ' + escapeHtml(windowForPeople(highlight, state.history)) + ".</span>" +
        (highlight.note === "" ? "" : '<br><span class="small">Your note: ' + escapeHtml(highlight.note) + "</span>") + "</li>";
    }
    html += "</ol></div>";
  }
  var inventory = historyInventory(found(), state.history);
  var leftOut = [];
  for (var folderIndex = 0; folderIndex < inventory.folders.length; folderIndex++) {
    if (state.history.unticked[inventory.folders[folderIndex]]) {
      leftOut.push('<span class="mono">' + escapeHtml(folderForPeople(inventory.folders[folderIndex], found().home_folder)) + "</span>");
    }
  }
  if (inventory.unplaced > 0 && !state.history.include_unplaced) {
    leftOut.push("work goodall could not place in a folder");
  }
  for (var appIndex = 0; appIndex < inventory.applications.length; appIndex++) {
    if (inventory.applications[appIndex].left_out && inventory.applications[appIndex].sessions > 0) {
      leftOut.push(inventory.applications[appIndex].name);
    }
  }
  var activityHeld = historyActivity(found(), state.history);
  if (activityHeld !== null && activityHeld.left_out) {
    leftOut.push("ActivityWatch");
  }
  // What the person wrote comes first in the export, so it comes first in this list (goodall-kmq9).
  var reviewLists = historyReviewLists(found(), state.history);
  html += '<div class="two-lists"><div class="found-card goes"><h3>In the export</h3><ul class="marks">' +
    reviewLines(reviewLists.goes.slice(0, 2)) +
    (highlights.length === 0 ? "" : "<li>" + highlightedStepsWords(highlights) + ", with the context chosen around each</li>") +
    reviewLines(reviewLists.goes.slice(2)) +
    '</ul></div><div class="found-card stays"><h3>Excluded from the export</h3><ul class="marks">' +
    reviewLines(reviewLists.stays) +
    (leftOut.length ? "<li>Left out: " + leftOut.join(", ") + "</li>" : "") +
    "</ul></div></div>" +
    '<div class="finish" data-live="finish"></div>' +
    wizardButtons("review");
  return html;
}

// The review screen's last block: the Make the export button, and what happens once it is pressed.
function historyFinishBlock() {
  var problems = historyProblemsIn(found(), state.history);
  var messages = [];
  for (var place in problems) {
    messages.push(problems[place]);
  }
  var html = "";
  if (messages.length) {
    html += '<div class="note trouble"><strong>' + countOf(messages.length, "answer needs", "answers need") + " attention first. Go back to change " + (messages.length === 1 ? "it" : "them") + ".</strong><ul class=\"plain\">";
    for (var messageIndex = 0; messageIndex < messages.length; messageIndex++) {
      html += "<li>" + escapeHtml(messages[messageIndex]) + "</li>";
    }
    html += "</ul></div>";
  }
  // While goodall makes the export a second press would ask for the same one again. When it could not be made, or
  // goodall has gone, the person can press again.
  var making = finishPresses > 0 && !messages.length && historyExportPending(historyProgress);
  html += '<div class="make-row"><button class="finish-button" data-action="finish"' + (messages.length ? ' aria-disabled="true"' : "") + (making ? " disabled" : "") + ">Make the export</button>" +
    '<p>Goodall writes it to <span class="mono">' + escapeHtml(found().export_folder) + "</span> on this Mac. Nothing is sent anywhere.</p></div>";
  if (finishPresses > 0 && !messages.length) {
    html += '<div class="handed" data-history-saved><div data-live="history-export">' + exportBlock() + "</div>" +
      '<p class="small muted">Your browser saved your answers as ' + escapeHtml(starting.answers_file_name) + " in " + escapeHtml(starting.downloads_folder) +
      ". It is your request, not the export. If it asks where to save the file, choose that folder. If no page opens, look at the Terminal window where you ran goodall onboard.</p></div>";
  }
  return html;
}

// The whole history path, as the screen the person is on.
function historyPage() {
  var screenId = state.history.screen;
  var screen = screenId === "found" ? foundScreen() : screenId === "moment" ? momentScreen() : screenId === "leaves" ? leavesScreen() : screenId === "review" ? reviewScreen() : happenedScreen();
  return '<div class="wrap wizard">' + wizardSteps(historyScreenIndex(screenId) + 1) + screen + "</div>";
}

// What a click on one of the wizard's own controls does; true when the action was one of them.
function historyClick(action, target) {
  var history = state.history;
  var index = historyScreenIndex(history.screen);
  if (action === "history-back") {
    finishWasPressedWithProblems = false;
    if (index === 0) {
      state.path = "choose";
    } else {
      history.screen = HISTORY_SCREENS[index - 1].id;
    }
    finishPresses = 0;
  } else if (action === "history-next") {
    if (Object.keys(historyScreenProblems(found(), history, history.screen)).length) {
      finishPressedWithProblems();
      refreshLive();
      var firstProblem = document.querySelector(".problem:not(:empty)");
      if (firstProblem && firstProblem.scrollIntoView) firstProblem.scrollIntoView({ block: "center", behavior: "smooth" });
      return true;
    }
    finishWasPressedWithProblems = false;
    history.screen = HISTORY_SCREENS[index + 1].id;
  } else if (action === "history-goto") {
    // Back to a screen already completed, by its name in the line of steps.
    history.screen = target.getAttribute("data-screen");
    finishWasPressedWithProblems = false;
    finishPresses = 0;
  } else if (action === "history-day") {
    history.since = target.getAttribute("data-day");
    history.until = history.since;
    dropHighlightsLeftOut(found(), history);
    render();
    return true;
  } else if (action === "history-application") {
    var name = target.getAttribute("data-application");
    history.hidden_applications[name] = !history.hidden_applications[name];
    var scrolled = window.scrollY;
    render();
    window.scrollTo(0, scrolled);
    return true;
  } else if (momentClick(action, target)) {
    return true;
  } else {
    return false;
  }
  render();
  window.scrollTo(0, 0);
  return true;
}

// What a change to one of the wizard's tick boxes does; true when the box was one of them.
function historyChange(target) {
  if (target.hasAttribute("data-history-folder")) {
    var folder = target.getAttribute("data-history-folder");
    if (target.checked) {
      delete state.history.unticked[folder];
    } else {
      state.history.unticked[folder] = true;
    }
  } else if (target.hasAttribute("data-history-unplaced")) {
    state.history.include_unplaced = target.checked;
  } else if (target.hasAttribute("data-history-activity")) {
    state.history.activity_left_out = !target.checked;
  } else if (target.hasAttribute("data-history-agent-app")) {
    state.history.agent_apps_left_out[target.getAttribute("data-history-agent-app")] = !target.checked;
  } else {
    return false;
  }
  markLeft("history.folders");
  dropHighlightsLeftOut(found(), state.history);
  render();
  return true;
}

// What typing or picking in one of the wizard's date boxes does, without redrawing the box the person is in.
function historyDatesChanged(place) {
  if (place === "history.since") {
    setHistorySince(state.history, state.history.since);
    var untilBox = document.querySelector('[data-field="history.until"]');
    if (untilBox) {
      untilBox.min = state.history.since;
      untilBox.value = state.history.until;
    }
  }
  dropHighlightsLeftOut(found(), state.history);
  var range = document.querySelector('[data-live="history-range"]');
  if (range) range.innerHTML = rangeSummary();
}
