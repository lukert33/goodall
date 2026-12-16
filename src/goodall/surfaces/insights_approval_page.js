// The insights approval page's portable part: what would go, the sentence
// that says it, and the file the Approve and Cancel buttons save.
// goodall.surfaces.insights_approval_page copies this file, unchanged, into
// the page it writes, after page_toml.js (whose tomlString it uses) and
// ahead of the page's own script.
//
// Why it is a file of its own: nothing here touches the page, so
// tests/surfaces/test_insights_approval_page_script.py can run these
// functions with the JavaScript that comes with macOS
// (osascript -l JavaScript), and check that the sentence is the one Python
// writes when the page opens.
//
// The page decides nothing goodall does not check again: goodall refuses a
// file that offers an app or folder it did not list, an approval with
// nothing ticked, and an app that records no folders while a folder is
// unticked. The checks here only let a person see that while still on the page.

var MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December"
];

// `iso` is "2026-12-01". With the year: "December 1, 2026".
function dayInWords(iso, withYear) {
  var parts = iso.split("-");
  var words = MONTH_NAMES[parseInt(parts[1], 10) - 1] + " " + parseInt(parts[2], 10);
  if (withYear) {
    words += ", " + parts[0];
  }
  return words;
}

// "on December 1" for one day, "from December 1 to December 14" for a range,
// and, for a range across years, "from December 28, 2026 to January 3, 2027".
function daysInWords(firstIso, lastIso) {
  if (firstIso === lastIso) {
    return "on " + dayInWords(firstIso, false);
  }
  var acrossYears = firstIso.slice(0, 4) !== lastIso.slice(0, 4);
  return "from " + dayInWords(firstIso, acrossYears) + " to " + dayInWords(lastIso, acrossYears);
}

// "Claude Code, Codex and Antigravity".
function namesAsWords(names) {
  if (names.length < 2) {
    return names.join("");
  }
  return names.slice(0, names.length - 1).join(", ") + " and " + names[names.length - 1];
}

// Whether every project is ticked. An app that keeps no folder for its work
// can go only then, because goodall cannot tell which project one of its
// conversations belongs to.
function everyProjectTicked(projectTicks) {
  for (var index = 0; index < projectTicks.length; index++) {
    if (!projectTicks[index]) {
      return false;
    }
  }
  return true;
}

function someTicked(ticks) {
  for (var index = 0; index < ticks.length; index++) {
    if (ticks[index]) {
      return true;
    }
  }
  return false;
}

// True when the app is left out because a project is unticked: its own tick
// no longer counts, and the page shows it unticked and unavailable.
function appIsLeftOut(app, projectTicks) {
  return !app.arranged_in_folders && !everyProjectTicked(projectTicks);
}

// The second line of a left-out app's row.
function leftOutWords(app) {
  return "Left out, because " + app.name + " does not record which project a conversation belongs to.";
}

// The apps that would go: ticked, and not left out. With no project ticked
// nothing goes at all. `appTicks` and `projectTicks` are lists of true and
// false in the order of `apps` and of the document's projects.
function appsThatWillGo(apps, appTicks, projectTicks) {
  var going = [];
  if (!someTicked(projectTicks)) {
    return going;
  }
  for (var index = 0; index < apps.length; index++) {
    if (appTicks[index] && !appIsLeftOut(apps[index], projectTicks)) {
      going.push(apps[index]);
    }
  }
  return going;
}

function foldersThatWillGo(folders, projectTicks) {
  var going = [];
  for (var index = 0; index < folders.length; index++) {
    if (projectTicks[index]) {
      going.push(folders[index]);
    }
  }
  return going;
}

// The owner's sentence (ADR 0048), naming only the apps that will go.
function requestSentence(appNames, firstIso, lastIso) {
  return "If you approve, goodall will give the agent that asked the words of your " +
    namesAsWords(appNames) + " sessions " + daysInWords(firstIso, lastIso) +
    ". Do you agree to send this request?";
}

// The text of the file Approve or Cancel hands the browser to save. A
// cancellation holds no apps and no folders. `outcome` is "approved" or
// "cancelled"; `appSources` and `folders` are lists of strings.
function answerFileText(outcome, appSources, folders, oneTimeCode, schemaVersion) {
  var lines = [];
  lines.push("# The answer from goodall's insights approval page.");
  lines.push("schema_version = " + schemaVersion);
  lines.push("one_time_code = " + tomlString(oneTimeCode));
  lines.push("outcome = " + tomlString(outcome));
  if (outcome === "approved") {
    lines.push("apps = " + tomlList(appSources));
    lines.push("folders = " + tomlList(folders));
  }
  return lines.join("\n") + "\n";
}

function tomlList(values) {
  var items = [];
  for (var index = 0; index < values.length; index++) {
    items.push(tomlString(values[index]));
  }
  return "[" + items.join(", ") + "]";
}
