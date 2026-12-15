// The activity page's portable part: what the page shows for the days,
// applications and workstreams a person chose, and the export it asks for.
// goodall.surfaces.activity_page copies this file, unchanged, into the page,
// after page_toml.js. Nothing here touches the page, so the tests run it
// with the JavaScript that comes with macOS (osascript -l JavaScript),
// handing it the document goodall writes into the page
// (goodall.surfaces.activity_sources).
//
// `state` is what the person chose: `since` and `until` (days, both
// counted), `applicationsOff` and `workstreamsOff` (names left out, as
// lists), `sharingLevel` ("metadata" or "redacted") and `onlyChosenDays`.

var MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
var WEEKDAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

// The state a page opens with: every day the record covers, nothing left out, the metadata export.
function startingState(data) {
  return {
    since: data.first_day,
    until: data.last_day,
    applicationsOff: [],
    workstreamsOff: [],
    sharingLevel: "metadata",
    onlyChosenDays: false
  };
}

function dayIsChosen(state, day) {
  return day >= state.since && day <= state.until;
}

// True when the person narrowed the days: the range no longer covers every day of the record.
function daysAreNarrowed(data, state) {
  return state.since > data.first_day || state.until < data.last_day;
}

function isOff(list, name) {
  return list.indexOf(name) !== -1;
}

// "2026-12-05" as "Sat, Dec 5". Read as plain numbers, so no time zone can move the day.
function dayForPeople(day) {
  var parts = day.split("-");
  var date = new Date(Date.UTC(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2])));
  return WEEKDAY_NAMES[date.getUTCDay()] + ", " + MONTH_NAMES[date.getUTCMonth()] + " " + date.getUTCDate();
}

function rangeForPeople(since, until) {
  if (since === until) {
    return dayForPeople(since);
  }
  return dayForPeople(since) + " to " + dayForPeople(until);
}

// How many days lie strictly between two days.
function daysBetween(earlier, later) {
  var first = earlier.split("-");
  var second = later.split("-");
  var gap = Date.UTC(Number(second[0]), Number(second[1]) - 1, Number(second[2])) -
    Date.UTC(Number(first[0]), Number(first[1]) - 1, Number(first[2]));
  return Math.round(gap / 86400000) - 1;
}

// Seconds as a person says a length of time: "1h 40m", "12m", "under a minute".
function durationWords(seconds) {
  var minutes = Math.round(seconds / 60);
  if (minutes < 1) {
    return seconds > 0 ? "under a minute" : "0m";
  }
  var hours = Math.floor(minutes / 60);
  if (hours === 0) {
    return minutes + "m";
  }
  return hours + "h " + (minutes % 60) + "m";
}

// The command that opens one work block on the work block page, where marked mistakes can be edited. This page
// has no server and cannot open that page itself (ADR 0012), so it shows the command to run.
function summaryCommandFor(block) {
  return "goodall summary " + block.id;
}

function countOf(number, one, many) {
  return number + " " + (number === 1 ? one : many);
}

// Every day with something recorded, in order: its time at the keyboard, its
// work blocks and its agent steps, and how many empty days came before it.
// Empty days get no row of their own, so a record with gaps stays short.
function daysWithActivity(data) {
  var byDay = {};
  function at(day) {
    if (!byDay[day]) {
      byDay[day] = { day: day, seconds: 0, workBlocks: 0, steps: 0, sessions: 0, inWorkBlocks: false };
    }
    return byDay[day];
  }
  var index;
  for (index = 0; index < data.application_time.rows.length; index++) {
    at(data.application_time.rows[index].day).seconds += data.application_time.rows[index].seconds;
  }
  for (index = 0; index < data.application_time.idle.length; index++) {
    at(data.application_time.idle[index].day);
  }
  for (index = 0; index < data.work_blocks.length; index++) {
    at(data.work_blocks[index].day).workBlocks += 1;
    at(data.work_blocks[index].day).inWorkBlocks = true;
  }
  for (index = 0; index < data.agent_sessions.length; index++) {
    var row = data.agent_sessions[index];
    at(row.day).steps += row.person_steps + row.agent_steps + row.unlabeled_steps;
    at(row.day).sessions += 1;
  }
  var allDays = Object.keys(byDay).sort();
  var days = [];
  for (index = 0; index < allDays.length; index++) {
    // The page covers the days from the first to the last the document names; earlier days are left off.
    if (allDays[index] >= data.first_day && allDays[index] <= data.last_day) {
      days.push(allDays[index]);
    }
  }
  var listed = [];
  for (index = 0; index < days.length; index++) {
    var entry = byDay[days[index]];
    entry.quietDaysBefore = index === 0 ? 0 : daysBetween(days[index - 1], days[index]);
    listed.push(entry);
  }
  return listed;
}

// Time by application for the chosen days, longest first. An application the
// person left out is still listed, marked off, and counts toward no total.
function applicationTotals(data, state) {
  var byName = {};
  var names = [];
  var index;
  for (index = 0; index < data.application_time.rows.length; index++) {
    var row = data.application_time.rows[index];
    if (!dayIsChosen(state, row.day)) {
      continue;
    }
    if (!byName[row.application]) {
      byName[row.application] = {
        application: row.application,
        on: !isOff(state.applicationsOff, row.application),
        seconds: 0,
        workBlockSeconds: 0,
        days: [],
        titleSeconds: {},
        titlesLeftOut: 0
      };
      names.push(row.application);
    }
    var total = byName[row.application];
    total.seconds += row.seconds;
    total.workBlockSeconds += row.work_block_seconds;
    total.days.push({ day: row.day, seconds: row.seconds });
    total.titlesLeftOut += row.titles_left_out;
    for (var place = 0; place < row.titles.length; place++) {
      var title = row.titles[place];
      total.titleSeconds[title.title] = (total.titleSeconds[title.title] || 0) + title.seconds;
    }
  }
  var rows = [];
  var seconds = 0;
  var workBlockSeconds = 0;
  var longest = 0;
  for (index = 0; index < names.length; index++) {
    var one = byName[names[index]];
    one.titles = [];
    for (var name in one.titleSeconds) {
      one.titles.push({ title: name, seconds: one.titleSeconds[name] });
    }
    one.titles.sort(function (first, second) { return second.seconds - first.seconds; });
    delete one.titleSeconds;
    rows.push(one);
    if (one.on) {
      seconds += one.seconds;
      workBlockSeconds += one.workBlockSeconds;
    }
    if (one.seconds > longest) {
      longest = one.seconds;
    }
  }
  rows.sort(function (first, second) {
    return second.seconds - first.seconds || (first.application < second.application ? -1 : 1);
  });
  var idleSeconds = 0;
  for (index = 0; index < data.application_time.idle.length; index++) {
    if (dayIsChosen(state, data.application_time.idle[index].day)) {
      idleSeconds += data.application_time.idle[index].seconds;
    }
  }
  return { rows: rows, seconds: seconds, workBlockSeconds: workBlockSeconds, longest: longest, idleSeconds: idleSeconds };
}

// The work blocks on the chosen days in the chosen workstreams, oldest first.
function workBlocksShown(data, state) {
  var shown = [];
  for (var index = 0; index < data.work_blocks.length; index++) {
    var block = data.work_blocks[index];
    if (dayIsChosen(state, block.day) && !isOff(state.workstreamsOff, block.workstream)) {
      shown.push(block);
    }
  }
  shown.sort(function (first, second) {
    return first.day === second.day ? (first.started < second.started ? -1 : 1) : (first.day < second.day ? -1 : 1);
  });
  return shown;
}

// An agent row counts when its day is chosen and its work block's workstream is not left out.
function agentRowIsChosen(state, row) {
  if (!dayIsChosen(state, row.day)) {
    return false;
  }
  return row.work_block_id === null || !isOff(state.workstreamsOff, row.workstream);
}

function emptyAgentCount() {
  return { sessions: 0, uncountedSessions: 0, personSteps: 0, agentSteps: 0, unlabeledSteps: 0, sessionsSeen: {} };
}

function addToAgentCount(count, row) {
  if (!count.sessionsSeen[row.session]) {
    count.sessionsSeen[row.session] = true;
    count.sessions += 1;
    // A session the record does not hold: goodall knows it happened and has not read its steps.
    if (!row.recorded) {
      count.uncountedSessions += 1;
    }
  }
  count.personSteps += row.person_steps;
  count.agentSteps += row.agent_steps;
  count.unlabeledSteps += row.unlabeled_steps;
}

// Agent sessions by tool for what is chosen. `inside` is what happened in a
// work block: its sessions, and the steps by who acted. `outside` is every
// other session, which in mixed account mode is everything else on this Mac;
// a session with a step inside a work block is counted inside only.
// `projects` splits the tool's sessions the same way, largest first.
function toolTotals(data, state) {
  var insideSessions = {};
  var index;
  var row;
  for (index = 0; index < data.agent_sessions.length; index++) {
    row = data.agent_sessions[index];
    if (agentRowIsChosen(state, row) && row.work_block_id !== null) {
      insideSessions[row.session] = true;
    }
  }
  var byTool = {};
  var tools = [];
  for (index = 0; index < data.agent_sessions.length; index++) {
    row = data.agent_sessions[index];
    if (!agentRowIsChosen(state, row)) {
      continue;
    }
    if (!byTool[row.tool]) {
      byTool[row.tool] = { tool: row.tool, inside: emptyAgentCount(), outside: emptyAgentCount(), byProject: {}, projectNames: [] };
      tools.push(row.tool);
    }
    var tool = byTool[row.tool];
    var projectName = row.project === null ? "" : row.project;
    if (!tool.byProject[projectName]) {
      tool.byProject[projectName] = { project: row.project, inside: emptyAgentCount(), outside: emptyAgentCount() };
      tool.projectNames.push(projectName);
    }
    var project = tool.byProject[projectName];
    if (row.work_block_id !== null) {
      addToAgentCount(tool.inside, row);
      addToAgentCount(project.inside, row);
    } else if (!insideSessions[row.session]) {
      addToAgentCount(tool.outside, row);
      addToAgentCount(project.outside, row);
    }
  }
  var totals = [];
  for (index = 0; index < tools.length; index++) {
    var one = byTool[tools[index]];
    one.projects = [];
    for (var place = 0; place < one.projectNames.length; place++) {
      one.projects.push(one.byProject[one.projectNames[place]]);
    }
    one.projects.sort(function (first, second) {
      return (second.inside.sessions + second.outside.sessions) - (first.inside.sessions + first.outside.sessions);
    });
    delete one.byProject;
    delete one.projectNames;
    totals.push(one);
  }
  totals.sort(function (first, second) {
    return (second.inside.sessions + second.outside.sessions) - (first.inside.sessions + first.outside.sessions) ||
      (first.tool < second.tool ? -1 : 1);
  });
  return totals;
}

// The numbers at the top of the page for what is chosen.
function headline(data, state) {
  var blocks = workBlocksShown(data, state);
  var applications = applicationTotals(data, state);
  var tools = toolTotals(data, state);
  var numbers = {
    workBlocks: blocks.length,
    workBlockSeconds: 0,
    notes: 0,
    mistakes: 0,
    keyboardSeconds: applications.seconds,
    idleSeconds: applications.idleSeconds,
    insideSessions: 0,
    outsideSessions: 0,
    personSteps: 0,
    agentSteps: 0,
    unlabeledSteps: 0
  };
  var index;
  for (index = 0; index < blocks.length; index++) {
    numbers.workBlockSeconds += blocks[index].seconds;
    numbers.notes += blocks[index].notes.length;
    numbers.mistakes += blocks[index].mistakes.length;
  }
  for (index = 0; index < tools.length; index++) {
    numbers.insideSessions += tools[index].inside.sessions;
    numbers.outsideSessions += tools[index].outside.sessions;
    numbers.personSteps += tools[index].inside.personSteps + tools[index].outside.personSteps;
    numbers.agentSteps += tools[index].inside.agentSteps + tools[index].outside.agentSteps;
    numbers.unlabeledSteps += tools[index].inside.unlabeledSteps + tools[index].outside.unlabeledSteps;
  }
  return numbers;
}

// Who acted, in words: "you 12 · agents 340", with the steps no rule labels yet said apart.
function whoActedWords(count) {
  var words = "you " + count.personSteps + " · agents " + count.agentSteps;
  if (count.unlabeledSteps > 0) {
    words += " · not labeled yet " + count.unlabeledSteps;
  }
  return words;
}

// What the export chosen will hold, and which of the page's choices it can honor.
// Nothing here is a wish: `daysHonored` is true only for the one export that
// takes days today, and no export takes applications or workstreams.
function exportPlan(data, state) {
  var narrowed = daysAreNarrowed(data, state);
  var redacted = state.sharingLevel === "redacted";
  var onlyDays = !redacted && narrowed && state.onlyChosenDays;
  var plan = {
    sharingLevel: redacted ? "redacted" : "metadata",
    daysCanBeHonored: !redacted && narrowed,
    onlyChosenDays: onlyDays,
    applicationsLeftOut: state.applicationsOff.length,
    workstreamsLeftOut: state.workstreamsOff.length
  };
  if (redacted) {
    plan.what = "The redacted record";
    plan.holds = "The words of your agent conversations in every work block, with text that matches known patterns replaced: keys, email addresses, phone numbers, the path of web addresses, your user name in folder paths, and the terms in your redaction list. It matches patterns only and misses names and context, so read it before you send it.";
    plan.days = "Every work block. The redacted record cannot be narrowed to days yet.";
    plan.command = "goodall export scout --redact";
  } else if (onlyDays) {
    plan.what = "Metadata only, for the days you chose";
    plan.holds = "Times, durations, who acted and tool names for the " + namesInWords(agentAppNames(), "and") + " sessions on this Mac in those days. No prompt, reply, command, file name or path. Narrowed to days, it holds agent sessions only: time by application and work blocks go in only with the whole record.";
    if (data.account_mode === "mixed") {
      plan.holds += " In this account that includes the sessions outside your work blocks.";
    }
    plan.days = rangeForPeople(state.since, state.until);
    plan.command = "goodall export metadata --since " + state.since + " --until " + state.until;
  } else {
    plan.what = "Metadata only, the whole record";
    plan.holds = "Times, durations, who acted, and tool and application names from goodall's fixed lists, for every work block. No prompt, reply, command, note, window title, file name or path.";
    plan.days = "Every day of the record, " + rangeForPeople(data.first_day, data.last_day) + ".";
    plan.command = "goodall export metadata";
  }
  return plan;
}

// The small file Make the export has the browser save, which goodall reads (goodall.surfaces.activity_export).
function exportRequestToml(data, state) {
  var plan = exportPlan(data, state);
  var lines = [
    "# Saved by goodall's activity page. Goodall reads it, makes the export and deletes this file.",
    "schema_version = " + data.export_file_schema_version,
    "action = " + tomlString("export"),
    "one_time_code = " + tomlString(data.one_time_code),
    "sharing_level = " + tomlString(plan.sharingLevel),
    "only_chosen_days = " + (plan.onlyChosenDays ? "true" : "false")
  ];
  if (plan.onlyChosenDays) {
    lines.push("since = " + state.since);
    lines.push("until = " + state.until);
  }
  return lines.join("\n") + "\n";
}

// The state as the page keeps it in its address, so a reload comes back to the same view.
function hashFromState(state, screen, open) {
  var parts = ["screen=" + screen, "since=" + state.since, "until=" + state.until];
  if (state.applicationsOff.length) {
    parts.push("apps_off=" + encodeURIComponent(state.applicationsOff.join("|")));
  }
  if (state.workstreamsOff.length) {
    parts.push("workstreams_off=" + encodeURIComponent(state.workstreamsOff.join("|")));
  }
  if (state.sharingLevel !== "metadata") {
    parts.push("level=" + state.sharingLevel);
  }
  if (state.onlyChosenDays) {
    parts.push("only_days=1");
  }
  if (open.length) {
    parts.push("open=" + encodeURIComponent(open.join("|")));
  }
  return "#" + parts.join("&");
}

// The view an address names: {state, screen, open}. Anything the address does
// not say, or says wrongly, is as the page opens.
function viewFromHash(data, hash) {
  var view = { state: startingState(data), screen: "activity", open: [] };
  var pairs = hash.replace(/^#/, "").split("&");
  for (var index = 0; index < pairs.length; index++) {
    var cut = pairs[index].indexOf("=");
    if (cut === -1) {
      continue;
    }
    var key = pairs[index].slice(0, cut);
    var value = decodeURIComponent(pairs[index].slice(cut + 1));
    var isDay = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value);
    if (key === "screen" && (value === "activity" || value === "export" || value === "review")) {
      view.screen = value;
    } else if (key === "since" && isDay && value >= data.first_day && value <= data.last_day) {
      view.state.since = value;
    } else if (key === "until" && isDay && value >= data.first_day && value <= data.last_day) {
      view.state.until = value;
    } else if (key === "apps_off" && value) {
      view.state.applicationsOff = value.split("|");
    } else if (key === "workstreams_off" && value) {
      view.state.workstreamsOff = value.split("|");
    } else if (key === "level" && value === "redacted" && data.redacted_record_can_be_made) {
      view.state.sharingLevel = "redacted";
    } else if (key === "only_days" && value === "1") {
      view.state.onlyChosenDays = true;
    } else if (key === "open" && value) {
      view.open = value.split("|");
    }
  }
  if (view.state.since > view.state.until) {
    view.state.since = data.first_day;
    view.state.until = data.last_day;
  }
  return view;
}
