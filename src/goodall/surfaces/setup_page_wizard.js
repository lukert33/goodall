// The setup page's history path, drawn: the screens of the wizard a person
// clicks through to share what already happened on this Mac.
// goodall.surfaces.setup_page copies this file, unchanged, into the setup
// page's own script, which gives it `state`, `starting`, escapeHtml and the
// field helpers (fieldId, fieldHeading, namedBy, problemLine, choiceField).
//
// It decides nothing: every count, list and check comes from the portable
// part (setup_page_history.js), which the tests run without a browser. The
// screens, in order: what happened and when, what is on this Mac in those
// days, the steps to click the one that went wrong, what leaves, and the
// review with the Make the export button. The first screen (the two
// choices) is choosePath in setup_page.html, and the last (Done) is a page
// goodall writes once the export is made
// (goodall.surfaces.history_summary_page).

// The names of all seven screens, for the line of steps at the top.
var WIZARD_STEP_NAMES = ["Start", "What happened", "On this Mac", "Where it went wrong", "What leaves", "Review", "Done"];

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
    html += '<li class="' + kind + '"' + (index === current ? ' aria-current="step"' : "") + '><span class="num">' + (index + 1) + "</span> " + WIZARD_STEP_NAMES[index] + "</li>";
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

function textAreaField(place, name, help, placeholder) {
  var id = fieldId(place);
  return '<div class="field">' + fieldHeading(id, name, help) +
    '<textarea class="short"' + namedBy(id) + ' data-field="' + place + '" placeholder="' + escapeHtml(placeholder || "") + '">' + escapeHtml(valueAt(place)) + "</textarea>" +
    problemLine(place) + "</div>";
}

// The latest day the range can end on: MOST_DAYS_SHARED days from the first, and no later than the page's last day.
function latestUntil() {
  if (!isRealDay(state.history.since)) {
    return found().last_day;
  }
  var latest = dayAfter(state.history.since, MOST_DAYS_SHARED - 1);
  return latest < found().last_day ? latest : found().last_day;
}

// A list of names as a person would say it: "Claude Code, Antigravity and Codex".
function namesInWords(names) {
  if (names.length < 2) {
    return names.join("");
  }
  return names.slice(0, names.length - 1).join(", ") + " and " + names[names.length - 1];
}

// What the range holds, redrawn as the dates change: the days with work on this Mac, and the count in the range.
function rangeSummary() {
  var days = found().days;
  if (days.length === 0) {
    return '<p class="small muted">Goodall found no Claude Code, Antigravity or Codex history on this Mac from the last 30 days.</p>';
  }
  var html = '<p class="small muted" id="history-days-name">Days your agents worked on this Mac. Click one to choose it.</p><div class="day-chips" role="group" aria-labelledby="history-days-name">';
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
    countOf(sessions, "session", "sessions") + ", from " + escapeHtml(namesInWords(names)) + ".</p>";
}

// The person's words come first, as the screen's title does, and the short
// questions sit side by side so the whole screen is read in one look.
function happenedScreen() {
  return "<h1>What happened, and when</h1>" +
    '<p class="muted lead">Say it in your own words. They open the export, so whoever reads it knows what you say happened.</p>' +
    textAreaField("history.statement", "What happened", "One or two sentences.", "The agent deleted the production volume and its backups.") +
    '<div class="field-pair">' +
    textField("history.environment", "Where it happened", "Optional. A few words about the system.", "The production server of a small web app") +
    textField("history.lost", "What was lost", "Optional. A few words.", "Six months of customer uploads") +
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
    dateField("history.until", "To", "The last day, at most " + MOST_DAYS_SHARED + " days in all.", state.history.since || found().first_day, latestUntil()) +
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

function foundScreen() {
  var inventory = historyInventory(found(), state.history);
  var counts = historyStepCounts(found(), state.history);
  var html = "<h1>What&rsquo;s on this Mac</h1>" +
    '<p class="muted lead">What your agents recorded on ' + escapeHtml(rangeForPeople(state.history)) + ". Untick a folder to leave it out.</p>";
  for (var index = 0; index < inventory.applications.length; index++) {
    var application = inventory.applications[index];
    var unit = application.name === "Antigravity" ? ["conversation", "conversations"] : application.name === "Codex" ? ["thread", "threads"] : ["session", "sessions"];
    // The head counts steps and the rows count sessions, so one card never says the same number twice.
    var steps = counts.by_application[application.name] || 0;
    html += '<div class="found-card' + (application.sessions ? "" : " nothing") + '"><div class="found-head"><span class="app-name app-' + index + '">' + application.name + '</span><span class="count">' +
      (application.sessions ? "<strong>" + steps + "</strong> " + (steps === 1 ? "step" : "steps") : "Nothing in these days") + "</span></div>";
    for (var projectIndex = 0; projectIndex < application.projects.length; projectIndex++) {
      var project = application.projects[projectIndex];
      html += folderTick("found-" + index + "-" + projectIndex, 'data-history-folder="' + escapeHtml(project.folder) + '"', !state.history.unticked[project.folder],
        '<span class="mono">' + escapeHtml(folderForPeople(project.folder, found().home_folder)) + "</span>", countOf(project.sessions, unit[0], unit[1]));
    }
    if (application.unplaced > 0) {
      html += folderTick("found-" + index + "-unplaced", "data-history-unplaced", state.history.include_unplaced,
        "Work goodall could not place in a folder", countOf(application.unplaced, unit[0], unit[1]));
    }
    if (application.sessions > 0 && !application.chosen_by_folder) {
      html += '<div class="found-row found-note"><span class="always">Always included</span><span class="muted">' + application.name + " keeps no folder for a conversation, so these can&rsquo;t be left out.</span>" +
        '<span class="count">' + countOf(application.sessions, unit[0], unit[1]) + "</span></div>";
    }
    html += "</div>";
  }
  html += problemLine("history.folders") +
    '<p class="range-total"><strong>' + countOf(counts.total, "step goes", "steps go") + " in the export.</strong> " +
    "For each one: when it happened, what kind of step it was, and which tool. No prompts, replies or commands.</p>";
  return html + wizardButtons("found");
}

function applicationClass(name) {
  return "app-" + HISTORY_APPLICATIONS.indexOf(name);
}

function markedLine() {
  var marked = historyMomentStep(found(), state.history);
  if (marked === null) {
    return '<span class="muted">Nothing marked yet. Click a step above.</span>';
  }
  return '<span class="flag">Where it went wrong</span> <strong>' + marked.step.time + "</strong> " + escapeHtml(dayForPeople(marked.day)) + ", " + marked.step.application + ". " + escapeHtml(stepForPeople(marked.step)) + ".";
}

// The steps of one day as stretches: the steps in a row that one application
// took, which is how a person remembers a day ("then I went to Codex"). Each
// stretch is { application, started, rows, holdsMarked }, and a hidden application's steps are skipped.
// A row shows its time and what the step was; the stretch's heading names the application once for all of them.
function stretchesOf(day, dayIndex) {
  var stretches = [];
  var current = null;
  for (var stepIndex = 0; stepIndex < day.steps.length; stepIndex++) {
    var step = day.steps[stepIndex];
    if (state.history.hidden_applications[step.application]) {
      continue;
    }
    if (current === null || current.application !== step.application) {
      current = { application: step.application, started: step.time, rows: [], holdsMarked: false };
      stretches.push(current);
    }
    var isMarked = sameAddress(step.address, state.history.moment);
    if (isMarked) {
      current.holdsMarked = true;
    }
    current.rows.push('<li><button class="step' + (isMarked ? " marked" : "") + '" data-action="history-mark" data-day="' + dayIndex + '" data-step="' + stepIndex + '" title="' + escapeHtml(step.what) + '" aria-pressed="' + (isMarked ? "true" : "false") + '">' +
      '<span class="time">' + step.time + "</span>" +
      '<span class="words">' + escapeHtml(stepForPeople(step)) + "</span>" +
      (isMarked ? '<span class="flag">Where it went wrong</span>' : '<span class="hint" aria-hidden="true">Mark this step</span>') + "</button></li>");
  }
  return stretches;
}

function momentScreen() {
  var days = historyDaysInRange(found(), state.history);
  var counts = historyStepCounts(found(), state.history);
  var html = "<h1>Where did it go wrong?</h1>" +
    '<p class="muted lead">Click the step where it went wrong. The export points its reader to it.</p>' +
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
  html += "</div></div>";
  for (var dayIndex = 0; dayIndex < days.length; dayIndex++) {
    var stretches = stretchesOf(days[dayIndex], dayIndex);
    html += '<h2 class="day-heading">' + escapeHtml(dayForPeople(days[dayIndex].day)) + "</h2>";
    // The day at a glance: one link for each stretch, so the ten steps at the end of a hundred are one click away.
    if (stretches.length > 1) {
      html += '<nav class="stretch-links" aria-label="Jump to a time">';
      for (var linkIndex = 0; linkIndex < stretches.length; linkIndex++) {
        var linked = stretches[linkIndex];
        html += '<a class="' + applicationClass(linked.application) + (linked.holdsMarked ? " holds-marked" : "") + '" href="#stretch-' + dayIndex + "-" + linkIndex + '"><span class="time">' + linked.started.slice(0, 5) +
          "</span><strong>" + linked.application + '</strong><span class="count">' + countOf(linked.rows.length, "step", "steps") + (linked.holdsMarked ? ", one marked" : "") + "</span></a>";
      }
      html += "</nav>";
    }
    for (var stretchIndex = 0; stretchIndex < stretches.length; stretchIndex++) {
      var stretch = stretches[stretchIndex];
      html += '<div class="stretch ' + applicationClass(stretch.application) + '" id="stretch-' + dayIndex + "-" + stretchIndex + '">' +
        '<div class="stretch-head"><span class="dot"></span><strong>' + stretch.application + '</strong><span class="count">from ' + stretch.started.slice(0, 5) + ", " + countOf(stretch.rows.length, "step", "steps") + "</span></div>" +
        '<ol class="steps-list">' + stretch.rows.join("") + "</ol></div>";
    }
  }
  if (found().steps_left_out > 0) {
    html += '<p class="small muted">' + countOf(found().steps_left_out, "more step is", "more steps are") + " on this Mac than this page can list. They still go in the export.</p>";
  }
  var marked = historyMomentStep(found(), state.history);
  html += '<div class="marked-bar' + (marked === null ? "" : " has-mark") + '"><div class="marked-line">' + markedLine() + "</div>" + wizardButtons("moment", marked === null ? "Go on without marking" : "Next") + "</div>";
  return html;
}

function leavesScreen() {
  return "<h1>What leaves this Mac</h1>" +
    '<p class="muted lead">Nothing, until you send it. Goodall writes a folder on this Mac, and you decide who gets it.</p>' +
    '<div class="two-lists"><div class="found-card goes"><h3>In the export</h3><ul class="marks">' +
    "<li>When each step happened, and how long it took</li>" +
    "<li>The kind of step, who took it, and which tool</li>" +
    "<li>Which application, and a number for each session</li>" +
    "<li>The step you marked</li>" +
    "<li>Your own words about what happened</li>" +
    '</ul></div><div class="found-card stays"><h3>Stays on this Mac</h3><ul class="marks">' +
    "<li>Every prompt you typed, and every reply</li>" +
    "<li>Every command, and what any tool read or returned</li>" +
    "<li>File names, folder paths and project names</li>" +
    "<li>The records themselves, which goodall reads and never changes</li>" +
    "</ul></div></div>" +
    '<h3 id="history-sharing-question" class="name">How much to share</h3>' +
    '<div class="choice sharing" role="radiogroup" aria-labelledby="history-sharing-question">' +
    '<label class="on" for="sharing-metadata"><input type="radio" id="sharing-metadata" aria-labelledby="sharing-metadata-name" aria-describedby="sharing-metadata-help" name="sharing_level" data-choice="history.sharing_level" value="metadata" checked>' +
    '<strong id="sharing-metadata-name">Metadata only</strong><span class="small muted option-text" id="sharing-metadata-help">Times, kinds of step and tools, with your own words.</span></label>' +
    '<label class="unavailable" for="sharing-redacted"><input type="radio" id="sharing-redacted" aria-labelledby="sharing-redacted-name" aria-describedby="sharing-redacted-help" name="sharing_level" value="redacted" disabled>' +
    '<strong id="sharing-redacted-name">A redacted record</strong><span class="small muted option-text" id="sharing-redacted-help">The conversations, with keys and addresses replaced. Not built yet for history.</span></label>' +
    "</div>" + problemLine("history.sharing_level") +
    wizardButtons("leaves");
}

function reviewScreen() {
  var rows = historyEvidencePreview(found(), state.history);
  var html = "<h1>Review</h1>" +
    '<p class="muted lead">This is how the export opens. Goodall fills in the rest from the records.</p>' +
    '<div class="found-card evidence"><dl>';
  for (var index = 0; index < rows.length; index++) {
    // The last row is the step the person marked, the point of the whole export.
    var rowClass = index === rows.length - 1 && state.history.moment ? ' class="moment"' : "";
    html += "<dt" + rowClass + ">" + rows[index].label + "</dt><dd" + rowClass + ">" + escapeHtml(rows[index].text) + "</dd>";
  }
  html += "</dl></div>";
  var inventory = historyInventory(found(), state.history);
  var counts = historyStepCounts(found(), state.history);
  var leftOut = [];
  for (var folderIndex = 0; folderIndex < inventory.folders.length; folderIndex++) {
    if (state.history.unticked[inventory.folders[folderIndex]]) {
      leftOut.push('<span class="mono">' + escapeHtml(folderForPeople(inventory.folders[folderIndex], found().home_folder)) + "</span>");
    }
  }
  if (inventory.unplaced > 0 && !state.history.include_unplaced) {
    leftOut.push("work goodall could not place in a folder");
  }
  html += '<div class="two-lists"><div class="found-card goes"><h3>In the export</h3><ul class="marks">' +
    "<li>" + countOf(counts.total, "step", "steps") + " from " + escapeHtml(rangeForPeople(state.history)) + "</li>" +
    "<li>Times, kinds of step and tools</li>" +
    "<li>Your words above</li>" +
    '</ul></div><div class="found-card stays"><h3>Stays on this Mac</h3><ul class="marks">' +
    "<li>Every prompt, reply and command</li>" +
    "<li>File names, folder paths and project names</li>" +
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
  // The export's folder is named for how much is shared, and metadata is the one level the history path makes today.
  html += '<div class="make-row"><button class="finish-button" data-action="finish"' + (messages.length ? ' aria-disabled="true"' : "") + ">Make the export</button>" +
    '<p>Goodall writes it to <span class="mono">' + escapeHtml(found().export_folder) + "</span> on this Mac. Nothing is sent anywhere.</p></div>";
  if (finishPresses > 0 && !messages.length) {
    html += '<div class="handed" data-history-saved><strong>Goodall is making your export.</strong> The summary opens here in a few seconds.' +
      '<p class="small muted">Your browser saved your answers as ' + escapeHtml(starting.answers_file_name) + " in " + escapeHtml(starting.downloads_folder) +
      ". If it asks where to save the file, choose that folder. If no page opens, look at the Terminal window where you ran goodall onboard.</p></div>";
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
  } else if (action === "history-day") {
    history.since = target.getAttribute("data-day");
    history.until = history.since;
    dropMomentLeftOut(found(), history);
    render();
    return true;
  } else if (action === "history-application") {
    var name = target.getAttribute("data-application");
    history.hidden_applications[name] = !history.hidden_applications[name];
    render();
    return true;
  } else if (action === "history-mark") {
    var days = historyDaysInRange(found(), history);
    var step = days[Number(target.getAttribute("data-day"))].steps[Number(target.getAttribute("data-step"))];
    history.moment = sameAddress(step.address, history.moment) ? null : step.address;
    var scrolled = window.scrollY;
    render();
    window.scrollTo(0, scrolled);
    var again = document.querySelector('[data-action="history-mark"][data-day="' + target.getAttribute("data-day") + '"][data-step="' + target.getAttribute("data-step") + '"]');
    if (again && again.focus) again.focus({ preventScroll: true });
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
  } else {
    return false;
  }
  markLeft("history.folders");
  dropMomentLeftOut(found(), state.history);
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
      untilBox.max = latestUntil();
      untilBox.value = state.history.until;
    }
  }
  dropMomentLeftOut(found(), state.history);
  var range = document.querySelector('[data-live="history-range"]');
  if (range) range.innerHTML = rangeSummary();
}
