#!/bin/bash
# Prune old package revisions from a Spaced Linux APT repository checkout.
#
# The repository (crhy/spaced-apt, served via GitHub Pages) keeps every
# published revision forever unless pruned, because build-apt-repo.sh only
# adds files and regenerates the signed indexes. This script selects the
# superseded .deb and component source files for deletion.
#
# Usage: bash scripts/prune-apt-repo.sh [--keep N] [--protect PATTERN] [--apply] <repo-dir>
#
#   --keep N   Keep the newest N versions per package/arch (default 2).
#   --protect  Repeatable. PATTERN is a package-name glob keeping every
#              version of the matched packages, or NAME=VERSION keeping
#              that exact version. Extra protected entries on top of the
#              newest spaced-meta's own exact pins, for the pins the
#              packages still to be staged declare (see make apt-repo).
#   --apply    Actually delete. Without it, this is a dry run that only
#              prints which files would be deleted and the bytes freed.
#
# Policy per suite (dists/<suite>/main/binary-amd64):
#   - Group .debs by package name and architecture, order versions with
#     `dpkg --compare-versions`, keep the newest N.
#   - Never delete a version pinned by an exact "(= X)" dependency of the
#     newest spaced-meta in that suite.
#   - In dists/<suite>/main/source, keep each pruned component's source set
#     (dsc, orig tarball, debian tarball or diff) whose version matches a
#     kept binary version of that component (see PRUNED_SOURCES below).
#
# This script never regenerates or signs the indexes. Run
# scripts/build-apt-repo.sh afterwards to regenerate and re-sign them.
set -euo pipefail

KEEP=2
APPLY=0
REPO=""
PROTECT_PATTERNS=()

usage() {
    echo "Usage: bash scripts/prune-apt-repo.sh [--keep N] [--protect PATTERN] [--apply] <repo-dir>" >&2
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --keep)
            KEEP="${2:?Missing value for --keep}"
            shift 2
            ;;
        --keep=*)
            KEEP="${1#--keep=}"
            shift
            ;;
        --protect)
            PROTECT_PATTERNS+=("${2:?Missing value for --protect}")
            shift 2
            ;;
        --protect=*)
            PROTECT_PATTERNS+=("${1#--protect=}")
            shift
            ;;
        --apply)
            APPLY=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --)
            shift
            break
            ;;
        -*)
            echo "Unknown option: $1" >&2
            usage
            exit 2
            ;;
        *)
            if [[ -n "$REPO" ]]; then
                echo "Too many arguments (expected one <repo-dir>)" >&2
                usage
                exit 2
            fi
            REPO="$1"
            shift
            ;;
    esac
done

if [[ -z "$REPO" ]]; then
    usage
    exit 2
fi
if ! [[ "$KEEP" =~ ^[0-9]+$ ]] || [[ "$KEEP" -lt 1 ]]; then
    echo "Error: --keep must be a positive integer (got '${KEEP}')" >&2
    exit 2
fi
if [[ ! -d "$REPO/dists" ]]; then
    echo "Error: $REPO/dists is missing; not a Spaced APT repository checkout" >&2
    exit 1
fi

# Refuse to prune a dirty checkout so a deleted file can always be traced
# back to a clean, committed repository state. Only the given directory
# itself counts: being nested inside some other repository (for example a
# developer worktree) must not trigger this refusal.
if [[ -e "$REPO/.git" ]]; then
    if [[ -n "$(git -C "$REPO" status --porcelain)" ]]; then
        echo "Error: $REPO has uncommitted git changes; commit or stash them first" >&2
        exit 1
    fi
fi

trim() {
    local value="$1"
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%"${value##*[![:space:]]}"}"
    printf '%s' "$value"
}

# version_gt A B: true when Debian version A is strictly newer than B.
version_gt() {
    dpkg --compare-versions "$1" gt "$2"
}

version_eq() {
    dpkg --compare-versions "$1" eq "$2"
}

# is_pinned PKG VER PIN_ENTRY...: true when PKG=VER matches an exact pin.
# Each pin entry is stored as "package|version".
is_pinned() {
    local pkg="$1" ver="$2" entry pin_pkg pin_ver
    shift 2
    for entry in "$@"; do
        pin_pkg="${entry%%|*}"
        pin_ver="${entry#*|}"
        if [[ "$pkg" == "$pin_pkg" ]] && version_eq "$ver" "$pin_ver"; then
            return 0
        fi
    done
    return 1
}

# is_protected PKG VER: true when PKG=VER matches one of the --protect
# patterns. A pattern is either a package-name glob (every version of the
# matched packages is protected) or NAME=VERSION (only that exact version,
# with NAME globbed against the package name).
is_protected() {
    local pkg="$1" ver="$2" pattern pat_pkg pat_ver
    for pattern in "${PROTECT_PATTERNS[@]}"; do
        if [[ "$pattern" == *=* ]]; then
            pat_pkg="${pattern%%=*}"
            pat_ver="${pattern#*=}"
        else
            pat_pkg="$pattern"
            pat_ver=""
        fi
        # Unquoted right-hand side: the pattern is a glob.
        # shellcheck disable=SC2053  # the right-hand side is an intentional glob pattern
        [[ "$pkg" == $pat_pkg ]] || continue
        if [[ -z "$pat_ver" ]] || version_eq "$ver" "$pat_ver"; then
            return 0
        fi
    done
    return 1
}

# Source components whose archives are pruned alongside their superseded
# binaries, mirroring the component artifact dirs scripts/build-apt-repo.sh
# stages. Each entry is "<source package> <binary package> ..."; a
# component's source set is kept only while one of its own binaries is kept,
# and a binary never has to be named after its source (brisk-menu ships
# mate-applet-brisk-menu, xorg-server ships xserver-* and friends).
PRUNED_SOURCES=(
    "marco marco marco-common libmarco-private2"
    "compiz compiz compiz-core compiz-gnome compiz-mate compiz-plugins libdecoration0t64"
    "compiz-plugins-main compiz-plugins-main"
    "caja caja caja-common libcaja-extension1 gir1.2-caja-2.0"
    "elogind elogind libelogind0 libelogind-compat libpam-elogind"
    "brisk-menu mate-applet-brisk-menu"
    "glycin libglycin-2-0 glycin-loaders glycin-thumbnailers libglycin-2-dev gir1.2-gly-2 libglycin-gtk4-2-0 libglycin-gtk4-2-dev gir1.2-glygtk4-2"
    "libmatekbd libmatekbd4 libmatekbd-common libmatekbd-dev gir1.2-matekbd-1.0"
    "mate-media mate-media mate-media-common"
    "mate-user-admin mate-user-admin"
    "mate-control-center mate-control-center mate-control-center-common"
    "xorg-server xserver-common xserver-xorg-core xserver-xorg-dev xserver-xorg-legacy xvfb xnest xserver-xephyr xorg-server-source"
)

# source_component_for_pkg PKG: print the pruned source component shipping
# PKG, or return 1 when PKG belongs to no pruned component.
source_component_for_pkg() {
    local pkg="$1" entry name bin
    for entry in "${PRUNED_SOURCES[@]}"; do
        name="${entry%% *}"
        for bin in ${entry#* }; do
            if [[ "$bin" == "$pkg" ]]; then
                printf '%s' "$name"
                return 0
            fi
        done
    done
    return 1
}

# is_pruned_source_name NAME: true when NAME is one of the pruned source
# package names.
is_pruned_source_name() {
    local name="$1" entry
    for entry in "${PRUNED_SOURCES[@]}"; do
        if [[ "${entry%% *}" == "$name" ]]; then
            return 0
        fi
    done
    return 1
}

DELETE_LIST=()
TOTAL_BYTES=0

suites_found=0
for bindir in "$REPO"/dists/*/main/binary-amd64; do
    [[ -d "$bindir" ]] || continue
    suite="${bindir%/main/binary-amd64}"
    suite="${suite##*/dists/}"
    suites_found=$((suites_found + 1))

    # Group .debs by package name and architecture.
    declare -A group_entries=()
    declare -A group_pkg=()
    shopt -s nullglob
    deb_files=("$bindir"/*.deb)
    shopt -u nullglob
    for deb in "${deb_files[@]}"; do
        pkg="$(dpkg-deb -f "$deb" Package)"
        ver="$(dpkg-deb -f "$deb" Version)"
        arch="$(dpkg-deb -f "$deb" Architecture)"
        key="${pkg}__${arch}"
        group_pkg["$key"]="$pkg"
        group_entries["$key"]+="${ver}"$'\t'"${deb}"$'\n'
    done

    # Find the newest spaced-meta in this suite; its exact pins protect
    # older revisions that installed systems still resolve.
    newest_meta=""
    newest_meta_ver=""
    for key in "${!group_pkg[@]}"; do
        [[ "${group_pkg[$key]}" == "spaced-meta" ]] || continue
        while IFS=$'\t' read -r ver file; do
            [[ -n "${ver:-}" ]] || continue
            if [[ -z "$newest_meta_ver" ]] || version_gt "$ver" "$newest_meta_ver"; then
                newest_meta_ver="$ver"
                newest_meta="$file"
            fi
        done <<< "${group_entries[$key]}"
    done
    if [[ -z "$newest_meta" ]]; then
        echo "Error: suite '$suite' has no spaced-meta package; refusing to prune" >&2
        exit 1
    fi

    # Collect exact "(= X)" pins from the newest spaced-meta's Depends.
    pins=()
    depends="$(dpkg-deb -f "$newest_meta" Depends || true)"
    while IFS= read -r dep; do
        dep="$(trim "$dep")"
        [[ -n "$dep" ]] || continue
        if [[ "$dep" == *"("*")"* ]]; then
            inner="${dep#*(}"
            inner="${inner%%)*}"
            inner_trimmed="$(trim "$inner")"
            # An exact pin starts with "=" but not "==" (">="/"<=" start
            # with ">" or "<", so they never match this branch).
            if [[ "$inner_trimmed" == "="* && "$inner_trimmed" != "=="* ]]; then
                pin_ver="$(trim "${inner_trimmed#=}")"
                pin_pkg="$(trim "${dep%%(*}")"
                if [[ -n "$pin_pkg" && -n "$pin_ver" ]]; then
                    pins+=("${pin_pkg}|${pin_ver}")
                fi
            fi
        fi
    done <<< "$(tr ',' '\n' <<< "$depends")"

    # Keep the newest KEEP versions per group; pin-protected versions
    # survive even when they fall outside the newest N. The kept versions
    # of each pruned component's binaries drive that component's source
    # retention below.
    declare -A kept_versions=()
    for key in "${!group_pkg[@]}"; do
        pkg="${group_pkg[$key]}"
        # Sort this group's versions newest-first with dpkg ordering
        # (never sort -V; Debian revisions such as 9.26-1 vs 9.26.1-6
        # and 1.26.2-6+spaced9.26.1 need dpkg semantics).
        sorted_vers=()
        sorted_files=()
        while IFS=$'\t' read -r ver file; do
            [[ -n "${ver:-}" ]] || continue
            inserted=0
            for ((i = 0; i < ${#sorted_vers[@]}; i++)); do
                if version_gt "$ver" "${sorted_vers[$i]}"; then
                    sorted_vers=("${sorted_vers[@]:0:$i}" "$ver" "${sorted_vers[@]:$i}")
                    sorted_files=("${sorted_files[@]:0:$i}" "$file" "${sorted_files[@]:$i}")
                    inserted=1
                    break
                fi
            done
            if [[ "$inserted" -eq 0 ]]; then
                sorted_vers+=("$ver")
                sorted_files+=("$file")
            fi
        done <<< "${group_entries[$key]}"
        for ((i = 0; i < ${#sorted_vers[@]}; i++)); do
            if [[ "$i" -lt "$KEEP" ]]; then
                comp="$(source_component_for_pkg "$pkg" || true)"
                if [[ -n "$comp" ]]; then
                    kept_versions["$comp"]+="${sorted_vers[$i]}"$'\n'
                fi
                continue
            fi
            if is_pinned "$pkg" "${sorted_vers[$i]}" "${pins[@]}" \
                || is_protected "$pkg" "${sorted_vers[$i]}"; then
                comp="$(source_component_for_pkg "$pkg" || true)"
                if [[ -n "$comp" ]]; then
                    kept_versions["$comp"]+="${sorted_vers[$i]}"$'\n'
                fi
                continue
            fi
            DELETE_LIST+=("${sorted_files[$i]}")
        done
    done

    # Prune superseded source archives of every pruned component: a source
    # set is kept while its version still matches a kept binary version of
    # that component, the same way Marco's sources were matched before. The
    # orig tarball carries the upstream version, so it survives any Debian
    # revision built from it; the .dsc, .debian.tar.* and .diff.gz names
    # carry the full Debian revision. Only the source archives are
    # candidates; the generated Sources index files are left alone for
    # build-apt-repo.sh to regenerate.
    srcdir="$REPO/dists/$suite/main/source"
    [[ -d "$srcdir" ]] || continue
    shopt -s nullglob
    source_files=("$srcdir"/*.dsc "$srcdir"/*.orig.tar.* "$srcdir"/*.debian.tar.* "$srcdir"/*.diff.gz)
    shopt -u nullglob
    for src in "${source_files[@]}"; do
        [[ -f "$src" ]] || continue
        base="${src##*/}"
        srcname="${base%%_*}"
        is_pruned_source_name "$srcname" || continue
        # Deb versions may carry an epoch (compiz, xorg-server); the source
        # archive names never do, so compare against the epoch-free form.
        if [[ "$base" == *.orig.tar.* ]]; then
            uver="${base#*_}"
            uver="${uver%.orig.tar.*}"
            keep_src=0
            while IFS= read -r kv; do
                [[ -n "$kv" ]] || continue
                kv="${kv#*:}"
                case "$kv" in
                    "$uver"|"$uver"-*)
                        keep_src=1
                        break
                        ;;
                esac
            done <<< "${kept_versions[$srcname]:-}"
        else
            if [[ "$base" == *.debian.tar.* ]]; then
                fver="${base#*_}"
                fver="${fver%.debian.tar.*}"
            elif [[ "$base" == *.diff.gz ]]; then
                fver="${base#*_}"
                fver="${fver%.diff.gz}"
            else
                fver="${base#*_}"
                fver="${fver%.dsc}"
            fi
            keep_src=0
            while IFS= read -r kv; do
                [[ -n "$kv" ]] || continue
                if version_eq "$fver" "${kv#*:}"; then
                    keep_src=1
                    break
                fi
            done <<< "${kept_versions[$srcname]:-}"
        fi
        if [[ "$keep_src" -eq 0 ]]; then
            DELETE_LIST+=("$src")
        fi
    done
    unset group_entries group_pkg kept_versions
done

if [[ "$suites_found" -eq 0 ]]; then
    echo "No suite directories (dists/*/main/binary-amd64) found under $REPO; nothing to prune."
    echo "Reminder: run scripts/build-apt-repo.sh afterwards to regenerate and re-sign the indexes."
    exit 0
fi

if [[ "${#DELETE_LIST[@]}" -eq 0 ]]; then
    echo "Nothing to prune: newest $KEEP per package already satisfy the retention policy."
    echo "Reminder: run scripts/build-apt-repo.sh afterwards to regenerate and re-sign the indexes."
    exit 0
fi

# Sort the deletion list for stable, reviewable output.
mapfile -t DELETE_LIST < <(printf '%s\n' "${DELETE_LIST[@]}" | LC_ALL=C sort -u)

for file in "${DELETE_LIST[@]}"; do
    size="$(stat -c '%s' -- "$file")"
    TOTAL_BYTES=$((TOTAL_BYTES + size))
    if [[ "$APPLY" -eq 1 ]]; then
        echo "Deleting: $file (${size} bytes)"
    else
        echo "Would delete: $file (${size} bytes)"
    fi
done

if [[ "$APPLY" -eq 1 ]]; then
    for file in "${DELETE_LIST[@]}"; do
        rm -f -- "$file"
    done
    echo "Deleted ${#DELETE_LIST[@]} file(s), freed $TOTAL_BYTES bytes."
else
    echo "Dry run: ${#DELETE_LIST[@]} file(s) would be deleted, freeing $TOTAL_BYTES bytes."
fi

echo "Reminder: run scripts/build-apt-repo.sh afterwards to regenerate and re-sign the indexes."
