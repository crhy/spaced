#!/bin/bash
# Issue #601 release-gate step: 40 logins on a private dummy display with the
# candidate repository's Compiz, mate-panel and Brhysk Menu packages
# (REPO_DIR/dists/spaced). Every login must come up with six applets and none
# broken, and each line proves by checksum that the candidate's Compiz and
# brisk-menu binaries were the ones running.
# xserver-xorg-video-dummy is fetched from Devuan ceres; nothing here touches
# DISPLAY :0. About six minutes for 40 logins.
#
# Usage: panel-logins.sh CANDIDATE_REPO_DIR
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
REPO=${1:?Usage: panel-logins.sh CANDIDATE_REPO_DIR}
REPO=$(realpath "$REPO")
COUNT=${PANEL_LOGINS:-40}
N=${PANEL_LOGIN_DISPLAY:-97}
W=$ROOT/build/panel-logins
rm -rf "$W"
mkdir -p "$W/root" "$W/log" "$W/work" "$W/devuan"
export LOGDIR=$W/log

fetch_deb() { # <url-or-path> <dest>
    local src=$1 dest=$2
    case $src in
        http://*|https://*) curl -fsL "$src" -o "$dest" ;;
        /*) cp "$src" "$dest" ;;
        *) cp "$REPO/$src" "$dest" ;;
    esac
}

index_version() { # <index-file> <package> <field>
    awk -v want="$2" -v field="$3" '
        $1 == "Package:" { pkg = $2 }
        $1 == field ":" && pkg == want { print $2; exit }' "$1"
}

newest_file() { # <index-file> <package>: a repository keeps older versions too
    local best='' file='' version path
    while read -r version path; do
        if [[ -z $best ]] || dpkg --compare-versions "$version" gt "$best"; then
            best=$version file=$path
        fi
    done < <(awk -v want="$2" '
        function flush() { if (pkg == want) print ver, name; pkg = ver = name = "" }
        /^$/ { flush() }
        $1 == "Package:" { pkg = $2 }
        $1 == "Version:" { ver = $2 }
        $1 == "Filename:" { name = $2 }
        END { flush() }' "$1")
    printf '%s\n' "$file"
}

# The dummy driver from Devuan ceres (the host may not have it).
ceres_index=$W/log/ceres-Packages
if [[ -f $REPO/../devuan-Packages ]]; then
    cp "$REPO/../devuan-Packages" "$ceres_index"
else
    curl -fsL http://deb.devuan.org/merged/dists/ceres/main/binary-amd64/Packages.xz |
        xz -dc > "$ceres_index" || { echo "cannot fetch the ceres package index" >&2; exit 2; }
fi
dummy_file=$(index_version "$ceres_index" xserver-xorg-video-dummy Filename)
[[ -n $dummy_file ]] || { echo "xserver-xorg-video-dummy not in ceres" >&2; exit 2; }
curl -fsL "http://deb.devuan.org/merged/$dummy_file" -o "$W/log/dummy.deb" ||
    { echo "cannot download $dummy_file" >&2; exit 2; }
dpkg-deb -x "$W/log/dummy.deb" "$W/devuan"
DUMMY_MODULES=$W/devuan/usr/lib/xorg/modules
[[ -f $DUMMY_MODULES/drivers/dummy_drv.so ]] || { echo "dummy_drv.so not extracted" >&2; exit 2; }

# The candidate desktop packages from the release repository.
index=$REPO/dists/spaced/main/binary-amd64/Packages
[[ -f $index ]] || index=$index.gz
[[ -f $index ]] || { echo "no Packages index in $REPO" >&2; exit 2; }
case $index in
    *.gz) index_cmd=(gzip -dc "$index") ;;
    *) index_cmd=(cat "$index") ;;
esac
"${index_cmd[@]}" > "$W/log/candidate-Packages"
candidate=$W/log/candidate-Packages
for pkg in compiz-core compiz-gnome compiz-mate libdecoration0t64 compiz-plugins compiz-plugins-main mate-panel mate-panel-common \
         libmate-panel-applet-4-1 gir1.2-matepanelapplet-4.0 mate-applet-brisk-menu; do
    file=$(newest_file "$candidate" "$pkg")
    [[ -n $file ]] || { echo "candidate repository has no $pkg" >&2; exit 2; }
    fetch_deb "$file" "$W/log/$pkg.deb"
    dpkg-deb -x "$W/log/$pkg.deb" "$W/root"
done
CANDIDATE_BIN=$W/root/usr/bin/compiz
[[ -x $CANDIDATE_BIN ]] || { echo "compiz binary not in compiz-core" >&2; exit 2; }
EXPECTED=$(sha256sum "$CANDIDATE_BIN" | cut -c1-8)

# The menu under test is the candidate's Brhysk Menu binary. Its applet file
# and dbus service ride in the user data dir (which takes precedence over the
# installed system), the service Exec is pointed at the candidate binary, and
# its schema is compiled beside the system's so the new string dark-theme is
# the one gsettings reads.
BRISK_DIR=$W/root/usr/lib/x86_64-linux-gnu/brisk-menu
[[ -x $BRISK_DIR/brisk-menu ]] || { echo "brisk-menu binary not in mate-applet-brisk-menu" >&2; exit 2; }
EXPECTED_BRISK=$(sha256sum "$BRISK_DIR/brisk-menu" | cut -c1-8)
SVC=$W/root/usr/share/dbus-1/services/org.mate.panel.applet.BriskMenuFactory.service
[[ -f $SVC ]] || { echo "brisk dbus service not in mate-applet-brisk-menu" >&2; exit 2; }
sed -i "s|^Exec=.*|Exec=$BRISK_DIR/brisk-menu|" "$SVC"
SCHEMAS=$W/root/usr/share/glib-2.0/schemas
mkdir -p "$SCHEMAS"
# The candidate's schema xml is already in $SCHEMAS from the deb; keep it aside
# while the system's schemas are copied in, then restore it so the candidate's
# new schema wins over the installed system's old one.
mv "$SCHEMAS/com.solus-project.brisk-menu.gschema.xml" "$W/log/brisk-schema.xml"
cp -a /usr/share/glib-2.0/schemas/. "$SCHEMAS/" 2>/dev/null || true
mv "$W/log/brisk-schema.xml" "$SCHEMAS/com.solus-project.brisk-menu.gschema.xml"
glib-compile-schemas "$SCHEMAS"
export XDG_DATA_DIRS=$W/root/usr/share${XDG_DATA_DIRS:+:$XDG_DATA_DIRS}
export GSETTINGS_SCHEMA_DIR=$SCHEMAS

export DUMMY_MODULES
"$ROOT/scripts/tests/panel-race/start-dummy-xorg.sh" "$N" > "$W/log/xorg.out" 2>&1 &
X=$!
for _ in $(seq 40); do DISPLAY=:$N xdpyinfo >/dev/null 2>&1 && break; sleep 0.25; done
DISPLAY=:$N xdpyinfo >/dev/null 2>&1 || { echo "dummy Xorg :$N did not start" >&2; exit 2; }
DISPLAY=:$N xrandr --addmode DUMMY0 3840x2160 2>/dev/null
DISPLAY=:$N xrandr --addmode DUMMY0 1920x1080 2>/dev/null

export LD_LIBRARY_PATH=$W/root/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
export PATH=$W/root/usr/bin:$PATH
: > "$W/log/results.txt"
for i in $(seq "$COUNT"); do
    rm -f "$W/log/proof$N"
    ( sleep 5
      { for c in $(pgrep -x compiz); do
            tr '\0' '\n' < "/proc/$c/environ" 2>/dev/null | grep -qx "DISPLAY=:$N" &&
                { sha256sum "/proc/$c/exe" | cut -c1-8;
                  grep -c '/compiz/.*\.so' "/proc/$c/maps"; } | tr '\n' ' '
        done
        for b in $(pgrep -x brisk-menu); do
            tr '\0' '\n' < "/proc/$b/environ" 2>/dev/null | grep -qx "DISPLAY=:$N" &&
                sha256sum "/proc/$b/exe" | cut -c1-8 | tr '\n' ' '
        done
      } > "$W/log/proof$N" ) &
    d=$(python3 -c "import random; print(round(random.uniform(0.3,4.0),2))")
    line=$(WORK=$W/work PROFILE=bigboy \
        COMPIZ_PROFILE_DIR=$ROOT/scripts/tests/panel-race/compiz-profile \
        COMPIZ_BIN=$CANDIDATE_BIN PANEL_LIBS=$W/root/usr/lib/x86_64-linux-gnu \
        SETTLE=6 "$ROOT/scripts/tests/panel-race/login-trial.sh" "$N" "$d" 2>/dev/null | tail -1)
    proof=$(tr -s ' ' '\n' < "$W/log/proof$N" 2>/dev/null | paste -sd, -)
    echo "$i delay=$d $line compiz=$proof" >> "$W/log/results.txt"
done
kill $X 2>/dev/null

fail=0
while read -r line; do
    proof_field=$(printf '%s' "$line" | awk '{for(i=1;i<=NF;i++) if($i ~ /^compiz=/) print substr($i,8)}')
    ran=$(printf '%s' "$proof_field" | cut -d, -f1)
    brisk=$(printf '%s' "$proof_field" | cut -d, -f3)
    parts=$(printf '%s' "$line" | grep -o 'parts=[0-9]*' | cut -d= -f2)
    broken=$(printf '%s' "$line" | grep -o 'broken=[0-9]*' | cut -d= -f2)
    if [[ $parts != 6 || $broken != 0 || $ran != "$EXPECTED" || $brisk != "$EXPECTED_BRISK" ]]; then
        echo "FAIL: $line"
        fail=1
    fi
done < "$W/log/results.txt"
if (( fail )); then
    echo "panel-logins: FAIL (expected compiz $EXPECTED, brisk $EXPECTED_BRISK, 6 applets, 0 broken; see $W/log/results.txt)"
    exit 1
fi
echo "panel-logins: PASS ($COUNT logins, compiz $EXPECTED, brisk $EXPECTED_BRISK, 6 applets, 0 broken)"