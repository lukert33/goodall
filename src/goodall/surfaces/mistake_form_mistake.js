// The mistake form's portable part: the person's words, the checks on them,
// and the file they become. goodall.surfaces.mistake_form copies this file,
// unchanged, into the form it writes, after page_toml.js (whose
// tomlMultilineString and tomlString it uses) and page_secrets.js (whose
// looksLikeASecret it uses), and ahead of the form's own script.
//
// Why it is a file of its own: nothing here touches the page (no document,
// no window), so tests/surfaces/test_mistake_form_script.py can run these
// functions with the JavaScript that comes with macOS (osascript -l
// JavaScript) and hand the text mistakeFileText returns to goodall's own
// reader, without a browser.
//
// The form decides nothing goodall does not check again. Every check here
// mirrors one goodall makes when it marks the mistake
// (goodall.capture.mistake_command's check_mistake_text and mark_mistake),
// only so a person sees a problem while still on the form. There is no
// email check: a marked mistake's prose may hold an email address
// (ADR 0031). There is no moment either: goodall marks the mistake at the
// moment the form opened, which the form only shows.

// The form's working copy of the mistake, made from the document goodall
// wrote into the page. `openedAt` is the moment the command started, which
// is when the person chose Mark mistake…, and the moment it is marked at.
function startingMistake(starting) {
  return { text: "", openedAt: new Date(starting.opened_at) };
}

// What is wrong with the mistake, by place ("text"); empty when it can be
// saved. `maximumCharacters` is goodall's own limit, written into the page.
function problemsIn(state, maximumCharacters) {
  var problems = {};
  if (state.text.trim() === "") {
    problems.text = "Say what went wrong first.";
  } else if (state.text.length > maximumCharacters) {
    problems.text = "This is longer than goodall keeps for a mistake. If it is a transcript or a log, say in a few words where it is kept.";
  } else if (looksLikeASecret(state.text)) {
    problems.text = "Take out what looks like a secret, such as an API key. If it was real, revoke it.";
  }
  return problems;
}

// The text of the file the Save mistake button hands the browser to save.
// goodall.surfaces.mistake_form reads it; docs/surfaces/mistake-form.md describes it.
function mistakeFileText(state, oneTimeCode, schemaVersion) {
  var lines = [];
  lines.push("# A marked mistake from goodall's mistake form. Goodall records it and then deletes this file.");
  lines.push("schema_version = " + schemaVersion);
  lines.push("one_time_code = " + tomlString(oneTimeCode));
  lines.push("text = " + tomlMultilineString(state.text));
  return lines.join("\n") + "\n";
}
