// The work block page's portable part for the retrospective: what a person changed about a marked
// mistake, the checks on it, and the file an edit becomes. goodall.surfaces.work_block_page copies
// this file, unchanged, into the page after page_toml.js (whose tomlString and tomlMultilineString
// it uses), page_secrets.js (whose looksLikeASecret it uses) and work_block_page.js, ahead of the
// page's own script.
//
// Why it is a file of its own: nothing here touches the page (no document, no window), so
// tests/surfaces/test_work_block_page_edits_script.py can run these functions with the JavaScript
// that comes with macOS (osascript -l JavaScript) and hand the text editFileText returns to
// goodall's own reader (goodall.surfaces.retrospective), without a browser.
//
// The page decides nothing goodall does not check again. Every check here mirrors one goodall
// makes when it applies the edit, only so a person sees a problem while still on the page.

// The fields of a mistake a person may change, in the order the page shows them.
var EDITABLE_FIELDS = ["text", "impact", "made_by", "caught", "postmortem_summary"];

// Two event addresses are the same when all five parts are.
function sameAddress(first, second) {
  var parts = ["kept_in", "path", "position", "content_block", "kind"];
  for (var index = 0; index < parts.length; index++) {
    var one = first[parts[index]];
    var other = second[parts[index]];
    if ((one === undefined ? null : one) !== (other === undefined ? null : other)) {
      return false;
    }
  }
  return true;
}

function sameOrigin(firstList, secondList) {
  if (firstList.length !== secondList.length) {
    return false;
  }
  for (var index = 0; index < firstList.length; index++) {
    if (!sameAddress(firstList[index], secondList[index])) {
      return false;
    }
  }
  return true;
}

// A mistake's postmortem summary as the page holds it: "" when there is none.
function summaryWords(mistake) {
  return mistake.postmortem_summary === null || mistake.postmortem_summary === undefined ? "" : mistake.postmortem_summary;
}

// What the person changed: the draft's values that differ from the mistake as saved.
// `draft` has the five EDITABLE_FIELDS (the summary as "" for none) and `mistake_origin`.
// Returns an object with only the changed ones; `mistake_origin` is there when the origin changed.
function changedFields(mistake, draft) {
  var changes = {};
  for (var index = 0; index < EDITABLE_FIELDS.length; index++) {
    var field = EDITABLE_FIELDS[index];
    var before = field === "postmortem_summary" ? summaryWords(mistake) : mistake[field];
    if (draft[field] !== before) {
      changes[field] = draft[field];
    }
  }
  if (!sameOrigin(mistake.mistake_origin, draft.mistake_origin)) {
    changes.mistake_origin = draft.mistake_origin;
  }
  return changes;
}

function hasChanges(changes) {
  return Object.keys(changes).length > 0;
}

// What is wrong with the words of a draft, by place ("text", "postmortem_summary"); empty when it can be saved.
function problemsInWords(words, maximumCharacters) {
  var problems = {};
  if (words.text !== undefined) {
    if (words.text.trim() === "") {
      problems.text = "Say what went wrong first.";
    } else if (words.text.length > maximumCharacters) {
      problems.text = "This is longer than goodall keeps for a mistake. If it is a transcript or a log, say in a few words where it is kept.";
    } else if (looksLikeASecret(words.text)) {
      problems.text = "Take out what looks like a secret, such as an API key. If it was real, revoke it.";
    }
  }
  if (words.postmortem_summary !== undefined) {
    if (words.postmortem_summary.length > maximumCharacters) {
      problems.postmortem_summary = "This is longer than goodall keeps. Say it in fewer words.";
    } else if (looksLikeASecret(words.postmortem_summary)) {
      problems.postmortem_summary = "Take out what looks like a secret, such as an API key. If it was real, revoke it.";
    }
  }
  return problems;
}

// What goodall.core.local_settings.REMOTE_MODEL_PATTERN accepts: it starts with a letter or digit,
// so Claude Code never reads a model's name as a flag.
var REMOTE_MODEL_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._\[\]-]{0,99}$/;

// What is wrong with a model's name typed to turn on summaries written by a model; "" when it is usable.
function problemInModelName(name) {
  var trimmed = name.trim();
  if (trimmed === "") {
    return "Name the model Claude Code should use, such as sonnet.";
  }
  if (!REMOTE_MODEL_PATTERN.test(trimmed)) {
    return "A model's name uses letters, digits, dots, dashes and underscores, such as sonnet, with no spaces.";
  }
  return "";
}

// The words that label a model-written summary: which model wrote it, and when. `asked` is the name
// the person gave; Claude Code's own report of the models used may differ (an alias such as sonnet
// names different models over time), so both are shown.
function modelSummaryLabel(summary, formatMoment) {
  var used = summary.models_used.length > 0 ? summary.models_used.join(", ") : "a model Claude Code did not name";
  var words = "Written by " + used;
  if (summary.model_asked && summary.models_used.join(", ") !== summary.model_asked) {
    words += " (asked for " + summary.model_asked + ")";
  }
  return words + ", " + formatMoment(summary.written_at);
}

// A value of impact, made by or caught, in words: "harm_beyond_the_project" is "harm beyond the project".
function valueWords(value) {
  return String(value).split("_").join(" ");
}

// The entries of a work block that a mistake may point to: the rows that have an event address,
// each with the words the picker shows. `formatClock` writes a moment in the person's time zone.
function originChoices(block, formatClock) {
  var choices = [];
  for (var index = 0; index < block.rows.length; index++) {
    var row = block.rows[index];
    if (!row.address) {
      continue;
    }
    var words = formatClock(row.at) + " " + row.actor + ": " + row.what;
    if (row.text) {
      words += ": " + row.text.replace(/\s+/g, " ").slice(0, 60);
    }
    choices.push({ label: words, address: row.address });
  }
  return choices;
}

// The words for one mistake in the list: when it was marked, and its first words.
function mistakeLabel(mistake, formatMoment) {
  var first = mistake.text.replace(/\s+/g, " ");
  if (first.length > 70) {
    first = first.slice(0, 70) + "…";
  }
  return formatMoment(mistake.marked_at) + ": " + first;
}

// The words for one saved version of a mistake.
function versionWords(version, formatMoment) {
  return formatMoment(version.committed_at) + ": " + version.description;
}

// The text of the file an edit hands the browser to save. goodall.surfaces.retrospective reads it;
// docs/surfaces/work-block-page.md describes it.
//   `edit.action`: "mark", "change", "restore" or "summarize" (ask a model for a summary of `edit.work_block_id`).
//   `edit.mistake_id`: for a change or a restore. `edit.version`: for a restore.
//   `edit.text`: for a mark. `edit.changes`: for a change, the object changedFields returns.
function editFileText(edit, oneTimeCode, schemaVersion) {
  var lines = [];
  lines.push("# An edit of a marked mistake from goodall's work blocks page. Goodall applies it and then deletes this file.");
  lines.push("schema_version = " + schemaVersion);
  lines.push("one_time_code = " + tomlString(oneTimeCode));
  lines.push("action = " + tomlString(edit.action));
  if (edit.action === "summarize") {
    // `edit.work_block_id`; `edit.remote_model` only when the person turns use of a remote model provider on.
    lines.push("work_block_id = " + tomlString(edit.work_block_id));
    if (edit.remote_model) {
      lines.push("remote_model = " + tomlString(edit.remote_model));
    }
    return lines.join("\n") + "\n";
  }
  if (edit.action === "mark") {
    lines.push("text = " + tomlMultilineString(edit.text));
  } else {
    lines.push("mistake_id = " + tomlString(edit.mistake_id));
  }
  if (edit.action === "restore") {
    lines.push("version = " + tomlString(edit.version));
  }
  if (edit.action === "change") {
    var changes = edit.changes;
    for (var index = 0; index < EDITABLE_FIELDS.length; index++) {
      var field = EDITABLE_FIELDS[index];
      if (changes[field] === undefined) {
        continue;
      }
      if (field === "text" || field === "postmortem_summary") {
        lines.push(field + " = " + tomlMultilineString(changes[field]));
      } else {
        lines.push(field + " = " + tomlString(changes[field]));
      }
    }
    if (changes.mistake_origin !== undefined) {
      lines.push("set_mistake_origin = true");
      // Tables come last: in TOML every key after a [[table]] line belongs to that table.
      for (var originIndex = 0; originIndex < changes.mistake_origin.length; originIndex++) {
        var address = changes.mistake_origin[originIndex];
        lines.push("[[mistake_origin]]");
        lines.push("kept_in = " + tomlString(address.kept_in));
        lines.push("path = " + tomlString(address.path));
        if (address.position !== null && address.position !== undefined) {
          lines.push("position = " + address.position);
        }
        if (address.content_block !== null && address.content_block !== undefined) {
          lines.push("content_block = " + address.content_block);
        }
        if (address.kind !== null && address.kind !== undefined) {
          lines.push("kind = " + tomlString(address.kind));
        }
      }
    }
  }
  return lines.join("\n") + "\n";
}
