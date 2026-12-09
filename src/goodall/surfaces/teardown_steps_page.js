// The teardown steps page's portable part: the checks on the choices and
// the file they become. goodall.surfaces.teardown_steps_page copies this
// file, unchanged, into the page it writes, after page_toml.js (whose
// tomlString it uses) and ahead of the page's own script.
//
// Why it is a file of its own: nothing here touches the page, so
// tests/surfaces/test_teardown_steps_page_script.py can run these functions
// with the JavaScript that comes with macOS (osascript -l JavaScript) and
// hand the file text back to goodall's own reader, without a browser.
//
// The page decides nothing goodall does not check again: goodall refuses a
// file that leaves a step out. The check here only lets a person see the
// problem while still on the page.

// `choices` maps a step's id to "confirmed" or "skipped", or has no entry
// for a step the person has not chosen. `steps` is the document's list.
// Returns the ids of the steps that can be chosen and have not been.
function stepsWithoutAChoice(steps, choices) {
  var missing = [];
  for (var index = 0; index < steps.length; index++) {
    var step = steps[index];
    if (step.built && choices[step.id] !== "confirmed" && choices[step.id] !== "skipped") {
      missing.push(step.id);
    }
  }
  return missing;
}

// The text of the file the Save button hands the browser to save: one
// [[steps]] table for each step that can be chosen, in the page's order.
function stepsFileText(steps, choices, oneTimeCode, schemaVersion) {
  var lines = [];
  lines.push("# The outcome of each account step, from goodall's teardown steps page.");
  lines.push("schema_version = " + schemaVersion);
  lines.push("one_time_code = " + tomlString(oneTimeCode));
  for (var index = 0; index < steps.length; index++) {
    var step = steps[index];
    if (!step.built) {
      continue;
    }
    lines.push("");
    lines.push("[[steps]]");
    lines.push("step = " + tomlString(step.id));
    lines.push("outcome = " + tomlString(choices[step.id]));
  }
  return lines.join("\n") + "\n";
}
