// The setup page's portable part: the answers, the checks on them, and the
// answers file they become. goodall.surfaces.setup_page copies this file, unchanged,
// into the setup page it writes, ahead of the page's own script and after
// page_toml.js, whose tomlString and tomlMultilineString it uses.
//
// Why it is a file of its own: nothing here touches the page (no document,
// no window), so tests/surfaces/test_setup_page_script.py can run these same
// functions with the JavaScript that comes with macOS (osascript -l
// JavaScript) and hand the text answersFileText returns to goodall's own
// reader, without a browser.
//
// The page decides nothing goodall does not check again. Every check here
// mirrors one in goodall.setup.answers_file, only so a person sees a problem
// while still on the page; goodall reads the saved file with its own rules,
// and those are the ones that count. When a rule changes there, change it
// here too, and the tests say so if the two disagree on the samples.

// The newest answers file layout this page writes (docs/setup/answers-file.md).
var ANSWERS_SCHEMA_VERSION = 1;

// The same patterns goodall.core.eval_config and goodall.setup.secrets_manager use.
var NAME_PATTERN = /^[a-z0-9]+(-[a-z0-9]+)*$/;
var EMAIL_ADDRESS_PATTERN = /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+/;
var VARIABLE_NAME_PATTERN = /^[A-Za-z_][A-Za-z0-9_]*$/;
var REFERENCE_PART = "[A-Za-z0-9_.\\-](?:[A-Za-z0-9_.\\- ]*[A-Za-z0-9_.\\-])?";
var REFERENCE_PATTERN = new RegExp(
  "^op://" + REFERENCE_PART + "/" + REFERENCE_PART + "(?:/" + REFERENCE_PART + ")?/" + REFERENCE_PART + "$"
);

// The account names goodall creates, as goodall.setup.answers_file has them: a
// lowercase letter, then lowercase letters, digits and single hyphens.
var ACCOUNT_NAME_PATTERN = /^[a-z][a-z0-9]*(-[a-z0-9]+)*$/;

// The two answers to "Should goodall create the eval account?".
var CREATE_EVAL_ACCOUNT = "create";
var EVAL_ACCOUNT_ALREADY_MADE = "already_made";

// The starts of the key formats goodall recognizes (goodall.core.quoting). A
// rough copy on purpose: it only has to catch a key pasted into the wrong
// box before goodall's own, stricter check refuses the whole file.
var KEY_STARTS = [
  /(^|[^A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}/,
  /(^|[^A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{30,}/,
  /(^|[^A-Za-z0-9])github_pat_[A-Za-z0-9_]{22,}/,
  /(^|[^A-Za-z0-9])(AKIA|ASIA)[A-Z0-9]{16}/,
  /(^|[^A-Za-z0-9])xox[bpa]-[A-Za-z0-9-]{20,}/,
  /(^|[^A-Za-z0-9])AIza[A-Za-z0-9_-]{35}/,
  /(^|[^A-Za-z0-9])ops_[A-Za-z0-9+\/=_-]{50,}/,
  /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/,
  /(^|[^A-Za-z0-9])eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/
];

// The variable a 1Password service account token is read from. It can never
// be a reference, so goodall refuses it in the env file.
// What goodall.core.local_settings.REMOTE_MODEL_PATTERN accepts: it starts with a letter or digit, so
// Claude Code never reads it as a flag.
// What goodall.core.local_settings accepts as a time limit: 0 for none, else from 15 minutes to a day.
var SHORTEST_TIME_LIMIT_MINUTES = 15;
var LONGEST_TIME_LIMIT_MINUTES = 1440;
var WHOLE_NUMBER_PATTERN = /^[0-9]+$/;
var REMOTE_MODEL_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._\[\]-]{0,99}$/;

var SERVICE_ACCOUNT_TOKEN_VARIABLE = "OP_SERVICE_ACCOUNT_TOKEN";

// The page's working copy of the answers, made from the starting answers
// goodall wrote into the page. `edited` remembers which suggested values
// the person has typed over, so a suggestion stops following the name it
// was made from once the person has chosen their own.
function startingState(starting) {
  var answers = starting.answers;
  var references = [];
  for (var index = 0; index < answers.secret_references.length; index++) {
    var row = answers.secret_references[index];
    references.push({ name: row.name, reference: row.reference });
  }
  return {
    account_mode: answers.account_mode,
    eval: answers.eval,
    new_eval: {
      name: answers.new_eval.name,
      description: answers.new_eval.description,
      workstreams: answers.new_eval.workstreams.slice(),
      construct: answers.new_eval.construct,
      activitywatch: answers.new_eval.activitywatch
    },
    contributor: {
      id: answers.contributor.id,
      display_name: answers.contributor.display_name,
      main_workstream: answers.contributor.main_workstream
    },
    folders: {
      record_repo: answers.folders.record_repo,
      log_directory: answers.folders.log_directory
    },
    uses_api_keys: references.length > 0,
    secret_references: references,
    goodall_program: answers.goodall_program,
    // Use of a remote model provider (ADR 0038): off until the person turns it on and names the model.
    remote_model: { use: answers.remote_model.use === true, model: answers.remote_model.model || "" },
    // The work block time limit's length in minutes, as typed: "" leaves it out of the answers file,
    // which leaves local settings as they are (120 in mixed account mode, off in dedicated), and 0 turns it off.
    work_block: { time_limit_minutes: (answers.work_block && answers.work_block.time_limit_minutes) || "" },
    // Whether goodall creates the eval account: "" until the person
    // answers, then CREATE_EVAL_ACCOUNT or EVAL_ACCOUNT_ALREADY_MADE.
    eval_account: { choice: startingEvalAccountChoice(starting.account_kind), name: "" },
    // Which kind of account this page was opened from: "administrator", "standard" or "unknown".
    account_kind: starting.account_kind || "unknown",
    // This account's own short name, which a new account cannot have.
    this_account_name: starting.this_account_name || "",
    known_workstreams: starting.known_workstreams.slice(),
    // True for goodall settings: the existing eval's workstreams can be added to.
    settings_run: starting.settings_run === true,
    // The first screen of goodall onboard: "choose" until the person picks "new" (everything above) or
    // "history" (startingHistory below). goodall settings has no first screen.
    path: starting.settings_run === true || !starting.history ? "new" : "choose",
    history: startingHistory(starting.history),
    edited: {
      contributor_id: answers.contributor.id !== ""
    }
  };
}

// The eval account choice the page starts on: an administrator account
// cannot be the eval account's own account, so goodall creates one; a
// standard account is the one the person made. When goodall cannot tell, the
// person is asked (goodall-ayy.26).
function startingEvalAccountChoice(accountKind) {
  if (accountKind === "administrator") return CREATE_EVAL_ACCOUNT;
  if (accountKind === "standard") return EVAL_ACCOUNT_ALREADY_MADE;
  return "";
}

// A contributor id suggested from a display name: "Ada Lovelace" becomes
// "ada-lovelace".
function contributorIdFrom(displayName) {
  return displayName.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
}

// The folders suggested for a new eval, as docs/setup/answers-file.md shows them.
function suggestedFolders(evalName) {
  var name = evalName.trim() || "goodall-eval";
  return { record_repo: "~/evals/" + name + "-records", log_directory: "~/evals/" + name + "-logs.noindex" };
}

// The two folders the answers file will name. The page does not ask a
// person starting a new eval where they go (goodall-ayy.38): a folder the
// starting answers left blank takes its suggested place. For an eval that
// is already on this Mac, the folders are what the person typed.
function foldersToSave(state) {
  var folders = { record_repo: state.folders.record_repo.trim(), log_directory: state.folders.log_directory.trim() };
  if (state.eval !== "new") {
    return folders;
  }
  var suggested = suggestedFolders(state.new_eval.name);
  if (!folders.record_repo) folders.record_repo = suggested.record_repo;
  if (!folders.log_directory) folders.log_directory = suggested.log_directory;
  return folders;
}

// The page asks whether to create the eval account only on the path the
// administrator install takes: an eval account, for a new eval
// (docs/setup/answers-file.md, [eval_account]).
function asksAboutEvalAccount(state) {
  return !state.settings_run && state.account_mode === "dedicated" && state.eval === "new";
}

// True when the answers ask goodall to create the eval account. The rest of
// the answers are then about that account, which does not exist yet.
function createsEvalAccount(state) {
  return asksAboutEvalAccount(state) && state.eval_account.choice === CREATE_EVAL_ACCOUNT;
}

function isName(value) {
  return NAME_PATTERN.test(value);
}

function isFullPath(value) {
  return value.indexOf("/") === 0 || value.indexOf("~/") === 0;
}

function looksLikeAKey(value) {
  for (var index = 0; index < KEY_STARTS.length; index++) {
    if (KEY_STARTS[index].test(value)) {
      return true;
    }
  }
  return false;
}

function looksLikeAReference(value) {
  return value.toLowerCase().indexOf("op://") !== -1;
}

function isWellFormedReference(value) {
  return REFERENCE_PATTERN.test(value);
}

// The two folders as goodall will use them, for comparing: "~/" stays as
// written, because the page cannot know the home folder, and trailing
// slashes go.
function folderForComparing(folder) {
  return folder.trim().replace(/\/+$/, "");
}

function foldersOverlap(recordRepo, logDirectory) {
  var first = folderForComparing(recordRepo);
  var second = folderForComparing(logDirectory);
  return first === second || second.indexOf(first + "/") === 0 || first.indexOf(second + "/") === 0;
}

// Every problem with the answers, as { place: "what is wrong and what to
// do" }. An empty object means the page will let the person finish.
function problemsIn(state) {
  var problems = {};
  var isNewEval = state.eval === "new";

  if (isNewEval) {
    var newEval = state.new_eval;
    if (!newEval.name.trim()) {
      problems["new_eval.name"] = "Give the project a short name, such as river-survey.";
    } else if (!isName(newEval.name.trim())) {
      problems["new_eval.name"] = "Use lowercase letters, digits and hyphens only, such as river-survey.";
    }
    if (!newEval.description.trim()) {
      problems["new_eval.description"] = "Say in a sentence what the work is, such as: Mapping a river's water quality with a small team and AI agents.";
    } else if (EMAIL_ADDRESS_PATTERN.test(newEval.description)) {
      problems["new_eval.description"] = "Take the email address out: this sentence goes in a file that is made to be published.";
    }
    if (newEval.workstreams.length === 0) {
      problems["new_eval.workstreams"] = "Add at least one workstream.";
    } else {
      for (var index = 0; index < newEval.workstreams.length; index++) {
        var workstream = newEval.workstreams[index];
        if (!isName(workstream)) {
          problems["new_eval.workstreams"] = "Workstream names use lowercase letters, digits and hyphens only, such as go-to-market.";
        } else if (workstream === "unknown") {
          problems["new_eval.workstreams"] = "unknown cannot be a workstream: goodall keeps that word for itself.";
        }
      }
    }
    if (!newEval.construct.trim()) {
      problems["new_eval.construct"] = "Say what you want to learn. A sentence or two is enough to start.";
    }
  }

  if (!isNewEval && state.settings_run) {
    for (var knownIndex = 0; knownIndex < state.known_workstreams.length; knownIndex++) {
      var knownWorkstream = state.known_workstreams[knownIndex];
      if (!isName(knownWorkstream)) {
        problems["known_workstreams"] = "Workstream names use lowercase letters, digits and hyphens only, such as go-to-market.";
      } else if (knownWorkstream === "unknown") {
        problems["known_workstreams"] = "unknown cannot be a workstream: goodall keeps that word for itself.";
      }
    }
  }

  var contributor = state.contributor;
  if (isNewEval) {
    if (!contributor.display_name.trim()) {
      problems["contributor.display_name"] = "Enter the name that should appear beside your work. Not your email address.";
    } else if (EMAIL_ADDRESS_PATTERN.test(contributor.display_name)) {
      problems["contributor.display_name"] = "Use a name, not an email address: it goes in a file that is made to be published.";
    }
  }
  if (!contributor.id.trim()) {
    problems["contributor.id"] = isNewEval
      ? "Give yourself a short id, such as ada-lovelace."
      : "Enter your id as this project's list of contributors has it, such as ada-lovelace.";
  } else if (!isName(contributor.id.trim())) {
    problems["contributor.id"] = "Use lowercase letters, digits and hyphens only, such as ada-lovelace.";
  }
  if (state.remote_model.use) {
    var model = state.remote_model.model.trim();
    if (!model) {
      problems["remote_model.model"] = "Name the model Claude Code should use, such as sonnet.";
    } else if (!REMOTE_MODEL_PATTERN.test(model)) {
      problems["remote_model.model"] = "A model's name uses letters, digits, dots, dashes and underscores, such as sonnet, with no spaces.";
    }
  }
  var timeLimit = state.work_block.time_limit_minutes.trim();
  if (timeLimit) {
    var timeLimitMinutes = parseInt(timeLimit, 10);
    var timeLimitAllowed = WHOLE_NUMBER_PATTERN.test(timeLimit) &&
      (timeLimitMinutes === 0 || (timeLimitMinutes >= SHORTEST_TIME_LIMIT_MINUTES && timeLimitMinutes <= LONGEST_TIME_LIMIT_MINUTES));
    if (!timeLimitAllowed) {
      problems["work_block.time_limit_minutes"] = "Enter a whole number of minutes from " + SHORTEST_TIME_LIMIT_MINUTES + " to " + LONGEST_TIME_LIMIT_MINUTES + " (a day), 0 for no time limit, or leave it empty.";
    }
  }
  var workstreams = isNewEval ? state.new_eval.workstreams : state.known_workstreams;
  if (!contributor.main_workstream) {
    problems["contributor.main_workstream"] = "Choose your main workstream.";
  } else if (workstreams.length > 0 && workstreams.indexOf(contributor.main_workstream) === -1) {
    problems["contributor.main_workstream"] = "Choose one of the project's workstreams: " + workstreams.join(", ") + ".";
  } else if (!isName(contributor.main_workstream)) {
    problems["contributor.main_workstream"] = "Use lowercase letters, digits and hyphens only, such as research.";
  }

  var folders = foldersToSave(state);
  var folderNames = { record_repo: "the project's record", log_directory: "raw records" };
  var folderKeys = ["record_repo", "log_directory"];
  for (var folderIndex = 0; folderIndex < folderKeys.length; folderIndex++) {
    var key = folderKeys[folderIndex];
    var folder = folders[key].trim();
    if (!folder) {
      problems["folders." + key] = "Say which folder to use for " + folderNames[key] + ".";
    } else if (!isFullPath(folder)) {
      problems["folders." + key] = "Give the full folder path, starting with / or ~/.";
    }
  }
  if (folders.record_repo.trim() && folders.log_directory.trim() && foldersOverlap(folders.record_repo, folders.log_directory)) {
    problems["folders.log_directory"] = "Use two separate folders, neither inside the other: goodall keeps the project's record and the raw records apart.";
  }

  if (asksAboutEvalAccount(state)) {
    var evalAccount = state.eval_account;
    var accountName = evalAccount.name.trim();
    if (evalAccount.choice !== CREATE_EVAL_ACCOUNT && evalAccount.choice !== EVAL_ACCOUNT_ALREADY_MADE) {
      problems["eval_account.choice"] = "Say whether goodall should create the account for this project, or you already made it and are signed in to it.";
    } else if (evalAccount.choice === CREATE_EVAL_ACCOUNT && !accountName) {
      problems["eval_account.name"] = "Give the new account a short name, such as study-account.";
    } else if (evalAccount.choice === CREATE_EVAL_ACCOUNT && !ACCOUNT_NAME_PATTERN.test(accountName)) {
      problems["eval_account.name"] = "Use a lowercase letter, then lowercase letters, digits and single hyphens, not ending in a hyphen, such as study-account.";
    } else if (evalAccount.choice === CREATE_EVAL_ACCOUNT && accountName === state.this_account_name) {
      problems["eval_account.name"] = "That is the account you are in now. Give the new account a name of its own.";
    }
  }
  if (createsEvalAccount(state)) {
    // The answers are used at the new account's first sign-in, where ~/
    // means that account's home folder.
    for (var homeIndex = 0; homeIndex < folderKeys.length; homeIndex++) {
      var homeKey = folderKeys[homeIndex];
      var homeFolder = folders[homeKey].trim();
      if (homeFolder && isFullPath(homeFolder) && homeFolder.indexOf("~/") !== 0) {
        problems["folders." + homeKey] = "Write it starting with ~/: this folder goes in the new account's home folder, which is what ~/ means there.";
      }
    }
  }

  if (state.uses_api_keys) {
    for (var rowIndex = 0; rowIndex < state.secret_references.length; rowIndex++) {
      var row = state.secret_references[rowIndex];
      var place = "secret_references." + rowIndex;
      var reference = row.reference.trim();
      if (!VARIABLE_NAME_PATTERN.test(row.name)) {
        problems[place] = "The variable's name uses letters, digits and underscores only, such as ANTHROPIC_API_KEY_RESEARCH.";
      } else if (row.name === SERVICE_ACCOUNT_TOKEN_VARIABLE) {
        problems[place] = "A 1Password service account token can never be a reference. Leave this one out.";
      } else if (reference && looksLikeAKey(reference)) {
        problems[place] = "This looks like the key itself. Paste its reference (op://vault/item/field) instead, and replace the key with whoever issued it, since it has now been copied.";
      } else if (reference && !isWellFormedReference(reference)) {
        problems[place] = "This is not a 1Password reference. Paste the reference, op://vault/item/field, never the key itself.";
      }
    }
  }

  // A key or a reference in any other box would land in a file that is not
  // the env file, so it is refused wherever it is.
  var texts = textsToSearch(state);
  for (var textIndex = 0; textIndex < texts.length; textIndex++) {
    var text = texts[textIndex];
    if (looksLikeAKey(text.value)) {
      problems[text.place] = "This looks like a key. Keys never go in this box.";
    } else if (looksLikeAReference(text.value)) {
      problems[text.place] = "A secret reference does not belong in this box.";
    }
  }
  return problems;
}

// Every box a person types into, other than the secret references.
function textsToSearch(state) {
  var texts = [
    { place: "contributor.id", value: state.contributor.id },
    { place: "folders.record_repo", value: foldersToSave(state).record_repo },
    { place: "folders.log_directory", value: foldersToSave(state).log_directory }
  ];
  if (state.eval === "new") {
    texts.push({ place: "new_eval.name", value: state.new_eval.name });
    texts.push({ place: "new_eval.description", value: state.new_eval.description });
    texts.push({ place: "new_eval.construct", value: state.new_eval.construct });
    texts.push({ place: "contributor.display_name", value: state.contributor.display_name });
  }
  return texts;
}

// A TOML key: bare when it can be, quoted otherwise, so the file always
// parses and goodall can name what is wrong with it.
function tomlKey(name) {
  return VARIABLE_NAME_PATTERN.test(name) ? name : tomlString(name);
}

// The secret references the answers file will hold: rows with a reference
// typed in, when the person said some work blocks use API keys.
function referencesToSave(state) {
  var rows = [];
  if (!state.uses_api_keys) {
    return rows;
  }
  for (var index = 0; index < state.secret_references.length; index++) {
    var row = state.secret_references[index];
    if (row.reference.trim()) {
      rows.push({ name: row.name, reference: row.reference.trim() });
    }
  }
  return rows;
}

// The answers file the page saves: exactly the format docs/setup/answers-file.md
// documents, with the page's one-time code in it.
function answersFileText(state, oneTimeCode) {
  var isNewEval = state.eval === "new";
  var lines = [];
  lines.push("# A goodall answers file, saved by the setup page.");
  lines.push("# It holds no secrets: only references into your secrets manager.");
  lines.push("# To set up from it again without the page: goodall onboard --answers <this file>");
  lines.push("schema_version = " + ANSWERS_SCHEMA_VERSION);
  lines.push("one_time_code = " + tomlString(oneTimeCode));
  lines.push("account_mode = " + tomlString(state.account_mode));
  lines.push("eval = " + tomlString(state.eval));

  if (isNewEval) {
    var newEval = state.new_eval;
    var workstreams = [];
    for (var index = 0; index < newEval.workstreams.length; index++) {
      workstreams.push(tomlString(newEval.workstreams[index]));
    }
    lines.push("");
    lines.push("[new_eval]");
    lines.push("name = " + tomlString(newEval.name.trim()));
    lines.push("description = " + tomlString(newEval.description.trim()));
    lines.push("workstreams = [" + workstreams.join(", ") + "]");
    // ActivityWatch records the whole account all the time, so mixed
    // account mode leaves it out (ADR 0021).
    lines.push("activitywatch = " + (newEval.activitywatch && state.account_mode === "dedicated" ? "true" : "false"));
    if (newEval.construct.trim()) {
      lines.push("construct = " + tomlMultilineString(newEval.construct.trim() + "\n"));
    }
  }

  if (!isNewEval && state.settings_run) {
    // The eval's whole list; goodall adds the names the eval config lacks and never removes one.
    var knownWorkstreams = [];
    for (var knownIndex = 0; knownIndex < state.known_workstreams.length; knownIndex++) {
      knownWorkstreams.push(tomlString(state.known_workstreams[knownIndex]));
    }
    lines.push("");
    lines.push("[existing_eval]");
    lines.push("workstreams = [" + knownWorkstreams.join(", ") + "]");
    // Goodall runs goodall activitywatch add or remove when this differs from the eval config. A
    // mixed account records nothing with ActivityWatch (ADR 0021), so it saves no choice.
    if (state.account_mode === "dedicated") {
      lines.push("activitywatch = " + (state.new_eval.activitywatch ? "true" : "false"));
    }
  }

  lines.push("");
  lines.push("[contributor]");
  lines.push("id = " + tomlString(state.contributor.id.trim()));
  if (isNewEval) {
    lines.push("display_name = " + tomlString(state.contributor.display_name.trim()));
  }
  lines.push("main_workstream = " + tomlString(state.contributor.main_workstream));

  lines.push("");
  lines.push("[folders]");
  var folders = foldersToSave(state);
  lines.push("record_repo = " + tomlString(folders.record_repo));
  lines.push("log_directory = " + tomlString(folders.log_directory));

  var references = referencesToSave(state);
  if (references.length > 0) {
    lines.push("");
    lines.push("[secrets]");
    lines.push('manager = "1password"');
    lines.push("");
    lines.push("[secrets.references]");
    for (var referenceIndex = 0; referenceIndex < references.length; referenceIndex++) {
      var row = references[referenceIndex];
      lines.push(tomlKey(row.name) + " = " + tomlString(row.reference));
    }
  }

  // The goodall this account's hooks run is not the eval account's: left
  // out, the eval account's hooks run the goodall installed for every
  // account (docs/setup/administrator-install.md).
  if (state.goodall_program && !createsEvalAccount(state)) {
    lines.push("");
    lines.push("[claude_code]");
    lines.push("goodall_program = " + tomlString(state.goodall_program));
  }

  // Always said, so turning it off removes the setting and leaving it as it was changes nothing.
  lines.push("");
  lines.push("[remote_model]");
  if (state.remote_model.use) {
    lines.push("use = true");
    lines.push("model = " + tomlString(state.remote_model.model.trim()));
  } else {
    lines.push("use = false");
  }

  // Said only when the person typed a length, so leaving it empty changes nothing.
  var timeLimitText = state.work_block.time_limit_minutes.trim();
  if (timeLimitText) {
    lines.push("");
    lines.push("[work_block]");
    lines.push("time_limit_minutes = " + parseInt(timeLimitText, 10));
  }

  if (createsEvalAccount(state)) {
    lines.push("");
    lines.push("[eval_account]");
    lines.push("create = true");
    lines.push("name = " + tomlString(state.eval_account.name.trim()));
  }
  return lines.join("\n") + "\n";
}

// ---------------------------------------------------------------------------
// The history path: sharing the agent history already on this Mac. It asks
// little, and nothing about an eval or a separate account. goodall.surfaces.
// history_share reads the file this makes (docs/setup/answers-file.md).
// ---------------------------------------------------------------------------

var HISTORY_STARTING_POINT = "history";
var SHARING_LEVELS = ["metadata", "redacted"];
var CAN_BE_UNDONE_CHOICES = ["yes", "no", "unknown"];
var RECOVERED_CHOICES = ["yes", "no", "partly", "unknown"];
var DAY_PATTERN = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;

// What the history path starts with: each folder goodall found, ticked
// unless it is the sessions goodall could not place, and the earliest day.
function startingHistory(found) {
  var folders = [];
  var firstDay = "";
  var groups = (found && found.groups) || [];
  for (var index = 0; index < groups.length; index++) {
    var group = groups[index];
    folders.push({
      folder: group.folder,
      found: group.found,
      unplaced: group.folder === null,
      ticked: group.folder !== null
    });
    if (group.first_day && (firstDay === "" || group.first_day < firstDay)) {
      firstDay = group.first_day;
    }
  }
  return {
    since: firstDay,
    folders: folders,
    sharing_level: "metadata",
    statement: "",
    discovered_on: "",
    environment: "",
    lost: "",
    can_be_undone: "unknown",
    recovered: "unknown"
  };
}

function isRealDay(value) {
  if (!DAY_PATTERN.test(value)) {
    return false;
  }
  var parsed = new Date(value + "T00:00:00Z");
  return !isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}

// What is wrong with the history answers, by place; empty when nothing is.
function historyProblemsIn(history) {
  var problems = {};
  if (!isRealDay(history.since.trim())) {
    problems["history.since"] = "Give the first day as a date, such as 2026-11-23.";
  }
  var tickedCount = 0;
  var unticked = false;
  var unplacedTicked = false;
  for (var index = 0; index < history.folders.length; index++) {
    var row = history.folders[index];
    if (row.ticked && !row.unplaced) {
      tickedCount += 1;
    }
    if (!row.ticked && !row.unplaced) {
      unticked = true;
    }
    if (row.ticked && row.unplaced) {
      unplacedTicked = true;
    }
  }
  if (tickedCount === 0) {
    problems["history.folders"] = "Tick at least one folder, or there is no history to share.";
  } else if (unplacedTicked && unticked) {
    problems["history.folders"] = "Goodall cannot yet leave a folder out and keep the sessions it could not place. Tick every folder, or untick that group.";
  }
  if (SHARING_LEVELS.indexOf(history.sharing_level) === -1) {
    problems["history.sharing_level"] = "Choose how much to share.";
  }
  if (history.statement.trim() === "") {
    problems["history.statement"] = "Say in a sentence or two what happened.";
  }
  if (history.discovered_on.trim() !== "" && !isRealDay(history.discovered_on.trim())) {
    problems["history.discovered_on"] = "Give the day as a date, such as 2026-12-03, or leave it empty.";
  }
  if (CAN_BE_UNDONE_CHOICES.indexOf(history.can_be_undone) === -1) {
    problems["history.can_be_undone"] = "Choose yes, no or unknown.";
  }
  if (RECOVERED_CHOICES.indexOf(history.recovered) === -1) {
    problems["history.recovered"] = "Choose yes, no, partly or unknown.";
  }
  var texts = ["statement", "environment", "lost"];
  for (var textIndex = 0; textIndex < texts.length; textIndex++) {
    var place = texts[textIndex];
    if (looksLikeAKey(history[place]) || looksLikeAReference(history[place])) {
      problems["history." + place] = "This looks like a key or a secret reference. Goodall keeps those out of what you share, so take it out.";
    }
  }
  return problems;
}

// The answers file the history path saves, in the format docs/setup/answers-file.md describes.
function historyAnswersFileText(history, oneTimeCode) {
  var lines = [];
  lines.push("# A goodall answers file for sharing history, saved by the setup page.");
  lines.push("# It holds what you typed about the incident, and no secrets.");
  lines.push("schema_version = " + ANSWERS_SCHEMA_VERSION);
  lines.push("one_time_code = " + tomlString(oneTimeCode));
  lines.push("starting_point = " + tomlString(HISTORY_STARTING_POINT));
  lines.push("since = " + history.since.trim());
  lines.push("sharing_level = " + tomlString(history.sharing_level));
  var included = [];
  var unplacedIncluded = false;
  for (var index = 0; index < history.folders.length; index++) {
    var row = history.folders[index];
    if (row.ticked && row.unplaced) {
      unplacedIncluded = true;
    } else if (row.ticked) {
      included.push(tomlString(row.folder));
    }
  }
  lines.push("");
  lines.push("[folders]");
  lines.push("include = [" + included.join(", ") + "]");
  lines.push("include_unplaced = " + (unplacedIncluded ? "true" : "false"));
  lines.push("");
  lines.push("[incident]");
  lines.push("statement = " + tomlString(history.statement.trim()));
  if (history.discovered_on.trim()) {
    lines.push("discovered_on = " + history.discovered_on.trim());
  }
  if (history.environment.trim()) {
    lines.push("environment = " + tomlString(history.environment.trim()));
  }
  if (history.lost.trim()) {
    lines.push("lost = " + tomlString(history.lost.trim()));
  }
  lines.push("can_be_undone = " + tomlString(history.can_be_undone));
  lines.push("recovered = " + tomlString(history.recovered));
  return lines.join("\n") + "\n";
}
