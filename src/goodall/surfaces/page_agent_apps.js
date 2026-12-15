// The agent apps goodall reads, in the order its pages list them: the one place a page learns their names.
//
// Who uses it: goodall.surfaces.setup_page and goodall.surfaces.activity_page put this file before their own
// script. When goodall learns to read another agent app, add it here and every page names it.
// tests/surfaces/test_agent_app_names_on_pages.py fails when a page types the names out itself, and
// tests/surfaces/test_history_wizard_drawing.py when this list and goodall's own (TOOL_NAMES) differ.
//
// `unit` is what the app calls one piece of work, for one and for several. `arranged_in_folders` is false for an
// app that keeps no folder for its work, so no folder can choose it. `source` is its name in goodall's records
// (goodall.attribution.timeline_entries), which the saved answers use.
var AGENT_APPS = [
  { name: "Claude Code", source: "claude", unit: ["session", "sessions"], arranged_in_folders: true },
  { name: "Antigravity", source: "antigravity", unit: ["conversation", "conversations"], arranged_in_folders: false },
  { name: "Codex", source: "codex", unit: ["thread", "threads"], arranged_in_folders: true }
];

function agentAppNames() {
  var names = [];
  for (var index = 0; index < AGENT_APPS.length; index++) {
    names.push(AGENT_APPS[index].name);
  }
  return names;
}

// Names as a person would say them: "Claude Code, Antigravity and Codex". `joiner` is "and" or "or".
function namesInWords(names, joiner) {
  if (names.length < 2) {
    return names.join("");
  }
  return names.slice(0, names.length - 1).join(", ") + " " + joiner + " " + names[names.length - 1];
}

// The mark around words goodall fills in from a list, so a reader of the design library can tell them from words
// somebody wrote: there they are shown as {agent apps: ...} and underlined with dots. A person sees no difference.
// `text` is made safe here.
function filledInWords(list, text) {
  var safe = String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return '<span data-filled-in="' + list + '">' + safe + "</span>";
}
