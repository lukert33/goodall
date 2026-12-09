// The work block page's portable part: which work block to show first, which of its
// rows to show, and the sentences about what it holds. goodall.surfaces.work_block_page
// copies this file, unchanged, into the page it writes, ahead of the page's own script.
//
// Why it is a file of its own: nothing here touches the page (no document, no window), so
// tests/surfaces/test_work_block_page_script.py can run these functions with the JavaScript
// that comes with macOS (osascript -l JavaScript) without a browser. The page's own script
// only draws what these return. Everything the page writes from a work block's words goes in
// with textContent, never as markup, so a prompt that holds "<script>" shows as text.

// The id of the work block to show first: the one goodall chose (`selected_work_block_id`)
// when the page holds it, else the newest, else null for a page with no work blocks.
function startingWorkBlockId(pageDocument) {
  var blocks = pageDocument.work_blocks;
  for (var index = 0; index < blocks.length; index++) {
    if (blocks[index].id === pageDocument.selected_work_block_id) {
      return blocks[index].id;
    }
  }
  if (blocks.length > 0) {
    return blocks[0].id;
  }
  return null;
}

// The work block with this id, or null.
function workBlockWithId(pageDocument, workBlockId) {
  for (var index = 0; index < pageDocument.work_blocks.length; index++) {
    if (pageDocument.work_blocks[index].id === workBlockId) {
      return pageDocument.work_blocks[index];
    }
  }
  return null;
}

// How long a work block ran, as "45 min" or "1 h 5 min".
function durationWords(startedAt, endedAt) {
  var minutes = Math.round((new Date(endedAt) - new Date(startedAt)) / 60000);
  if (minutes < 60) {
    return minutes + " min";
  }
  var hours = Math.floor(minutes / 60);
  var rest = minutes % 60;
  return rest === 0 ? hours + " h" : hours + " h " + rest + " min";
}

// The words for one work block in the picker. `formatMoment` is the page's own way to write
// a moment in the person's language and time zone; the tests give a plain one.
function workBlockLabel(block, formatMoment) {
  var words = formatMoment(block.started_at) + ", " + durationWords(block.started_at, block.ended_at);
  if (block.workstream) {
    words += ", " + block.workstream;
  }
  return words;
}

// The rows to show: all of them, or without the runs of tool calls, which are most of the rows
// of a long work block and say little about what was asked.
function rowsToShow(block, showToolRuns) {
  var shown = [];
  for (var index = 0; index < block.rows.length; index++) {
    if (showToolRuns || block.rows[index].kind !== "tool_run") {
      shown.push(block.rows[index]);
    }
  }
  return shown;
}

function countWords(count, singular, plural) {
  return count + " " + (count === 1 ? singular : plural);
}

// What the work block held, in one sentence: "2 prompts, 3 replies, 4 tool calls, 1 note and 1 mistake."
function whatItHeld(block) {
  var counts = block.counts;
  var parts = [
    countWords(counts.prompts, "prompt", "prompts"),
    countWords(counts.replies, "reply", "replies"),
    countWords(counts.tool_calls, "tool call", "tool calls"),
    countWords(counts.notes, "note", "notes"),
    countWords(counts.mistakes, "marked mistake", "marked mistakes")
  ];
  return parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1] + ".";
}

// What the rows leave out, or "" when they leave out nothing.
function whatWasLeftOut(block) {
  var parts = [];
  var names = Object.keys(block.left_out);
  for (var index = 0; index < names.length; index++) {
    var count = block.left_out[names[index]];
    if (count > 0) {
      parts.push(count + " " + (names[index] === "reasoning" ? "of the agent's reasoning" : names[index]));
    }
  }
  var sentence = "";
  if (parts.length > 0) {
    sentence = "Not shown: " + parts.join(", ") + ".";
  }
  if (block.rows_not_shown > 0) {
    sentence += (sentence === "" ? "" : " ") + block.rows_not_shown + " later rows are not shown: the page keeps the first rows of a long work block.";
  }
  return sentence;
}

// The sentence for a work block that has no rows, or "".
function emptyWorkBlockWords(block) {
  if (block.rows.length > 0) {
    return "";
  }
  return "Goodall found nothing to show for this work block. Its agent sessions may not have been copied yet, or none ran in it.";
}
