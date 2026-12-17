// The menu bar icon's model: what the icon and its menu show, decided in one place (ADR 0025).
//
// The helper is two files. This one decides; main.swift draws. Everything here is plain
// Swift with no AppKit (Apple's library for windows and menus), so it can run without a
// screen: tests/surfaces/menu_bar_icon_driver/main.swift feeds it events and prints the menu it
// would draw, and tests/surfaces/test_menu_bar_icon_model.py checks that output. main.swift does no
// more than pass the same events in, draw `rows` and `look`, and run goodall.
//
// "Decides" is still narrow (ADR 0024). goodall decides what can be done and says so in
// `goodall icon-state --json`: the status line, which items are enabled, the workstreams
// and which is the main one. This file turns that answer, and what the person has just
// done, into rows of a menu: which line comes first while a command runs, when a failure
// is shown and when its mark clears, what Quit goodall has to do first, and when to ask
// macOS for permission to show notifications.
//
// The model changes only through four events, each a function below:
//   stateAnswered     goodall answered `icon-state --json`; says whether to ask for permission
//   commandStarted    the person chose an item that runs a goodall command
//   commandFinished   that command ended, with this exit code
//   menuOpened        the person opened the menu
//
// Most commands hold the menu: every item is gray until the command ends, so a second
// click cannot start a second command. Settings…, Add note…, Mark mistake… and Activity…
// do not. Each opens one of goodall's pages in the browser (the setup page, the note form,
// the mistake form, the activity page). The first three then wait, up to an hour, for the
// person to press the page's button (ADR 0030); a menu held all that time would leave no way
// to stop recording. The activity page waits for the export it leads to, but goodall can take a few
// seconds to build it. So each waits on its own (a command with a `waitingLine`), the rest
// of the menu stays usable, a gray line says the page is open (or opening), and only that
// item is gray until its command ends, so a second click opens no second page. They can wait
// at once: a mistake may be marked while a note form or the settings page is open. Add note…
// and Mark mistake… are the exception to "gray until its command ends": a person who closed
// the form unsaved chooses the item again, and goodall opens a new form and ends the old wait.
//
// A few Swift words, for reading on:
//   let / var        a name whose value cannot / can change
//   String?          a String that may be missing ("nil"); `if let x = maybe` unwraps it
//   struct           a record of named values
//   mutating func    a function that changes the struct it belongs to
//   enum             a value that is exactly one of a few named cases

import Foundation

// ---------------------------------------------------------------------------------------
// Every goodall command the helper runs. Nothing else in the helper names one.
// tests/surfaces/test_menu_bar_icon_helper.py reads the "goodall-command:" notes and checks each
// is a command goodall has.
// ---------------------------------------------------------------------------------------

let askStateArguments = ["icon-state", "--json"]  // goodall-command: icon-state
let pauseArguments = ["pause"]  // goodall-command: pause
let stopArguments = ["stop"]  // goodall-command: stop
let settingsArguments = ["settings"]  // goodall-command: settings
let addNoteArguments = ["annotate", "--page"]  // goodall-command: annotate
let markMistakeArguments = ["mistake", "mark", "--page"]  // goodall-command: mistake
let workBlocksArguments = ["activity"]  // goodall-command: activity
let checkTimeLimitArguments = ["check-time-limit"]  // goodall-command: check-time-limit
// Update goodall… runs one of these two (goodall-oxkk.6): goodall says which in `update.install`.
let updateArguments = ["update"]  // goodall-command: update
let updatePageArguments = ["update", "--page"]
let keepRecordingArguments = ["keep-recording", "--json"]  // goodall-command: keep-recording
// Same command as above, with the choice to go on until the person stops (not listed again as a command).
let keepRecordingUntilStoppedArguments = ["keep-recording", "--until-stopped", "--json"]

// The name of the Keep recording button on goodall's time limit warning. goodall names it
// when it asks for the notification (src/goodall/surfaces/notifications.py).
let keepRecordingButtonName = "keep-recording"
let keepRecordingTitle = "Keep recording"
// The second choice under Keep recording: no time limit for this work block, by the person's choice.
let keepRecordingUntilStoppedTitle = "Until I stop"

func recordArguments(workstream: String) -> [String] {
    return ["start", "--workstream", workstream]  // goodall-command: start
}

// The gray first line of the menu while each command runs. Each says what that command is
// doing; none says "work", because in goodall that word means a work block.
let recordBusyLine = "Preparing to record…"
let pauseBusyLine = "Pausing…"
let stopBusyLine = "Stopping…"
let settingsBusyLine = "Opening settings…"
let addNoteBusyLine = "Opening the note form…"
let markMistakeBusyLine = "Opening the mistake form…"
let workBlocksBusyLine = "Opening your activity page…"
let keepRecordingBusyLine = "Keeping recording…"
let updateBusyLine = "Updating goodall…"
let updatePageBusyLine = "Opening the update page…"

// The gray lines under the status line while a page waits for the person.
let settingsWaitingLine = "Settings… is open in your browser."
let noteFormWaitingLine = "A note form is open in your browser."
let mistakeFormWaitingLine = "A mistake form is open in your browser."
// Activity… stays open while the page can still save an edit of a marked mistake: goodall writes
// the page, opens it, and listens for what it saves, up to an hour, as the forms do.
let workBlocksWaitingLine = "Your activity page is open in your browser."

// The titles of the items that are not one per workstream.
let recordTitle = "Record work block"
let pauseTitle = "Pause"
let stopTitle = "Stop recording"
let addNoteTitle = "Add note…"
let markMistakeTitle = "Mark mistake…"
let workBlocksTitle = "Activity…"
let settingsTitle = "Settings…"
let quitTitle = "Quit goodall"

// ---------------------------------------------------------------------------------------
// The document `goodall icon-state --json` prints (docs/surfaces/menu-bar-icon.md describes it).
// Only the keys the helper draws are listed. `Decodable` lets Swift fill these in from
// JSON; a key written `status_line` in the JSON arrives here as `statusLine`.
// ---------------------------------------------------------------------------------------

struct IconState: Decodable {
    let state: String  // "recording", "paused" or "not_recording"
    let statusLine: String
    let workBlock: WorkBlock?
    let workstreams: [Workstream]
    let enabled: EnabledItems
    let setup: Setup
    let watchFolder: String?
    let askNotificationPermission: Bool
    // Added with the time limit (goodall-ec0k); absent in an older goodall's answer.
    let timeLimit: TimeLimit?
    // goodall's words while the hooks-off file turns its hooks off (goodall-wpiq), shown under
    // the status line; nil when the hooks are on, and absent in an older goodall's answer.
    let hooksOffLine: String?
    // A newer goodall exists (goodall-oxkk.6): nil when none does, and absent in an older goodall's answer.
    let update: UpdateOffer?
}

// The menu's update item, as goodall words it. `install` is "home_folder" (the item runs goodall update)
// or "every_account" (it opens a page for the administrator, who alone can update that install).
struct UpdateOffer: Decodable {
    let newestVersion: String
    let install: String
    let label: String
}

// When the work block that is recording stops, and whether that is inside the warning window.
struct TimeLimit: Decodable {
    let stopsAt: String
    let near: Bool
    // The words for the first Keep recording choice, written by goodall: "For another 2 h, until 15:47".
    let keepForLabel: String
}

struct WorkBlock: Decodable {
    let startedAt: String  // for example 2026-11-16T09:30:00Z
}

// goodall also says which workstream is the main one; the menu does not show it.
struct Workstream: Decodable {
    let name: String
}

struct EnabledItems: Decodable {
    let recordWorkBlock: Bool
    let pause: Bool
    let stopRecording: Bool
    let addNote: Bool
    let markMistake: Bool
    let workBlocks: Bool
    // Keep recording is in the menu only when goodall says so (a time limit applies).
    let keepRecording: Bool?
    // Whether the update item can be chosen now; absent in an older goodall's answer.
    let update: Bool?
}

struct Setup: Decodable {
    let usable: Bool
    let reason: String?
}

// Read what `goodall icon-state --json` printed. goodall prints the document whether its
// exit code is 0 or 1, so only the document is looked at. Anything unreadable becomes nil.
func readIconState(_ output: String) -> IconState? {
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    return try? decoder.decode(IconState.self, from: output.data(using: .utf8) ?? Data())
}

// ---------------------------------------------------------------------------------------
// What the model hands to main.swift to draw
// ---------------------------------------------------------------------------------------

// One goodall command a menu item runs.
struct MenuCommand {
    let arguments: [String]
    // The menu's first line while it runs.
    let busyLine: String
    // The item a failure line names: "Record work block" for a workstream, since the
    // workstreams sit inside it.
    let itemTitle: String
    // For a command that waits for the person on a page (Settings…, Add note…, Mark
    // mistake…): the gray line shown while it waits. nil for a command that holds the menu.
    var waitingLine: String? = nil

    // False for a command that waits for the person: the menu goes on working while it
    // runs, and main.swift runs it apart from the commands that hold the menu.
    var holdsTheMenu: Bool {
        return waitingLine == nil
    }
}

// A command that waits for the person, and how many failures there had been when it began.
struct WaitingCommand {
    let command: MenuCommand
    let failureCountWhenStarted: Int
}

// One row of the menu. A row is a gray line, a separator, an item that runs a command, an
// item that opens a submenu, or Quit goodall.
struct MenuRow {
    let title: String
    let enabled: Bool
    var isSeparator = false
    var command: MenuCommand? = nil
    var submenu: [MenuRow]? = nil
    var isQuit = false
}

// The three looks of the binoculars.
enum IconLook: String {
    case notRecording = "not_recording"  // an outline with empty lenses
    case recording  // orange, with a dot in each lens
    case paused  // an outline with a bar in each lens
}

// What choosing Quit goodall has to do.
enum QuitAction {
    case leaveNow
    // Stop recording first, and leave only if that worked: otherwise goodall would go on
    // recording with nothing on screen to say so.
    case stopThenLeave(MenuCommand)
}

// ---------------------------------------------------------------------------------------
// The model
// ---------------------------------------------------------------------------------------

struct MenuModel {
    // Whether the helper was told where goodall is (GOODALL_COMMAND).
    let goodallIsKnown: Bool

    // The log file's path as a person would write it, for the failure line.
    let logPathForPeople: String

    // What goodall last said. nil until the first answer, or when the answer was unreadable.
    var iconState: IconState? = nil

    // The menu command running now. It is set when the command is chosen and cleared only
    // when goodall next answers after the command has finished: cleared any earlier, the
    // menu would show, for a moment, the state from before the command.
    var runningCommand: MenuCommand? = nil
    var runningCommandHasFinished = false

    // The commands that wait for the person (Settings…, Add note…, Mark mistake…), in the
    // order they started. They do not hold the menu, and each leaves this list as soon as it
    // finishes.
    var waitingCommands: [WaitingCommand] = []

    // The two gray lines shown after a failed command; empty when the last one worked.
    var failureLines: [String] = []

    // True from a failed command until the person next opens the menu: draws the "!".
    var failureNotSeenYet = false

    // How many commands have failed in this run, and how many had when each running command
    // started. A command that works clears only failures from before it started: with two
    // running at once, Pause working must not hide that Settings… failed meanwhile.
    var failureCount = 0
    var failureCountWhenRunningStarted = 0

    // Whether the minute poll should run goodall check-time-limit now. goodall fails that
    // command every minute when goodall is not set up here, so it waits for an answer
    // saying setup is usable.
    var shouldCheckTimeLimit: Bool {
        return iconState?.setup.usable == true
    }

    // The command the Keep recording button on the time limit warning runs. It does not
    // wait for the person, so it holds the menu while it runs, like Pause.
    var keepRecordingCommand: MenuCommand {
        return MenuCommand(
            arguments: keepRecordingArguments, busyLine: keepRecordingBusyLine, itemTitle: keepRecordingTitle)
    }

    // The menu's Keep recording submenu: the first choice is the same command as the
    // notification's button; the second removes the time limit for this work block.
    var keepRecordingMenuItemShown: Bool {
        return iconState?.enabled.keepRecording == true && iconState?.timeLimit != nil
    }

    var keepRecordingUntilStoppedCommand: MenuCommand {
        return MenuCommand(
            arguments: keepRecordingUntilStoppedArguments, busyLine: keepRecordingBusyLine,
            itemTitle: keepRecordingTitle)
    }

    // The mark beside the icon inside the warning window: a stop is coming.
    var showsTimeLimitMark: Bool {
        return iconState?.timeLimit?.near == true
    }

    // Whether this run of the helper has asked macOS for permission to show notifications.
    var notificationPermissionAsked = false

    init(goodallIsKnown: Bool, logPathForPeople: String) {
        self.goodallIsKnown = goodallIsKnown
        self.logPathForPeople = logPathForPeople
    }

    // -----------------------------------------------------------------------------------
    // The four events
    // -----------------------------------------------------------------------------------

    // Returns true when main.swift should ask macOS, now, for permission to show
    // notifications. goodall says when that may be (`ask_notification_permission`, true
    // once goodall is set up); the model asks only the first time it hears so in this run.
    // macOS itself shows its question only once ever, and a question dismissed counts as
    // "no", which is why goodall waits until setup has told the person it is coming.
    mutating func stateAnswered(output: String) -> Bool {
        iconState = readIconState(output)
        if runningCommandHasFinished {
            runningCommand = nil
            runningCommandHasFinished = false
        }
        if iconState?.askNotificationPermission == true && !notificationPermissionAsked {
            notificationPermissionAsked = true
            return true
        }
        return false
    }

    mutating func commandStarted(_ command: MenuCommand) {
        if !command.holdsTheMenu {
            waitingCommands.append(WaitingCommand(command: command, failureCountWhenStarted: failureCount))
            return
        }
        runningCommand = command
        runningCommandHasFinished = false
        failureCountWhenRunningStarted = failureCount
    }

    // `command` is the one that ended. Several can be running: Settings…, Add note… and
    // Mark mistake…, each waiting for the person, and one that holds the menu.
    mutating func commandFinished(_ command: MenuCommand, exitCode: Int32) {
        let failureCountWhenStarted: Int
        if !command.holdsTheMenu {
            guard let index = waitingCommands.firstIndex(where: { $0.command.arguments == command.arguments })
            else { return }
            failureCountWhenStarted = waitingCommands[index].failureCountWhenStarted
            waitingCommands.remove(at: index)
        } else {
            guard runningCommand != nil else { return }
            runningCommandHasFinished = true
            failureCountWhenStarted = failureCountWhenRunningStarted
        }
        if exitCode != 0 {
            failureCount += 1
            failureLines = ["\"\(command.itemTitle)\" did not work.", "Details are in \(logPathForPeople)"]
            failureNotSeenYet = true
        } else if failureCount == failureCountWhenStarted {
            failureLines = []
            failureNotSeenYet = false
        }
    }

    // Whether the command with these arguments is waiting for the person now.
    func isWaiting(_ arguments: [String]) -> Bool {
        return waitingCommands.contains(where: { $0.command.arguments == arguments })
    }

    // The person is now looking at the failure lines, so the "!" has done its job.
    mutating func menuOpened() {
        failureNotSeenYet = false
    }

    // -----------------------------------------------------------------------------------
    // What to draw
    // -----------------------------------------------------------------------------------

    var look: IconLook {
        if iconState?.state == "recording" {
            return .recording
        }
        if iconState?.state == "paused" {
            return .paused
        }
        return .notRecording
    }

    // Read aloud by VoiceOver, and the tool tip until goodall has answered.
    var lookDescription: String {
        switch look {
        case .recording: return "goodall: recording"
        case .paused: return "goodall: paused"
        case .notRecording: return "goodall: not recording"
        }
    }

    var toolTip: String {
        return iconState?.statusLine ?? lookDescription
    }

    // The "!" beside the binoculars.
    var showsFailureMark: Bool {
        return failureNotSeenYet
    }

    var rows: [MenuRow] {
        let canRunCommands = goodallIsKnown && runningCommand == nil

        // The status line, then any lines explaining a problem. All gray: they do nothing.
        var grayLines: [String] = []
        if !goodallIsKnown {
            grayLines.append("This icon was not told where goodall is.")
            // Sign-in starts the icon from the LaunchAgent, which does say where goodall is.
            // A dedicated account has no shell profile, so Terminal comes second.
            grayLines.append("Choose Quit goodall, then sign out and in again.")
            grayLines.append("If that does not help, run goodall start in Terminal.")
        } else if let runningCommand = runningCommand {
            grayLines.append(runningCommand.busyLine)
        } else if let iconState = iconState {
            grayLines.append(iconState.statusLine)
            if let reason = iconState.setup.reason {
                grayLines.append(reason)
            }
            if let hooksOffLine = iconState.hooksOffLine {
                grayLines.append(hooksOffLine)
            }
        } else {
            grayLines.append("goodall did not answer.")
            grayLines.append("Run goodall status in Terminal to see why.")
        }
        if goodallIsKnown && runningCommand == nil {
            for waiting in waitingCommands {
                // Two forms of one kind can wait at once (see the note above the note form's item).
                if let waitingLine = waiting.command.waitingLine, !grayLines.contains(waitingLine) {
                    grayLines.append(waitingLine)
                }
            }
        }

        var rows: [MenuRow] = []
        for line in grayLines + failureLines {
            rows.append(MenuRow(title: line, enabled: false))
        }
        rows.append(MenuRow(title: "", enabled: false, isSeparator: true))

        // "Record work block", with one item per workstream. goodall lists the main one first;
        // it is not marked, because a mark invites people to change which one is main, and
        // that matters little to them.
        var workstreamRows: [MenuRow] = []
        for workstream in iconState?.workstreams ?? [] {
            let title = workstream.name
            let command = MenuCommand(
                arguments: recordArguments(workstream: workstream.name), busyLine: recordBusyLine,
                itemTitle: recordTitle)
            workstreamRows.append(MenuRow(title: title, enabled: canRunCommands, command: command))
        }
        let recordEnabled =
            canRunCommands && (iconState?.enabled.recordWorkBlock ?? false) && !workstreamRows.isEmpty
        rows.append(MenuRow(title: recordTitle, enabled: recordEnabled, submenu: workstreamRows))

        let pause = MenuCommand(arguments: pauseArguments, busyLine: pauseBusyLine, itemTitle: pauseTitle)
        rows.append(
            MenuRow(title: pauseTitle, enabled: canRunCommands && (iconState?.enabled.pause ?? false), command: pause))

        let stop = MenuCommand(arguments: stopArguments, busyLine: stopBusyLine, itemTitle: stopTitle)
        rows.append(
            MenuRow(
                title: stopTitle, enabled: canRunCommands && (iconState?.enabled.stopRecording ?? false), command: stop))

        // Keep recording: add the time limit again, or go on until the person stops. goodall
        // offers it while a time limit applies to the work block that is recording, so a person
        // whose notifications are off can still extend.
        if keepRecordingMenuItemShown, let timeLimit = iconState?.timeLimit {
            let keepForRow = MenuRow(
                title: timeLimit.keepForLabel, enabled: canRunCommands, command: keepRecordingCommand)
            let untilStoppedRow = MenuRow(
                title: keepRecordingUntilStoppedTitle, enabled: canRunCommands,
                command: keepRecordingUntilStoppedCommand)
            rows.append(
                MenuRow(title: keepRecordingTitle, enabled: canRunCommands, submenu: [keepForRow, untilStoppedRow]))
        }

        // Add note… and Mark mistake… stay enabled while their form waits. A form is a file with
        // no server, so goodall cannot tell the person closed it without saving; choosing the item
        // again opens a new form, and the command behind the earlier one ends by itself
        // (goodall.surfaces.pages.NewerFormOpened). The icon holds no logic of its own for this.
        //
        // goodall enables Add note… whenever it is set up here, recording or not: a note may be
        // about a moment outside any work block.
        let addNote = MenuCommand(
            arguments: addNoteArguments, busyLine: addNoteBusyLine, itemTitle: addNoteTitle,
            waitingLine: noteFormWaitingLine)
        let addNoteEnabled =
            canRunCommands && (iconState?.enabled.addNote ?? false)
        rows.append(MenuRow(title: addNoteTitle, enabled: addNoteEnabled, command: addNote))

        // goodall enables Mark mistake… under the same rule: a mistake may be marked during a work
        // block, which it then names, or outside one. The mistake is marked at the moment it is
        // chosen; the form asks only for the person's words.
        let markMistake = MenuCommand(
            arguments: markMistakeArguments, busyLine: markMistakeBusyLine, itemTitle: markMistakeTitle,
            waitingLine: mistakeFormWaitingLine)
        let markMistakeEnabled =
            canRunCommands && (iconState?.enabled.markMistake ?? false)
        rows.append(MenuRow(title: markMistakeTitle, enabled: markMistakeEnabled, command: markMistake))

        // Activity… opens goodall's page of work blocks that have ended, whatever is recording
        // now. Like Settings… it does not hold the menu, so recording can still be stopped while
        // goodall builds the page, and it is gray meanwhile so a second click opens no second page.
        // Unlike the three above it ends by itself once the page is open: the person has nothing to
        // press, so its gray line is shown only while goodall is working.
        let workBlocks = MenuCommand(
            arguments: workBlocksArguments, busyLine: workBlocksBusyLine, itemTitle: workBlocksTitle,
            waitingLine: workBlocksWaitingLine)
        let workBlocksEnabled =
            canRunCommands && (iconState?.enabled.workBlocks ?? false) && !isWaiting(workBlocksArguments)
        rows.append(MenuRow(title: workBlocksTitle, enabled: workBlocksEnabled, command: workBlocks))

        rows.append(MenuRow(title: "", enabled: false, isSeparator: true))

        let settings = MenuCommand(
            arguments: settingsArguments, busyLine: settingsBusyLine, itemTitle: settingsTitle,
            waitingLine: settingsWaitingLine)
        rows.append(
            MenuRow(title: settingsTitle, enabled: canRunCommands && !isWaiting(settingsArguments), command: settings))

        // The update item sits last before Quit goodall, with no separator of its own, and is there only
        // while goodall says a newer version exists. While a home-folder install is recording goodall
        // says it cannot be chosen (goodall update refuses during a work block), so it is gray.
        if let offer = iconState?.update {
            let everyAccount = offer.install == "every_account"
            let updateCommand = MenuCommand(
                arguments: everyAccount ? updatePageArguments : updateArguments,
                busyLine: everyAccount ? updatePageBusyLine : updateBusyLine, itemTitle: offer.label)
            let updateEnabled = canRunCommands && (iconState?.enabled.update ?? false)
            rows.append(MenuRow(title: offer.label, enabled: updateEnabled, command: updateCommand))
        }

        rows.append(MenuRow(title: quitTitle, enabled: runningCommand == nil, isQuit: true))
        return rows
    }

    // Quit goodall stops any recording cleanly, exactly as Stop recording would. A paused
    // work block is stopped too: goodall enables Stop recording while paused.
    func quitAction() -> QuitAction {
        if goodallIsKnown && (iconState?.enabled.stopRecording ?? false) {
            return .stopThenLeave(MenuCommand(arguments: stopArguments, busyLine: stopBusyLine, itemTitle: quitTitle))
        }
        return .leaveNow
    }
}
