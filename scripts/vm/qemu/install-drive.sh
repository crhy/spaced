#!/bin/bash
# install-drive.sh — shared VM-driving helpers for the Spaced installer tests.
#
# Source this from a VM test script AFTER gui.sh, once the script has set up
# its own environment:
#
#     . "$SCRIPT_DIR/gui.sh"
#     . "$SCRIPT_DIR/install-drive.sh"
#
# The caller must provide these plain variables (the functions read them from
# the caller's scope):
#   SSH_PORT          host port forwarded to the guest's SSH (22)
#   POLL              seconds between readiness polls
#   ROOT_PASSWORD     root password of the live session
#   QEMU_PID          PID of the running guest QEMU (set after launching it)
#   QMP_SOCKET        QMP unix socket path of the running guest
#   PAGES             directory for installer screenshot evidence
#   OUT               artifact directory (Calamares session logs land here)
#   INSTALL_TIMEOUT   seconds an installation may take before it counts as a
#                     timeout
# and must have sourced gui.sh with SPACED_VM_QMP_SOCKET, SPACED_VM_SSH_PORT,
# SPACED_LIVE_ROOT_PASSWORD, SPACED_GUI_DIR and SPACED_GUI_SCALE set.
#
# Functions:
#   require_tools PURPOSE TOOL...   abort (exit 2) unless every TOOL exists
#   guest_ssh CMD...        run CMD as root in the live guest over SSH
#   ssh_is_ready            true when the guest's SSH banner answers
#   wait_for_ssh SECONDS    poll until SSH answers or the guest QEMU dies
#   cleanup                 kill the guest QEMU (the callers' EXIT trap)
#   page_capture NAME       save the screen as $PAGES/NAME.png + .txt (OCR)
#   click_next              click the installer's Next button (Alt+N fallback)
#   installer_alive         true while the Calamares process runs
#   stop_installer          terminate the running Calamares
#   start_installer         launch the live desktop's installer command
#   walk_basic_pages        drive Welcome -> Locale -> Keyboard
#   choose_erase_disk       pick the "Erase disk" partitioning option
#   walk_tryout             the unencrypted tryout walk: basic pages, Erase
#                           disk, the users page (DEMO_USER/DEMO_PASSWORD)
#                           and the summary page
#   fill_user_page NAME USER HOSTNAME PASS   fill the users page and press Next
#   wait_for_summary_page   wait for and capture the summary page
#   start_installation      press the summary page's Install button
#   wait_for_install        wait for the installation to finish; sets
#                           INSTALL_RESULT (done|failed|gone|timeout) and saves
#                           Calamares's session log under $OUT
#   save_session_log DEST [MODE]   copy Calamares's session log out of the
#                                  guest (MODE=full cats it, MODE=short tails
#                                  120 lines, otherwise the last 200)
#   qmp_type TEXT           type TEXT then Enter into the guest via QMP

require_tools() {
    local purpose=$1 tool
    shift
    for tool in "$@"; do
        command -v "$tool" >/dev/null || { echo "$tool is required for $purpose" >&2; exit 2; }
    done
}

guest_ssh() {
    SSHPASS="$ROOT_PASSWORD" sshpass -e ssh -p "$SSH_PORT" \
        -o ConnectTimeout=10 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null root@127.0.0.1 "$@"
}

ssh_is_ready() {
    local banner=
    if ! exec 3<>"/dev/tcp/127.0.0.1/$SSH_PORT" 2>/dev/null; then
        return 1
    fi
    IFS= read -r -t 2 banner <&3 || true
    exec 3<&-
    exec 3>&-
    [[ "$banner" == SSH-* ]]
}

wait_for_ssh() {
    local timeout=$1 started=$SECONDS
    while (( SECONDS - started < timeout )); do
        if ssh_is_ready && guest_ssh 'printf ok' >/dev/null 2>&1; then
            return 0
        fi
        if [ -n "$QEMU_PID" ] && ! kill -0 "$QEMU_PID" 2>/dev/null; then
            return 1
        fi
        sleep "$POLL"
    done
    return 1
}

# shellcheck disable=SC2329  # invoked by the caller's EXIT trap
cleanup() {
    # QEMU is our own direct child; it is killed by that recorded PID only.
    if [ -n "$QEMU_PID" ] && kill -0 "$QEMU_PID" 2>/dev/null; then
        kill "$QEMU_PID" 2>/dev/null || true
        for _ in {1..20}; do
            kill -0 "$QEMU_PID" 2>/dev/null || break
            sleep 0.2
        done
        kill -KILL "$QEMU_PID" 2>/dev/null || true
    fi
    [ -z "$QEMU_PID" ] || wait "$QEMU_PID" 2>/dev/null || true
}

# Save the current screen and its OCR text as page evidence, and echo the text.
page_capture() {
    local name=$1 png="$PAGES/$1.png" text
    gui_shot "$png" >/dev/null || true
    text=$(tesseract "$png" - --psm 11 2>/dev/null || true)
    printf '%s\n' "$text" > "$PAGES/$name.txt"
    echo "--- screen text: $name ---"
    printf '%s\n' "$text"
    echo "--- end of $name ---"
}

click_next() {
    if gui_click "Next" 2>/dev/null; then
        return 0
    fi
    echo "  Next is not readable by OCR, pressing Alt+N"
    gui_key alt+n
}

installer_alive() {
    guest_ssh 'pgrep -x calamares >/dev/null'
}

stop_installer() {
    # shellcheck disable=SC2016  # the $() runs in the guest, not here
    guest_ssh 'for p in $(pgrep -x calamares); do kill "$p" 2>/dev/null; done; sleep 2;
               for p in $(pgrep -x calamares); do kill -KILL "$p" 2>/dev/null; done' || true
    sleep 2
}

start_installer() {
    guest_ssh "su - user -c 'DISPLAY=:0 XAUTHORITY=/home/user/.Xauthority setsid /usr/local/bin/install-spaced-linux >/dev/null 2>&1 &'" || true
}

# The first three installer pages are identical for every test: wait for the
# welcome page, then step through Locale and Keyboard with their defaults.
walk_basic_pages() {
    if ! gui_wait "Welcome" 180; then
        page_capture welcome-timeout
        echo "The installer welcome page never appeared"
        return 1
    fi
    page_capture 1-welcome
    click_next
    page_capture 2-locale
    click_next
    page_capture 3-keyboard
    click_next
}

choose_erase_disk() {
    if ! gui_wait "Erase disk" 60; then
        page_capture 4-partition-no-erase
        echo "The partition page does not offer 'Erase disk'"
        return 1
    fi
    gui_click "Erase disk"
    sleep 2
    page_capture 4-partition-erase
}

# The tryout walk: the same first pages and partition choice as every other
# test, but without encryption, straight on to the users page. Ends on the
# summary page; the caller starts the installation. The demo account comes
# from the caller's DEMO_USER and DEMO_PASSWORD variables.
walk_tryout() {
    walk_basic_pages || return 1
    choose_erase_disk || return 1
    click_next
    fill_user_page "Spaced User" "$DEMO_USER" "spaced" "$DEMO_PASSWORD" || return 1
    wait_for_summary_page
}

# The users page has five fields in Tab order: full name, login name,
# computer name, password and password confirmation. The first text field
# sits just below the "What is your name?" label; the rest of the page is
# filled with Tab (Calamares pre-fills the login name, so select-all before
# typing it). Ends on the Next press that leaves the page.
fill_user_page() {
    local full_name=$1 user_name=$2 host_name=$3 user_pass=$4
    local name_xy name_x name_y
    if ! gui_wait "your name" 60; then
        page_capture 7-users-missing
        echo "The users page did not appear"
        return 1
    fi
    page_capture 7-users
    name_xy=$(gui_find "your name") || { echo "No full name field found"; return 1; }
    read -r name_x name_y <<< "$name_xy"
    echo "Full name label at $name_x,$name_y; clicking the field at $name_x,$((name_y + 30))"
    gui_click_xy "$name_x" "$((name_y + 30))"
    sleep 1
    gui_type "$full_name"
    gui_key Tab
    gui_key ctrl+a
    gui_type "$user_name"
    gui_key Tab
    gui_key ctrl+a
    gui_type "$host_name"
    gui_key Tab
    gui_key ctrl+a
    gui_type "$user_pass"
    gui_key Tab
    gui_type "$user_pass"
    sleep 1
    page_capture 8-users-filled
    click_next
}

# The summary page is the only page that talks about mount points and the
# boot loader. OCR reads "boot loader" as two words, so match on words.
wait_for_summary_page() {
    if ! gui_wait "mount point" 60 && ! gui_wait "boot loader" 60; then
        page_capture 9-summary-missing
        echo "The summary page did not appear"
        return 1
    fi
    page_capture 9-summary
}

# The summary page's Install button is Alt+I: the sidebar also contains the
# word "Install", so clicking the first OCR match would hit the sidebar.
start_installation() {
    echo "Starting the installation (Alt+I)"
    gui_key alt+i
    sleep 3
    page_capture 10-after-install-key
    if gui_find "Start installing" >/dev/null 2>&1; then
        echo "Confirming the install dialog"
        gui_click "Start installing"
    elif gui_find "Cancel Installation" >/dev/null 2>&1; then
        echo "A cancel dialog is in the way" >&2
        return 2
    fi
}

# Wait for the running installation to finish. Sets INSTALL_RESULT to
# "done", "failed", "gone" (Calamares died) or "timeout", captures the final
# screen and saves Calamares's session log under $OUT. Returns 0 on "done",
# 1 on "failed"/"gone", 2 on "timeout".
# shellcheck disable=SC2034  # INSTALL_RESULT is read by the caller
wait_for_install() {
    INSTALL_RESULT=timeout
    local started=$SECONDS
    while (( SECONDS - started < INSTALL_TIMEOUT )); do
        if ! installer_alive; then
            echo "Calamares is no longer running $((SECONDS - started))s into the installation" >&2
            page_capture 11-installer-gone
            save_session_log "$OUT/session-failed.log" short
            INSTALL_RESULT=gone
            return 1
        fi
        if gui_find "All done" >/dev/null 2>&1; then
            INSTALL_RESULT="done"
            page_capture 11-finished
            return 0
        fi
        if gui_find "Installation Failed" >/dev/null 2>&1; then
            INSTALL_RESULT=failed
            save_session_log "$OUT/session-failed.log"
            page_capture 11-finished
            return 1
        fi
        # Fallback if the finished page heading is not readable: the exec page has
        # a "Toggle log" button, the finished page has a restart button only.
        if ! gui_find "Toggle log" >/dev/null 2>&1 && gui_find "Restart" >/dev/null 2>&1; then
            INSTALL_RESULT="done"
            page_capture 11-finished
            return 0
        fi
        echo "Installing ($((SECONDS - started))s/${INSTALL_TIMEOUT}s)"
        sleep 15
    done
    save_session_log "$OUT/session-failed.log"
    page_capture 11-finished
    return 2
}

# Copy Calamares's session log out of the live guest. MODE=full copies the
# whole log, MODE=short keeps the last 120 lines; the default keeps the last
# 200 lines.
save_session_log() {
    local dest=$1 mode=${2:-tail}
    local loop
    # shellcheck disable=SC2016  # the $f loop runs in the guest, not here
    case "$mode" in
        full) loop='cat "$f"' ;;
        short) loop='tail -120 "$f"' ;;
        *) loop='tail -200 "$f"' ;;
    esac
    # shellcheck disable=SC2016  # the $f loop runs in the guest, not here
    guest_ssh "for f in /root/.cache/calamares/session.log /home/user/.cache/calamares/session.log; do
        if [ -f \"\$f\" ]; then echo \"== \$f ==\"; $loop; fi
    done" > "$dest" 2>&1 || true
}

qmp_type() {  # $1 = text, then Enter, typed as key presses through QMP (works before any OS is up)
    python3 - "$QMP_SOCKET" "$1" <<'QPY'
import json, socket, sys, time
sock = socket.socket(socket.AF_UNIX); sock.connect(sys.argv[1]); f = sock.makefile('rw')
f.readline()
def cmd(c):
    f.write(json.dumps(c) + '\n'); f.flush()
    while True:
        r = json.loads(f.readline())
        if 'return' in r or 'error' in r: return r
cmd({'execute': 'qmp_capabilities'})
for ch in sys.argv[2]:
    cmd({'execute': 'send-key', 'arguments': {'keys': [{'type': 'qcode', 'data': ch}]}}); time.sleep(0.05)
cmd({'execute': 'send-key', 'arguments': {'keys': [{'type': 'qcode', 'data': 'ret'}]}})
QPY
}