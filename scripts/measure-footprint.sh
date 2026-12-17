#!/bin/bash
# Measure an installed, idle Spaced Linux desktop and print one JSON report.
#
# This is the Spaced adaptation of the ErdOS 2 measurement (erd.sh/guide/2/
# benchmarks.html): boot the installed disk with the installation media
# detached, sign in to the desktop and close application windows, then run this
# script from a second console (ErdOS uses tty2 or a serial console). It settles
# for two minutes, reads MemTotal and MemAvailable from /proc/meminfo five
# times ten seconds apart, and reports the median of MemTotal - MemAvailable as
# the idle RAM. The disk figure is the used filesystem blocks on the root and
# EFI partitions, excluding swap and unallocated space. The JSON goes to
# stdout between FOOTPRINT-JSON-BEGIN/END markers; progress goes to stderr.
#
# The ISO figures are not measurable from inside the installed system, so the
# runner passes them in; pass them only when they were verified separately:
#   --iso-sha256 HEX  --iso-bytes N
# --git-rev and --label are recorded verbatim for provenance.
#
# Usage: measure-footprint.sh [--iso-sha256 HEX] [--iso-bytes N]
#                             [--git-rev STR] [--label STR]
#                             [--settle SECONDS] [--interval SECONDS]
set -u

SETTLE=120
INTERVAL=10
ISO_SHA256=''
ISO_BYTES=''
GIT_REV=''
LABEL=''

while [ $# -gt 0 ]; do
    case "$1" in
        --iso-sha256) ISO_SHA256=${2:?}; shift 2 ;;
        --iso-bytes)  ISO_BYTES=${2:?};  shift 2 ;;
        --git-rev)    GIT_REV=${2:?};    shift 2 ;;
        --label)      LABEL=${2:?};      shift 2 ;;
        --settle)     SETTLE=${2:?};     shift 2 ;;
        --interval)   INTERVAL=${2:?};   shift 2 ;;
        -h|--help)    sed -n '2,25p' "$0"; exit 0 ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
done

for value in "$SETTLE" "$INTERVAL"; do
    case "$value" in (''|*[!0-9]*) echo "numeric settings only: $value" >&2; exit 2 ;; esac
done

# Refuse to measure the live session: the report describes the installed disk.
if [ -e /run/live/medium ] || [ -e /lib/live/mount/medium ]; then
    echo "Boot the installed disk without live media before measuring." >&2
    exit 1
fi

json_escape() {
    # One JSON string body: backslash, quote, backtick (the report is emitted
    # through an unquoted heredoc), control characters escaped.
    local s=$1
    s=${s//\\/\\\\}
    s=${s//\"/\\\"}
    s=${s//\`/\\\`}
    s=${s//$'\n'/\\n}
    s=${s//$'\r'/\\r}
    s=${s//$'\t'/\\t}
    printf '%s' "$s"
}

uptime_seconds() { cut -d' ' -f1 /proc/uptime; }

meminfo_kib() {
    # $1: MemTotal or MemAvailable, in KiB.
    awk -v key="$1:" '$1 == key { print $2; exit }' /proc/meminfo
}

ready_uptime=$(uptime_seconds)

echo "Settling for ${SETTLE}s, then five samples ${INTERVAL}s apart..." >&2
sleep "$SETTLE"

samples=''
used_values=()
index=0
while [ "$index" -lt 5 ]; do
    total_kib=$(meminfo_kib MemTotal)
    available_kib=$(meminfo_kib MemAvailable)
    total_bytes=$((total_kib * 1024))
    available_bytes=$((available_kib * 1024))
    used_bytes=$((total_bytes - available_bytes))
    used_values+=("$used_bytes")
    sample=$(printf '{"uptime_seconds": %s, "mem_total_bytes": %d, "mem_available_bytes": %d, "used_bytes": %d}' \
        "$(uptime_seconds)" "$total_bytes" "$available_bytes" "$used_bytes")
    if [ "$index" -lt 4 ]; then
        samples+="$sample,"
        sleep "$INTERVAL"
    else
        samples+="$sample"
    fi
    index=$((index + 1))
done

ram_median=$(printf '%s\n' "${used_values[@]}" | sort -n | sed -n 3p)

filesystems=''
disk_used=0
for mount in / /boot/efi; do
    if [ "$mount" != / ] && ! grep -q " $mount " /proc/mounts; then
        continue
    fi
    read -r used size < <(df -B1 --output=used,size "$mount" | tail -n 1)
    disk_used=$((disk_used + used))
    entry=$(printf '{"mount": "%s", "used_bytes": %d, "filesystem_bytes": %d}' "$mount" "$used" "$size")
    if [ -n "$filesystems" ]; then
        filesystems+=", $entry"
    else
        filesystems="$entry"
    fi
done

processes=$(ps -eo comm,rss --sort=-rss)
package_count=$(dpkg -l 2>/dev/null | awk '$1 == "ii" { n++ } END { print n + 0 }')
package_sizes=$(dpkg-query -W -f='${db:Status-Status}|${Package}|${Installed-Size}\n' 2>/dev/null \
    | awk -F'|' '$1 == "installed" { print $2 " " $3 }' | sort -k2 -rn | head -n 30)
service_state=''
# service name -> the process name its daemon actually runs as.
for service in NetworkManager bluetooth chrony ssh lightdm; do
    case "$service" in
        bluetooth) process=bluetoothd ;;
        chrony) process=chronyd ;;
        ssh) process=sshd ;;
        *) process=$service ;;
    esac
    enabled=no
    running=no
    if compgen -G "/etc/rc2.d/S*${service}" >/dev/null 2>&1; then
        enabled=yes
    fi
    if pgrep -x "$process" >/dev/null 2>&1; then
        running=yes
    fi
    entry=$(printf '"%s": {"enabled": "%s", "running": "%s"}' "$service" "$enabled" "$running")
    if [ -n "$service_state" ]; then
        service_state+=", $entry"
    else
        service_state="$entry"
    fi
done

apt_indexes=no
if compgen -G '/var/lib/apt/lists/*Packages*' >/dev/null 2>&1; then
    apt_indexes=yes
fi
apt_indexes_json=false
[ "$apt_indexes" = yes ] && apt_indexes_json=true

release=$( . /usr/lib/os-release 2>/dev/null; printf '%s %s' "${VERSION:-unknown}" "${PRETTY_NAME:-Spaced Linux}" )
kernel=$(uname -r)
uefi=false
[ -d /sys/firmware/efi ] && uefi=true
sampler_sha256=$(sha256sum "$0" | cut -d' ' -f1)
swap_state=$(cat /proc/swaps | tr '\n' ';' | sed 's/;$//')

iso_json=''
if [ -n "$ISO_SHA256$ISO_BYTES" ]; then
    iso_json=$(printf '"iso": {"sha256": "%s", "bytes": %s},' \
        "$(json_escape "$ISO_SHA256")" "${ISO_BYTES:-0}")
fi
provenance_json=''
if [ -n "$GIT_REV$LABEL" ]; then
    provenance_json=$(printf '"provenance": {"git_rev": "%s", "label": "%s"},' \
        "$(json_escape "$GIT_REV")" "$(json_escape "$LABEL")")
fi

echo "FOOTPRINT-JSON-BEGIN"
cat <<EOF
{
  ${provenance_json}${iso_json}
  "kernel": "$(json_escape "$kernel")",
  "uefi": $uefi,
  "desktop_ready_uptime_seconds": $ready_uptime,
  "settle_seconds": $SETTLE,
  "sample_interval_seconds": $INTERVAL,
  "ram_definition": "MemTotal - MemAvailable",
  "ram_samples": [$samples],
  "ram_median_bytes": $ram_median,
  "filesystems": [$filesystems],
  "disk_used_bytes": $disk_used,
  "disk_definition": "Used filesystem blocks on root and EFI; excludes swap and unallocated space",
  "swap_proc_kib": "$(json_escape "$swap_state")",
  "service_state": {$service_state},
  "processes": "$(json_escape "$processes")",
  "package_count": $package_count,
  "package_installed_sizes_kib_top30": "$(json_escape "$package_sizes")",
  "apt_indexes_present": $apt_indexes_json,
  "release": "$(json_escape "$release")",
  "sampler": "scripts/measure-footprint.sh",
  "sampler_sha256": "$(json_escape "$sampler_sha256")"
}
EOF
echo "FOOTPRINT-JSON-END"