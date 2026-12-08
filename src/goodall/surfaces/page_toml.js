// Writing TOML from a page's script: the part goodall's pages share.
// goodall.surfaces.pages writes this file into the setup page, the note form
// and the mistake form, ahead of each page's own portable part
// (setup_page_answers.js, note_form_note.js, mistake_form_mistake.js),
// because each saves a small TOML file for goodall to read with Python's
// tomllib. Nothing here touches the page, so the tests run it with the
// JavaScript that comes with macOS (osascript -l JavaScript).

// A TOML basic string: in double quotes, with backslashes, quotes and
// control characters escaped.
function tomlString(value) {
  return '"' + escapedForToml(String(value), false) + '"';
}

// A TOML multi-line basic string, for prose such as the construct or a
// note, whose line breaks are kept as written so the saved file stays
// readable. TOML drops the line break straight after the opening quotes.
function tomlMultilineString(value) {
  return '"""\n' + escapedForToml(String(value), true) + '"""';
}

function escapedForToml(text, keepLineBreaks) {
  var escaped = "";
  for (var index = 0; index < text.length; index++) {
    var character = text.charAt(index);
    var code = text.charCodeAt(index);
    if (character === "\\") {
      escaped += "\\\\";
    } else if (character === '"') {
      escaped += '\\"';
    } else if (character === "\n" && keepLineBreaks) {
      escaped += "\n";
    } else if (character === "\n") {
      escaped += "\\n";
    } else if (character === "\t") {
      escaped += "\\t";
    } else if (character === "\r") {
      escaped += "\\r";
    } else if (code < 0x20 || code === 0x7f) {
      escaped += "\\u" + ("0000" + code.toString(16)).slice(-4);
    } else {
      escaped += character;
    }
  }
  return escaped;
}
