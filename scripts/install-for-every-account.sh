#!/bin/bash
# Install goodall and its menu bar icon for every account on this Mac (ADR 0022, ADR 0024).
#
#     scripts/install-for-every-account.sh
#
# Run it as an administrator, from a clone of goodall: it installs the clone
# it lives in. `goodall onboard` runs the same commands itself the first time
# (goodall.setup.every_account_install, section 1 of docs/setup/administrator-install.md),
# so this script is for updating goodall afterwards. It does exactly:
#
#   1. install goodall into /usr/local/goodall, owned by root, so that the
#      eval account (and an agent working in it) cannot change what records it;
#   2. build the menu bar icon, goodall.app, from the clone;
#   3. copy goodall.app into /Applications, again owned by root.
#
# It does not put goodall on anyone's PATH (the administrator install does
# that with /etc/paths.d/goodall), install git, uv or ActivityWatch, or create
# the eval account (`goodall onboard` does).
#
# Safe to run again, for example after `git pull` to update goodall:
# `--reinstall` rebuilds goodall from the clone's current source (without it,
# uv sees goodall is already installed and changes nothing), and the old
# goodall.app is removed before the new one is copied.
#
# `sudo` asks for your password itself. This script never reads, stores or
# passes on a password.

set -euo pipefail

# The clone this script lives in is the source of both builds.
script_folder="$(cd "$(dirname "$0")" && pwd)"
clone_folder="$(cd "$script_folder/.." && pwd)"

install_folder="/usr/local/goodall"
application_folder="/Applications"
application_name="goodall.app"
minimum_uv_version="0.13.4"
build_folder="$clone_folder/menu-bar-icon/build"

stop_with() {
    # Say what went wrong and what to do next, then stop.
    echo "" >&2
    echo "Stopped: $1" >&2
    echo "$2" >&2
    exit 1
}

run_step() {
    # Print a command, then run it. `set -e` is not enough on its own: it would
    # stop with no explanation, so a failure here says what to do next.
    #     run_step "what to do next if it fails" command argument...
    local what_to_do_next="$1"
    shift
    printf '+'
    printf ' %q' "$@"
    printf '\n'
    if ! "$@"; then
        stop_with "that command did not finish." "$what_to_do_next Then run this script again; it is safe to repeat."
    fi
}

version_is_at_least() {
    # True when version $1 (like 0.13.4) is the same as or newer than $2.
    # Each part is compared as a number, so 0.100.0 is newer than 0.13.4,
    # which a plain text comparison would get wrong.
    local found_major found_minor found_patch needed_major needed_minor needed_patch
    IFS=. read -r found_major found_minor found_patch <<<"$1"
    IFS=. read -r needed_major needed_minor needed_patch <<<"$2"
    found_patch="${found_patch:-0}"
    if [ "$found_major" -ne "$needed_major" ]; then
        [ "$found_major" -gt "$needed_major" ]
    elif [ "$found_minor" -ne "$needed_minor" ]; then
        [ "$found_minor" -gt "$needed_minor" ]
    else
        [ "$found_patch" -ge "$needed_patch" ]
    fi
}

# --- Checks first, so a mistake is caught before anything is changed ---------

# Only an administrator can use sudo. Administrators are in the "admin" group.
account_groups="$(id -Gn)"
case " $account_groups " in
    *" admin "*) ;;
    *)
        stop_with "this is not an administrator account." \
            "Sign in to a macOS account that is an administrator (System Settings, Users & Groups) and run this script there."
        ;;
esac

if ! command -v uv >/dev/null 2>&1; then
    stop_with "uv is not installed." \
        "Install uv $minimum_uv_version or newer for every account (docs/setup/setup-by-hand.md, Part 1), then run this script again."
fi
uv_version="$(uv --version | sed -n 's/^uv \([0-9][0-9.]*\).*/\1/p')"
if [ -z "$uv_version" ] || ! version_is_at_least "$uv_version" "$minimum_uv_version"; then
    stop_with "uv ${uv_version:-of an unknown version} is older than $minimum_uv_version." \
        "Update uv to $minimum_uv_version or newer, then run this script again."
fi

# The menu bar icon is built with swiftc, which comes with Apple's Command Line Tools.
if ! xcode-select -p >/dev/null 2>&1; then
    stop_with "Apple's Command Line Tools are not installed." \
        "Run: xcode-select --install   Wait for it to finish, then run this script again."
fi

# --- 1. Install goodall into /usr/local/goodall, owned by root ---------------

# The three UV_ settings keep goodall's tools, its command and the Python it
# runs on inside one root-owned folder. `--managed-python` makes uv use its own
# Python there: a Python from Homebrew is one this account can change.
# `sudo` does not search Homebrew's folder for programs, so uv is named by its
# full path.
echo "Installing goodall into $install_folder (sudo asks for your password)."
run_step "Read the error above; the most common cause is a wrong password or no network." \
    sudo env \
    UV_TOOL_DIR="$install_folder/tools" \
    UV_TOOL_BIN_DIR="$install_folder/bin" \
    UV_PYTHON_INSTALL_DIR="$install_folder/python" \
    "$(command -v uv)" tool install --managed-python --reinstall "$clone_folder"

# --- 2. Build the menu bar icon from this clone ------------------------------

# This runs as you, not as root: the build folder is inside your clone, and
# nothing compiled should ever be made by root there. It is built here because
# the built icon is not shipped inside goodall's package (ADR 0024).
echo ""
echo "Building the menu bar icon."
run_step "Check that Apple's Command Line Tools work (xcode-select -p), and read the error above." \
    "$clone_folder/menu-bar-icon/build.sh" "$build_folder"

if [ ! -d "$build_folder/$application_name" ]; then
    stop_with "the build finished but $build_folder/$application_name is not there." \
        "Run menu-bar-icon/build.sh by hand and read what it prints."
fi

# --- 3. Copy the icon to /Applications, owned by root ------------------------

# `sudo cp` leaves root as the owner, which the administrator install requires
# of the icon. Removing the old copy first keeps a run after an update from
# leaving files of the old version inside the new one.
echo ""
echo "Putting the menu bar icon in $application_folder."
run_step "Read the error above." \
    sudo rm -rf "$application_folder/$application_name"
run_step "Read the error above." \
    sudo cp -R "$build_folder/$application_name" "$application_folder/$application_name"

echo ""
echo "Done: goodall is installed for every account."
echo "Next step, from this administrator account:"
echo ""
echo "    $install_folder/bin/goodall onboard"
