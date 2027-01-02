#!/bin/bash
# crhy/spaced#669, #670: every multi-user feature works on the installed system.
# installed-system.sh installs the release ISO with the real Calamares installer
# (first user "tester"); the installed disk is then booted alone and checked
# over SSH:
#   - the Users app is the patched build (no password restrictions);
#   - a standard and an administrator account are created through
#     AccountsService, as the Users app does, with a dictionary-word password;
#   - each logs in graphically and gets the whole desktop (panel, window
#     manager, menu, sound, the default theme and pinned apps) and sees apps
#     in the shared (system) installation;
#   - the administrator may install shared apps without a password, the
#     standard user needs an administrator (polkit);
#   - switching from one user's session to another through the greeter;
#   - deleting a user removes the account and its home.
set -euo pipefail


usage() {
    cat >&2 <<'USAGE'
Usage: multiuser-gate.sh ISO

Install the release ISO into a fresh 25G virtio disk with the real Calamares
installer, boot the installed disk alone, and check every multi-user feature
(#669, #670): creating standard and administrator users with any password,
their graphical sessions, shared apps, admin rights, user switching and
deleting a user.

Exit codes: 0 = PASS, 1 = FAIL, 2 = could not run.
Artifacts: build/vm-tests/multiuser/<iso-name>/
USAGE
}

ISO=${1:-}
if [ -z "$ISO" ]; then
    usage
    exit 2
fi

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=common.sh
. "$SCRIPT_DIR/common.sh"
require_file "$ISO" "The release ISO"

SSH_PORT=${SPACED_MULTIUSER_VM_SSH_PORT:-2236}
VNC_DISPLAY=${SPACED_QEMU_VNC_DISPLAY:-48}
RAM=${SPACED_QEMU_RAM:-4096}
CPUS=${SPACED_QEMU_CPUS:-4}
ROOT_PASSWORD=${SPACED_LIVE_ROOT_PASSWORD:-spaced}
BOOT_TIMEOUT=${SPACED_ISO_BOOT_TIMEOUT:-300}
DESKTOP_TIMEOUT=${SPACED_DESKTOP_TIMEOUT:-180}
INSTALL_TIMEOUT=${SPACED_INSTALL_TIMEOUT:-2400}
DISK_BOOT_TIMEOUT=${SPACED_INSTALLED_BOOT_TIMEOUT:-420}
FIRST_BOOT_SNAPSHOT_TIMEOUT=${SPACED_FIRST_BOOT_SNAPSHOT_TIMEOUT:-1200}
SESSION_TIMEOUT=${SPACED_MULTIUSER_SESSION_TIMEOUT:-240}
POLL=${SPACED_VM_POLL:-5}
GUI_SCALE=${SPACED_GUI_SCALE:-2}
WALK_TRIES=${SPACED_MULTIUSER_WALK_TRIES:-3}

ISO_NAME=${ISO##*/}
ISO_NAME=${ISO_NAME%.iso}
OUT=${SPACED_MULTIUSER_DIR:-$PROJECT_ROOT/build/vm-tests/multiuser/$ISO_NAME}

for value in "$SSH_PORT" "$VNC_DISPLAY" "$RAM" "$CPUS" "$BOOT_TIMEOUT" \
             "$DESKTOP_TIMEOUT" "$INSTALL_TIMEOUT" "$DISK_BOOT_TIMEOUT" \
             "$FIRST_BOOT_SNAPSHOT_TIMEOUT" "$SESSION_TIMEOUT" \
             "$POLL" "$GUI_SCALE" "$WALK_TRIES"; do
    [[ "$value" =~ ^[0-9]+$ ]] || { echo "Invalid numeric VM setting: $value" >&2; exit 2; }
done
for tool in qemu-system-x86_64 qemu-img sshpass ssh python3 tesseract dpkg-deb; do
    command -v "$tool" >/dev/null || { echo "$tool is required for the multi-user gate" >&2; exit 2; }
done
if [ ! -e /dev/kvm ]; then
    echo "This gate needs KVM (/dev/kvm): a full install and logins must run at real speed" >&2
    exit 2
fi

mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
PAGES="$OUT/pages"
DISK="$OUT/disk.qcow2"
QMP_SOCKET="$OUT/qmp.sock"
rm -rf "$DISK" "$QMP_SOCKET" "$OUT/qemu-live.log" "$OUT/qemu-disk.log" \
       "$OUT/session-failed.log" "$OUT/serial-"*.log
mkdir -p "$PAGES" "$OUT/screens"
if ! qemu-img create -f qcow2 "$DISK" 25G > "$OUT/qemu-img.log" 2>&1; then
    echo "Could not create the guest disk; see $OUT/qemu-img.log" >&2
    exit 2
fi

export SPACED_VM_SSH_PORT="$SSH_PORT"
export SPACED_VM_QMP_SOCKET="$QMP_SOCKET"
export SPACED_LIVE_ROOT_PASSWORD="$ROOT_PASSWORD"
export SPACED_GUI_DIR="$OUT/screens"
export SPACED_GUI_SCALE="$GUI_SCALE"

# shellcheck source=installed-system.sh
. "$SCRIPT_DIR/installed-system.sh"

# ---------------------------------------------------------------------------
# 1. Install the release ISO into a fresh disk.
# ---------------------------------------------------------------------------
start_live
if ! wait_for_ssh "$BOOT_TIMEOUT"; then
    echo "The live ISO never offered SSH on port $SSH_PORT within ${BOOT_TIMEOUT}s; see $OUT/qemu-live.log" >&2
    exit 2
fi
echo "Live ISO is up: boot_id=$(read_boot_id)"
if ! wait_for_desktop; then
    echo "The live desktop never came up within ${DESKTOP_TIMEOUT}s" >&2
    exit 2
fi

PREP_OUT=$(prepare_old_root) || {
    echo "Could not prepare the previous installation:" >&2
    printf '%s\n' "$PREP_OUT" >&2
    exit 2
}
printf '%s\n' "$PREP_OUT"

walked=no
for attempt in $(seq 1 "$WALK_TRIES"); do
    echo "Installer walk attempt $attempt of $WALK_TRIES"
    start_installer
    if walk_to_summary; then
        walked=yes
        break
    fi
    echo "Walk attempt $attempt failed; restarting the installer"
    stop_installer
done
if [ "$walked" != yes ]; then
    echo "The installer could not be driven to the summary page after $WALK_TRIES attempts" >&2
    exit 2
fi

install_status=0
run_install || install_status=$?
case "$install_status" in
    0) ;;
    2) echo "The installation could not be completed; see $OUT/session-failed.log" >&2; exit 2 ;;
    *) echo "Calamares reported a failed installation; see $OUT/session-failed.log" >&2; exit 1 ;;
esac

if ! prepare_installed_ssh; then
    echo "The installed system could not be prepared for SSH" >&2
    exit 2
fi

echo "Powering off the live session"
guest_ssh 'poweroff' >/dev/null 2>&1 || true
for _ in $(seq 1 60); do kill -0 "$QEMU_PID" 2>/dev/null || break; sleep 1; done
kill_vm
rm -f "$QMP_SOCKET"

# ---------------------------------------------------------------------------
# 2. Boot the installed disk; the first-boot snapshot must finish first.
# ---------------------------------------------------------------------------
start_disk "$OUT/qemu-disk-serial-1.log"
if ! wait_for_ssh "$DISK_BOOT_TIMEOUT"; then
    echo "The installed system never offered SSH within ${DISK_BOOT_TIMEOUT}s; see $OUT/qemu-disk.log" >&2
    exit 2
fi
echo "Installed system is up: boot_id=$(read_boot_id)"
if ! wait_for_first_boot_snapshot "$FIRST_BOOT_SNAPSHOT_TIMEOUT"; then
    echo "The first-boot snapshot did not finish; its Timeshift lock would race the checks" >&2
    exit 2
fi

# ---------------------------------------------------------------------------
# Guest-side helpers.
# ---------------------------------------------------------------------------
PASSED=0
FAILED=0
GATE_CONF=/etc/lightdm/lightdm.conf.d/90-spaced-multiuser-gate.conf
SHARED_APP=org.spaced.GateShared

# Log USER in on the seat: a LightDM autologin drop-in, then a reboot, so init
# starts LightDM as on a real computer. (A "service lightdm restart" from SSH
# leaves LightDM in a state where elogind stops it at the next login, which
# no real desktop ever does.) The drop-in is removed at the end.
login_as() {
    local user=$1 started=$SECONDS old
    old=$(read_boot_id)
    guest_ssh "install -d /etc/lightdm/lightdm.conf.d &&
        printf '[Seat:*]\nautologin-user=%s\nautologin-user-timeout=0\n' '$user' > $GATE_CONF &&
        (sleep 1; reboot) >/dev/null 2>&1 &" >/dev/null 2>&1 || return 1
    wait_for_ssh "$DISK_BOOT_TIMEOUT" "$old" || return 1
    while (( SECONDS - started < SESSION_TIMEOUT + DISK_BOOT_TIMEOUT )); do
        guest_ssh "pgrep -u '$user' -x mate-panel >/dev/null" 2>/dev/null && return 0
        sleep "$POLL"
    done
    return 1
}

# A command inside USER's graphical session (the environment of their panel).
# The command travels on stdin, so it needs no quoting for the remote shell.
in_session() {
    local user=$1 command=$2
    guest_ssh "pid=\$(pgrep -u $user -x mate-panel | head -n1) && [ -n \"\$pid\" ] &&
        env_args=\$(tr '\\0' '\\n' < /proc/\$pid/environ | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR|XDG_DATA_DIRS|XDG_SEAT_PATH|XDG_SESSION_PATH|HOME|USER|LOGNAME)=' | tr '\\n' ' ') &&
        runuser -u $user -- env \$env_args sh -s" <<< "$command"
}

session_checks() { # session_checks USER ROLE
    local user=$1 role=$2 theme pins dirs found
    if login_as "$user"; then
        pass "$role $user logs in and gets a panel"
    else
        fail "$role $user logs in and gets a panel"
        return 0
    fi
    sleep 10
    gui_shot "$OUT/screens/session-$user.png" >/dev/null 2>&1 || true
    check "$role $user has a window manager, the menu and sound" "
        pgrep -u '$user' -x compiz >/dev/null || pgrep -u '$user' -x marco >/dev/null || { echo 'no window manager'; exit 1; }
        pgrep -u '$user' -f 'brisk-menu' >/dev/null || { echo 'no Brhysk menu'; exit 1; }
        pgrep -u '$user' -x pulseaudio >/dev/null || { echo 'no sound server'; exit 1; }"
    theme=$(in_session "$user" "gsettings get org.mate.interface gtk-theme" 2>/dev/null | tr -d "\"'")
    if [ "$theme" = "$DEFAULT_GTK" ]; then
        pass "$role $user starts with the default theme ($theme)"
    else
        fail "$role $user starts with the default theme (got '$theme', want '$DEFAULT_GTK')"
    fi
    pins=$(in_session "$user" "gsettings get com.solus-project.brisk-menu favourites" 2>/dev/null)
    case $pins in
        *caja-browser.desktop*) pass "$role $user starts with the default pinned apps" ;;
        *) fail "$role $user starts with the default pinned apps (got: $pins)" ;;
    esac
    # shellcheck disable=SC2016  # expands in the user's session, not here
    dirs=$(in_session "$user" 'printf %s "$XDG_DATA_DIRS"' 2>/dev/null)
    case ":$dirs:" in
        *:/var/lib/flatpak/exports/share:*|*:/var/lib/flatpak/exports/share/:*) pass "$role $user's session reads the shared app installation" ;;
        *) fail "$role $user's session reads the shared app installation (XDG_DATA_DIRS=$dirs)" ;;
    esac
    found=$(in_session "$user" "python3 -c \"import gi; gi.require_version('Gio', '2.0'); from gi.repository import Gio; a = Gio.DesktopAppInfo.new('$SHARED_APP.desktop'); print(a.get_name() if a else '')\"" 2>/dev/null)
    if [ "$found" = "Gate Shared App" ]; then
        pass "$role $user sees an app from the shared installation"
    else
        fail "$role $user sees an app from the shared installation (got '$found')"
    fi
}

polkit_check() { # polkit_check USER ACTION -> exit status of pkcheck on their panel
    guest_ssh "pid=\$(pgrep -u '$1' -x mate-panel | head -n1); pkcheck --action-id '$2' --process \$pid >/dev/null 2>&1"
}

# ---------------------------------------------------------------------------
# 3. Accounts: the Users app, and two new users created through AccountsService.
# ---------------------------------------------------------------------------
DEFAULT_GTK=$(guest_ssh "python3 -c \"import json; print(next(t['gtk_theme'] for t in json.load(open('/usr/share/spaced-themes/themes.json'))['themes'] if t.get('default')))\"" | tr -d '[:space:]')
echo "Default theme: $DEFAULT_GTK"
check "the Users app is the Spaced build without password restrictions (#669)" "
    v=\$(dpkg-query -W -f='\${Version}' mate-user-admin 2>/dev/null)
    case \$v in *+spaced*) ;; *) echo \"mate-user-admin \$v\"; exit 1 ;; esac"

create_user() { # create_user NAME FULLNAME TYPE PASSWORD  (TYPE 0 standard, 1 administrator)
    guest_ssh "bash -s -- '$1' '$2' '$3' '$4'" <<'GUEST'
set -e
out=$(gdbus call --system --dest org.freedesktop.Accounts --object-path /org/freedesktop/Accounts \
    --method org.freedesktop.Accounts.CreateUser "$1" "$2" "$3")
path=$(printf '%s' "$out" | grep -o '/org/freedesktop/Accounts/User[0-9]*')
[ -n "$path" ]
hash=$(openssl passwd -6 "$4")
gdbus call --system --dest org.freedesktop.Accounts --object-path "$path" \
    --method org.freedesktop.Accounts.User.SetPassword "$hash" "" >/dev/null
GUEST
}
# A dictionary word: the upstream Users app refused it (#669).
ALICE_PASSWORD=sunflower
BOB_PASSWORD=automobile
if create_user alice "Alice Example" 0 "$ALICE_PASSWORD" && create_user bob "Bob Example" 1 "$BOB_PASSWORD"; then
    pass "a standard and an administrator account are created through AccountsService"
else
    fail "a standard and an administrator account are created through AccountsService"
fi
ACCOUNTS_CHECK=$(cat <<'GUEST'
id alice >/dev/null && id bob >/dev/null || { echo 'accounts missing'; exit 1; }
id -nG bob | tr ' ' '\n' | grep -qx sudo || { echo 'bob is not an administrator'; exit 1; }
if id -nG alice | tr ' ' '\n' | grep -qx sudo; then echo 'alice is an administrator'; exit 1; fi
for u in alice bob; do
    [ -d "/home/$u" ] && [ "$(stat -c %U "/home/$u")" = "$u" ] || { echo "no home for $u"; exit 1; }
done
for pair in "alice:$ALICE_PASSWORD" "bob:$BOB_PASSWORD"; do
    u=${pair%%:*}; pw=${pair#*:}
    stored=$(getent shadow "$u" | cut -d: -f2)
    salt=$(printf '%s' "$stored" | cut -d'$' -f3)
    [ "$(openssl passwd -6 -salt "$salt" "$pw")" = "$stored" ] || { echo "password of $u does not match"; exit 1; }
done
GUEST
)
check "the accounts have the right rights, homes and passwords" \
    "ALICE_PASSWORD='$ALICE_PASSWORD' BOB_PASSWORD='$BOB_PASSWORD'
$ACCOUNTS_CHECK"

# An app in the shared (system) installation, as a system Flatpak exports it.
guest_ssh "install -d /var/lib/flatpak/exports/share/applications &&
    printf '[Desktop Entry]\nType=Application\nName=Gate Shared App\nExec=true\n' > /var/lib/flatpak/exports/share/applications/$SHARED_APP.desktop" || true

# ---------------------------------------------------------------------------
# 4. Each user's session, and their rights.
# ---------------------------------------------------------------------------
session_checks bob administrator
if polkit_check bob org.freedesktop.Flatpak.app-install; then
    pass "the administrator installs shared apps without a password"
else
    fail "the administrator installs shared apps without a password"
fi
session_checks alice "standard user"
if polkit_check alice org.freedesktop.Flatpak.app-install; then
    fail "a standard user needs an administrator to install shared apps"
else
    pass "a standard user needs an administrator to install shared apps"
fi

# ---------------------------------------------------------------------------
# 5. Switching users: from alice's session to bob's through the greeter.
# ---------------------------------------------------------------------------
in_session alice "dm-tool switch-to-user bob" >/dev/null 2>&1 || true
greeter_ok=no
for _ in $(seq 1 30); do
    if guest_ssh "pgrep -x lightdm-gtk-greeter >/dev/null || pgrep -f lightdm-gtk-greeter >/dev/null"; then
        greeter_ok=yes; break
    fi
    sleep 2
done
if [ "$greeter_ok" = yes ]; then
    sleep 5
    gui_shot "$OUT/screens/switch-greeter.png" >/dev/null 2>&1 || true
    # Root types into the greeter with the X server's own authority file.
    gdisp=$(guest_ssh "for p in \$(pgrep -f lightdm-gtk-greeter); do tr '\\0' '\\n' < /proc/\$p/environ | sed -n 's/^DISPLAY=//p'; done | tail -n1" | tr -d '[:space:]')
    guest_ssh "DISPLAY=$gdisp XAUTHORITY=/var/run/lightdm/root/$gdisp xdotool type --delay 90 '$BOB_PASSWORD' &&
        DISPLAY=$gdisp XAUTHORITY=/var/run/lightdm/root/$gdisp xdotool key Return" >/dev/null 2>&1 || true
fi
switched=no
for _ in $(seq 1 $((SESSION_TIMEOUT / POLL))); do
    if guest_ssh "pgrep -u bob -x mate-panel >/dev/null && pgrep -u alice -x mate-panel >/dev/null"; then
        switched=yes; break
    fi
    sleep "$POLL"
done
if [ "$switched" = yes ]; then
    pass "switching from alice to bob keeps both sessions running"
    gui_shot "$OUT/screens/switch-bob.png" >/dev/null 2>&1 || true
else
    fail "switching from alice to bob keeps both sessions running (greeter seen: $greeter_ok)"
fi

# ---------------------------------------------------------------------------
# 6. Deleting a user removes the account and the home.
# ---------------------------------------------------------------------------
login_as tester >/dev/null 2>&1 || true
DELETE_CHECK=$(cat <<'GUEST'
uid=$(id -u alice) || exit 1
pkill -u alice 2>/dev/null; sleep 2
gdbus call --system --dest org.freedesktop.Accounts --object-path /org/freedesktop/Accounts \
    --method org.freedesktop.Accounts.DeleteUser "$uid" true >/dev/null || { echo 'DeleteUser failed'; exit 1; }
if id alice >/dev/null 2>&1; then echo 'alice still exists'; exit 1; fi
[ ! -e /home/alice ] || { echo '/home/alice is still there'; exit 1; }
GUEST
)
check "deleting a user removes the account and the home" "$DELETE_CHECK"

guest_ssh "rm -f $GATE_CONF /var/lib/flatpak/exports/share/applications/$SHARED_APP.desktop" >/dev/null 2>&1 || true
echo "Passed $PASSED, failed $FAILED"
if [ "$FAILED" -eq 0 ]; then
    echo "RESULT: PASS passed=$PASSED"
    exit 0
fi
echo "RESULT: FAIL passed=$PASSED failed=$FAILED"
exit 1
