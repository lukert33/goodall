// The note form's portable part: the note, the checks on it, and the file it
// becomes. goodall.note_form copies this file, unchanged, into the form it
// writes, after page_toml.js (whose tomlString and tomlMultilineString it
// uses) and ahead of the form's own script.
//
// Why it is a file of its own: nothing here touches the page (no document,
// no window), so tests/test_note_form_script.py can run these functions
// with the JavaScript that comes with macOS (osascript -l JavaScript) and
// hand the text noteFileText returns to goodall's own reader, without a
// browser.
//
// The form decides nothing goodall does not check again. Every check here
// mirrors one goodall makes when it writes the note (goodall.records,
// goodall.annotate_command, goodall.note_form), only so a person sees a
// problem while still on the form: from the menu bar they would otherwise
// learn of it only from a notification. Goodall's own checks are the ones
// that count. When a rule changes there, change it here too; the tests say
// so if the two disagree on the samples.

// goodall.records.EMAIL_PATTERN and SECRET_PATTERNS, which goodall uses to
// keep email addresses and secrets out of every record.
var EMAIL_PATTERN = /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}/;
var SECRET_PATTERNS = [
  /sk-[A-Za-z0-9_-]{20,}/,
  /(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}/,
  /github_pat_[A-Za-z0-9_]{20,}/,
  /AKIA[0-9A-Z]{16}/,
  /xox[abprs]-[A-Za-z0-9-]{10,}/,
  /-----BEGIN [A-Z ]*PRIVATE KEY-----/
];

// What a datetime-local box holds: a date and a time on this Mac's clock,
// with no zone, such as 2026-12-01T14:05, sometimes with seconds.
var LOCAL_FIELD_PATTERN = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/;

var MINUTE_MILLISECONDS = 60 * 1000;

// The form's working copy of the note, made from the document goodall wrote
// into the page. `moment` is a Date, or null while the moment box holds
// something that is not a date and time; it starts at `openedAt`, the
// moment the command started, which is when the person chose Add note….
function startingNote(starting) {
  var openedAt = new Date(starting.opened_at);
  return { text: "", moment: openedAt, openedAt: openedAt };
}

function twoDigits(number) {
  return (number < 10 ? "0" : "") + number;
}

// `moment` as the moment box shows it: this Mac's local time, to the minute.
function localFieldValue(moment) {
  return moment.getFullYear() + "-" + twoDigits(moment.getMonth() + 1) + "-" + twoDigits(moment.getDate()) +
    "T" + twoDigits(moment.getHours()) + ":" + twoDigits(moment.getMinutes());
}

// The Date the moment box's value means, in this Mac's local time, or null.
function momentFromLocalField(value) {
  var match = LOCAL_FIELD_PATTERN.exec(value);
  if (!match) {
    return null;
  }
  return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]),
    Number(match[4]), Number(match[5]), Number(match[6] || "0"));
}

// The person typed or picked a moment. The box shows minutes only, so the
// minute the form opened in stands for the exact moment it opened: a person
// who changes the box and changes it back gets the moment they started with.
function setMomentFromField(state, value) {
  if (value === localFieldValue(state.openedAt)) {
    state.moment = state.openedAt;
    return;
  }
  state.moment = momentFromLocalField(value);
}

// Move the moment back `minutes` minutes, as the "earlier" buttons do.
function moveEarlier(state, minutes) {
  var from = state.moment || state.openedAt;
  state.moment = new Date(from.getTime() - minutes * MINUTE_MILLISECONDS);
}

function backToOpening(state) {
  state.moment = state.openedAt;
}

// How many whole minutes before the form opened the moment is.
function minutesBeforeOpening(state) {
  return Math.round((state.openedAt.getTime() - state.moment.getTime()) / MINUTE_MILLISECONDS);
}

// What is wrong with the note, by place ("text", "moment"); empty when it can
// be saved. `maximumCharacters` is goodall's own limit, written into the page.
function problemsIn(state, maximumCharacters) {
  var problems = {};
  if (state.text.trim() === "") {
    problems.text = "Write your note first.";
  } else if (state.text.length > maximumCharacters) {
    problems.text = "This is longer than a note may be. If it is a transcript or a log, write a short note that says where it is kept.";
  } else if (looksLikeASecret(state.text)) {
    problems.text = "Take out what looks like a secret, such as an API key: notes are made to be published. If it was real, revoke it.";
  } else if (EMAIL_PATTERN.test(state.text)) {
    problems.text = "Take out the email address: notes are made to be published. Name a person by their contributor id instead.";
  }
  if (state.moment === null || isNaN(state.moment.getTime())) {
    problems.moment = "Enter the date and time the note is about.";
  } else if (state.moment.getTime() > state.openedAt.getTime()) {
    problems.moment = "The moment cannot be later than when you opened this form, " + localFieldValue(state.openedAt).replace("T", " ") + ".";
  }
  return problems;
}

function looksLikeASecret(text) {
  for (var index = 0; index < SECRET_PATTERNS.length; index++) {
    if (SECRET_PATTERNS[index].test(text)) {
      return true;
    }
  }
  return false;
}

// `moment` in UTC to the second, as goodall reads it: 2026-12-01T14:05:37Z.
// A TOML date and time with an offset, so it needs no quotes.
function utcText(moment) {
  return moment.toISOString().slice(0, 19) + "Z";
}

// The text of the file the Save note button hands the browser to save.
// goodall.note_form reads it; docs/note-form.md describes it.
function noteFileText(state, oneTimeCode, schemaVersion) {
  var lines = [];
  lines.push("# A note from goodall's note form. Goodall records it and then deletes this file.");
  lines.push("schema_version = " + schemaVersion);
  lines.push("one_time_code = " + tomlString(oneTimeCode));
  lines.push("occurred_at = " + utcText(state.moment));
  lines.push("text = " + tomlMultilineString(state.text));
  return lines.join("\n") + "\n";
}
