#!/bin/bash
# Hermetic test run for scripts/check.sh (task rel1-spaced-hermetic-tests).
#
# Runs the repository's test suite (python3 -m unittest discover -s tests, the
# suite AGENTS.md names) inside a private user namespace so the tests can
# neither reach the host's service manager nor leave a daemon behind:
#
#   - unshare -Urm: private mount namespace with a fake root.
#   - /run is a fresh tmpfs: the live session's /run/user/<uid> can never leak
#     into a test.
#   - /etc is a throwaway copy bind-mounted over the real /etc: reads see the
#     host configuration, writes land on the copy and vanish with the sandbox
#     (the fake root for /etc writes).
#   - invoke-rc.d, service, start-stop-daemon, update-rc.d and systemctl
#     resolve to PATH shims that print the call and exit 1, so a test that
#     reaches for the real service manager fails loudly.
#
# Opting into a fake: a test that needs one of those five commands to succeed
# writes its own stub into a private bin directory and puts that directory at
# the FRONT of the PATH it hands to the subprocess. The front-most stub wins
# over the sandbox shims; nothing else about the test changes. The pattern is
# tests/test_settings_postinst.py:write_stub() plus its env PATH=... override,
# and tests/test_meta_postinst.py, tests/test_elogind_maintainer_scripts.py
# already do exactly this for update-rc.d and invoke-rc.d.
#
# Process leak check (generalises the s1228p cups-browsed check): the runner
# snapshots the process table before the run (pid, comm, ppid, uid, start
# time) and again after it. A process still alive afterwards, not alive
# before, and of this user or an orphan (ppid 1) is a candidate; of those,
# only one that belongs to the user namespace unshare created for the suite -
# the only namespace the tests' own processes are in - FAILS the check, listed
# with its pid, comm and ppid; orphans are terminated so the gate leaves
# nothing behind. A test that backgrounds `sleep 600` without killing it fails
# here. The runner excludes its own process (the check itself) and
# zombies/kernel threads.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"

RUNNER_UID=$(id -u)
SANDBOX=$(mktemp -d "${TMPDIR:-/tmp}/spaced-hermetic-XXXXXX")
SUITE_LOG="$SANDBOX/suite.log"
BEFORE="$SANDBOX/procs-before"
AFTER="$SANDBOX/procs-after"

cleanup() { rm -rf "$SANDBOX"; }
trap cleanup EXIT

# The five service commands the tests must never reach on the real system.
SHIMMED_COMMANDS=(invoke-rc.d service start-stop-daemon update-rc.d systemctl)

mkdir -p "$SANDBOX/shim" "$SANDBOX/etc-fake"
for command in "${SHIMMED_COMMANDS[@]}"; do
    cat >"$SANDBOX/shim/$command" <<EOF
#!/bin/sh
# Hermetic sandbox shim for scripts/run-hermetic-tests.sh: the test run must
# not reach the real service manager through this command. A test that needs
# it to succeed ships its own stub at the front of its own PATH (see the
# header of scripts/run-hermetic-tests.sh).
echo "hermetic-shim: refused $command \$* (scripts/run-hermetic-tests.sh)" >&2
exit 1
EOF
    chmod 0755 "$SANDBOX/shim/$command"
done

# Snapshot the process table into "pid:starttime ppid uid comm" lines, sorted.
# Pure bash on purpose: a child process (ps, awk) would itself show up as a
# new pid and pollute the snapshot. Zombies and kernel threads (empty cmdline)
# are skipped: they are dead or not processes the tests started. The runner's
# own pid is excluded - the check itself is never a leak.
snapshot_procs() {
    local out=$1 dir pid stat rest fields state ppid uid comm cmdline
    : >"$out"
    for dir in /proc/[0-9]*; do
        pid=${dir#/proc/}
        if [[ $pid == "$$" ]]; then
            continue
        fi
        if [[ ! -r $dir/stat || ! -r $dir/status ]]; then
            continue
        fi
        stat=$(<"$dir/stat") || continue
        # procfs reports st_size 0 for every file, so a -s test on cmdline
        # would skip every process; read the first NUL-terminated chunk
        # (empty for kernel threads) and skip on that.
        cmdline=
        IFS= read -r -d '' cmdline <"$dir/cmdline" 2>/dev/null || true
        [[ -n $cmdline ]] || continue
        comm=${stat#*\(}
        comm=${comm%%\)*}
        rest=${stat##*) }
        read -r -a fields <<<"$rest" || continue
        state=${fields[0]}
        ppid=${fields[1]}
        if [[ $state == Z || $state == X ]]; then
            continue
        fi
        uid=
        while IFS= read -r line; do
            if [[ $line == Uid:* ]]; then
                read -r uid _uid_rest <<<"${line#Uid:}" || true
                break
            fi
        done <"$dir/status"
        [[ -n $uid ]] || continue
        printf '%s:%s %s %s %s\n' "$pid" "${fields[19]}" "$ppid" "$uid" "$comm" >>"$out"
    done
    sort -o "$out" "$out"
}

run_suite() {
    unshare --user --map-root-user --mount --propagation private \
        env REPO_ROOT="$ROOT" SANDBOX_DIR="$SANDBOX" \
        bash -s >>"$SUITE_LOG" 2>&1 <<'SANDBOX_SCRIPT'
set -euo pipefail
# The user namespace this run created. A process still alive after the run
# that belongs to it was started by the tests; the host's own daemons never
# are, so the leak check can tell the two apart on a live desktop.
readlink /proc/self/ns/user >"$SANDBOX_DIR/ns-user" 2>/dev/null || true
# Private /run: nothing from the live session can leak into the tests.
mount -t tmpfs spaced-hermetic-run /run
# The standard runtime directories a real /run has, so helpers that take a
# lock under /run/lock (spaced-update-helper) find the directory and not an
# empty tmpfs.  The sticky bit mirrors the real system's /run/lock.
mkdir -p /run/lock
chmod 1777 /run/lock
# Fake root for /etc writes: a throwaway copy the fake root owns. Files the
# fake root may not read (root-only secrets) are skipped; nothing in the test
# suite needs them.
cp -a /etc/. "$SANDBOX_DIR/etc-fake"/ 2>"$SANDBOX_DIR/etc-copy-errors.log" || true
mount --bind "$SANDBOX_DIR/etc-fake" /etc
# The service-command shims fail loudly; tests that need one of these commands
# to succeed put their own stub first on their own PATH (see the header).
export PATH="$SANDBOX_DIR/shim:$PATH"
cd "$REPO_ROOT"
export PYTHONDONTWRITEBYTECODE=1
# A private D-Bus session, so the suite never touches the live session's bus
# (tests/test_f620_update_status.py expects the gate to run it under
# dbus-run-session: a private bus with org.freedesktop.Notifications unowned).
# Without dbus-run-session the suite still runs, but the live bus is dropped
# rather than leaked; the tests that need a private bus then skip.
if command -v dbus-run-session >/dev/null 2>&1; then
    exec dbus-run-session -- python3 -m unittest discover -s tests
fi
unset DBUS_SESSION_BUS_ADDRESS
exec python3 -m unittest discover -s tests
SANDBOX_SCRIPT
}

rc=0
snapshot_procs "$BEFORE"
run_suite || rc=$?
snapshot_procs "$AFTER"

if [[ $rc -ne 0 ]]; then
    echo "the hermetic test run failed (exit $rc):" >&2
    grep -E '^(FAIL|ERROR):' "$SUITE_LOG" >&2 || true  # every failure, not only the last
    tail -40 "$SUITE_LOG" >&2
    exit "$rc"
fi

# A leak is any process that is still alive after the run, was not alive
# before it, belongs to this user, and is not an orphan of the runner's own
# bookkeeping. Orphans (ppid 1) are the daemon signature the s1228p check
# existed for; they are terminated after the report.
leaks=$(awk -v uid="$RUNNER_UID" '
    NR == FNR { seen[$1] = 1; next }
    (($3 == uid || $2 == 1) && !($1 in seen)) { print }
' "$BEFORE" "$AFTER")

# The host is a live desktop: the fleet watchdog, gpu-watch and the desktop
# slideshow spawn short-lived children of long-running processes while the
# run is going, and those are new uid-1001 processes too. A leak is only a
# candidate that belongs to the run's own user namespace - the one unshare
# created for the suite - because only processes the tests started are in
# it. (The leak check is only reached when the suite exited 0, so the sandbox
# script ran to completion and the namespace file is always there.)
run_ns=
if [[ -r "$SANDBOX/ns-user" ]]; then
    run_ns=$(<"$SANDBOX/ns-user") || run_ns=
fi
if [[ -n $run_ns && -n $leaks ]]; then
    confirmed=
    while read -r key ppid uid comm; do
        [[ -n $key ]] || continue
        ns=$(readlink "/proc/${key%%:*}/ns/user" 2>/dev/null) || ns=
        if [[ $ns == "$run_ns" ]]; then
            confirmed+="${key} ${ppid} ${uid} ${comm}"$'\n'
        fi
    done <<<"$leaks"
    leaks=${confirmed%$'\n'}
fi

# A service of the private bus (gvfsd-metadata) ends by itself when the bus
# closes, a moment after the suite: on a busy machine the snapshot can still
# see it. Only what stays alive is a leak, so each candidate gets ten seconds.
for ((i = 0; i < 100; i++)); do
    [[ -n $leaks ]] || break
    alive=
    while read -r key ppid uid comm; do
        stat=$(cat "/proc/${key%%:*}/stat" 2>/dev/null) || continue
        [[ ${stat##*) } == Z* ]] || alive+="${key} ${ppid} ${uid} ${comm}"$'\n'
    done <<<"$leaks"
    leaks=${alive%$'\n'}
    [[ -z $leaks ]] || sleep 0.1
done

if [[ -n $leaks ]]; then
    echo "the hermetic test run left new process(es) alive:" >&2
    while read -r key ppid uid comm; do
        echo "  leaked: pid ${key%%:*} ($comm, ppid $ppid)" >&2
    done <<<"$leaks"
    while read -r key ppid uid comm; do
        if [[ $ppid == 1 ]]; then
            kill -TERM "${key%%:*}" 2>/dev/null || true
        fi
    done <<<"$leaks"
    sleep 2
    while read -r key ppid uid comm; do
        if [[ $ppid == 1 ]] && kill -0 "${key%%:*}" 2>/dev/null; then
            kill -KILL "${key%%:*}" 2>/dev/null || true
        fi
    done <<<"$leaks"
    exit 1
fi

# Report the unittest summary line, not whatever stray output (a probe's bus
# teardown message, say) happens to be the log's last line.
if ! grep -E '^(Ran [0-9]+ tests|OK|FAILED)' "$SUITE_LOG" | tail -2 >&2; then
    tail -1 "$SUITE_LOG" >&2
fi