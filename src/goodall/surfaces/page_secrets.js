// What looks like a secret, for the forms that save a person's own prose: the
// note form (note_form_note.js) and the mistake form (mistake_form_mistake.js).
// goodall.surfaces.note_form and goodall.surfaces.mistake_form copy this file,
// unchanged, into the form they write, ahead of the form's portable part.
//
// It mirrors goodall.core.quoting.KEY_FORMATS, which goodall uses to
// keep secrets out of every record, only so a person sees the problem while
// still on the form. Goodall's own check is the one that counts. When a
// pattern changes there, change it here too: tests/surfaces/test_note_form_script.py
// and tests/surfaces/test_mistake_form_script.py say so if the two disagree
// on their samples.

var SECRET_PATTERNS = [
  /sk-[A-Za-z0-9_-]{20,}/,
  /(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}/,
  /github_pat_[A-Za-z0-9_]{20,}/,
  /AKIA[0-9A-Z]{16}/,
  /xox[abprs]-[A-Za-z0-9-]{10,}/,
  /AIza[A-Za-z0-9_-]{35}/,
  /ops_[A-Za-z0-9+\/=_-]{50,}/,
  /eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/,
  /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/
];

function looksLikeASecret(text) {
  for (var index = 0; index < SECRET_PATTERNS.length; index++) {
    if (SECRET_PATTERNS[index].test(text)) {
      return true;
    }
  }
  return false;
}
