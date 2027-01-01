"""Row a07-14: every rebuild script removes its mktemp source tree on exit.

Each scripts/iso/build-*.sh unpacks a pinned source under
"$OUTPUT/source.XXXXXXXX". Before this row every rebuild left the full
extracted tree (and for xorg-server a second check tree) under build/, which
slowed later builds and confused disk accounting. The artifacts are copied to
"$OUTPUT/artifacts" first, so a --build run may delete the tree when it ends;
--prepare-only keeps it because its documented job is to leave the prepared
source behind for inspection (patches/*/README.md).

The harness runs each real script against a throwaway repo copy with stubbed
curl, sha256sum, dpkg-source, dpkg-buildpackage, dpkg-checkbuilddeps, patch
and meson tools; no network, no real package build.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ('marco', 'caja', 'compiz', 'compiz-plugins-main', 'elogind',
           'mate-control-center', 'brisk-menu', 'xorg-server')

STUBS = {
    'curl': """#!/bin/sh
while [ $# -gt 0 ]; do
    case "$1" in
        -o) shift; touch "$1" ;;
    esac
    shift
done
""",
    # Read the piped list like the real tool: leaving it unread gives the
    # script's printf a broken pipe now and then, and pipefail makes it fatal.
    'sha256sum': """#!/bin/sh
for arg; do
    case "$arg" in -*) ;; *) exit 0 ;; esac
done
cat > /dev/null
""",
    # The Brisk Menu build fetches its MATE development packages with
    # apt-get download when they are not system-installed. The hermetic user
    # namespace cannot run apt's http method (the _apt privilege drop fails),
    # so the stub lays down real minimal debs the script can unpack.
    'apt-get': """#!/bin/sh
case "$1" in
    download)
        shift
        ma=$(dpkg-architecture -qDEB_HOST_MULTIARCH 2>/dev/null || echo x86_64-linux-gnu)
        for pkg in "$@"; do
            d=$(mktemp -d)
            mkdir -p "$d/DEBIAN" "$d/usr/lib/$ma/pkgconfig"
            printf 'Package: %s\\nVersion: 0\\nArchitecture: amd64\\nMaintainer: stub\\nDescription: stub\\n' "$pkg" > "$d/DEBIAN/control"
            printf '2.0\\n' > "$d/debian-binary"
            printf 'prefix=/usr\\nName: %s\\nDescription: stub\\n' "$pkg" > "$d/usr/lib/$ma/pkgconfig/$pkg.pc"
            ( cd "$d/DEBIAN" && tar -czf ../control.tar.gz . )
            ( cd "$d" && tar -czf data.tar.gz usr && ar r "$pkg.deb" debian-binary control.tar.gz data.tar.gz )
            mv "$d/$pkg.deb" .
            rm -rf "$d"
        done
        ;;
esac
exit 0
""",
    'dpkg-checkbuilddeps': """#!/bin/sh
exit 0
""",
    'patch': """#!/bin/sh
exit 0
""",
    'meson': """#!/bin/sh
exit 0
""",
    'ninja': """#!/bin/sh
if [ "${SPACED_TEST_FAIL_BUILD:-0}" = 1 ]; then
    exit 1
fi
exit 0
""",
    'dpkg-source': """#!/bin/sh
case "$1" in
    --no-check)
        dest="$4"
        mkdir -p "$dest/debian/patches"
        printf 'stub source\\n' > "$dest/debian/changelog"
        case "$dest" in
            *mate-control-center*)
                printf 'usr/share/mate-time-admin/\\n' > "$dest/debian/mate-control-center-common.install"
                ;;
        esac
        case "$dest" in
            *xorg-server*)
                printf 'spaced-dummy.patch\\n' > "$dest/debian/patches/series"
                printf 'stub patch\\n' > "$dest/debian/patches/spaced-dummy.patch"
                mkdir -p "$dest/miext/damage"
                if [ "${SPACED_TEST_DAMAGED:-0}" = 1 ]; then
                    printf 'struct DamageRec { int pListHead; };\\n' > "$dest/miext/damage/damagestr.h"
                else
                    printf 'struct DamageRec { int tail; };\\n' > "$dest/miext/damage/damagestr.h"
                fi
                ;;
        esac
        ;;
    --before-build)
        exit 0
        ;;
    -b)
        exit 0
        ;;
esac
exit 0
""",
    # The Brhysk Menu comes from its own repository. The test has no network, so
    # a small tree stands for the clone; only the checked out commit is real.
    'git': """#!/bin/sh
case "$1" in
    clone)
        mkdir -p "$3/.git" "$3/subprojects/translations"
        touch "$3/subprojects/translations/meson.build"
        ;;
    -C)
        case "$3" in
            checkout) echo "$5" > "$2/.git/HEAD" ;;
            rev-parse) cat "$2/.git/HEAD" ;;
        esac
        ;;
esac
""",
    'meson': """#!/bin/sh
case "$1" in
    setup) mkdir -p "$2" ;;
    install)
        ma=$(dpkg-architecture -qDEB_HOST_MULTIARCH)
        mkdir -p "$DESTDIR/usr/lib/$ma/brisk-menu"
        touch "$DESTDIR/usr/lib/$ma/brisk-menu/brisk-menu"
        ;;
esac
""",
    'ninja': """#!/bin/sh
exit "${SPACED_TEST_FAIL_BUILD:-0}"
""",
    'dpkg-buildpackage': """#!/bin/sh
if [ "${SPACED_TEST_FAIL_BUILD:-0}" = 1 ]; then
    exit 1
fi
case "$PWD" in
    *elogind*)
        mkdir -p build/meson-info
        python3 - "$PWD/build/meson-info/intro-tests.json" <<'PYEOF'
import json, sys
tests = [{"name": "test-login"}] + [{"name": f"test-{i}"} for i in range(271)]
with open(sys.argv[1], "w") as fh:
    json.dump(tests, fh)
PYEOF
        ;;
esac
cd ..
touch dummy.deb dummy.dsc dummy.changes dummy.buildinfo dummy.tar.xz
""",
}


def make_repo(temp, name):
    root = Path(temp) / f'repo-{name}'
    (root / 'scripts/iso').mkdir(parents=True)
    shutil.copy(ROOT / f'scripts/iso/build-{name}.sh', root / 'scripts/iso')
    shutil.copy(ROOT / 'scripts/calendar-version.sh', root / 'scripts')
    shutil.copy(ROOT / 'VERSION', root / 'VERSION')
    # brisk-menu builds from the fork, not from patches/.
    patches = ROOT / 'patches' / name
    if patches.is_dir():
        shutil.copytree(patches, root / 'patches' / name)
    return root


def run_build(root, name, mode, output, **env_extra):
    bin_dir = Path(root) / 'bin'
    bin_dir.mkdir(exist_ok=True)
    for tool, body in STUBS.items():
        path = bin_dir / tool
        path.write_text(body)
        path.chmod(0o755)
    env = dict(PATH=f'{bin_dir}:/usr/bin:/bin', HOME=str(root),
               PYTHONDONTWRITEBYTECODE='1')
    env.update(env_extra)
    return subprocess.run(
        ['bash', str(root / 'scripts/iso' / f'build-{name}.sh'), mode, str(output)],
        env=env, capture_output=True, text=True, timeout=300)


def source_trees(output):
    return sorted(p.name for p in Path(output).glob('source.*'))


def brisk_deb_name():
    release = subprocess.run([str(ROOT / 'scripts/calendar-version.sh'),
                              (ROOT / 'VERSION').read_text(encoding='utf-8').strip()],
                             capture_output=True, text=True, check=True).stdout.strip()
    return f'mate-applet-brisk-menu_0.7.0-1+spaced{release}_amd64.deb'


class BuildScriptCleanupTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def test_a_completed_build_removes_its_source_tree(self):
        for name in SCRIPTS:
            with self.subTest(script=name):
                root = make_repo(self._tmp.name, name)
                output = Path(self._tmp.name) / f'out-{name}'
                result = run_build(root, name, '--build', output)
                self.assertEqual(result.returncode, 0, result.stderr)
                artifact = (brisk_deb_name() if name == 'brisk-menu'
                            else 'dummy.deb')
                self.assertTrue((output / 'artifacts' / artifact).exists(),
                                f'{name} produced no {artifact}')
                self.assertEqual(source_trees(output), [],
                                 f'{name} left its source tree behind')
                self.assertFalse(list(Path(output).glob('check.*')),
                                 f'{name} left a check tree behind')

    def test_prepare_only_keeps_the_tree_for_inspection(self):
        for name in SCRIPTS:
            with self.subTest(script=name):
                root = make_repo(self._tmp.name, name)
                output = Path(self._tmp.name) / f'prep-{name}'
                result = run_build(root, name, '--prepare-only', output)
                self.assertEqual(result.returncode, 0, result.stderr)
                if name == 'brisk-menu':
                    # The fork build keeps its fixed source tree and names the
                    # prepared tree in prepared-source instead of source.*.
                    self.assertTrue((output / 'prepared-source').is_file(),
                                    f'{name} --prepare-only must keep its tree')
                else:
                    self.assertEqual(len(source_trees(output)), 1,
                                     f'{name} --prepare-only must keep its tree')

    def test_a_failed_build_removes_its_source_tree(self):
        for name in SCRIPTS:
            with self.subTest(script=name):
                root = make_repo(self._tmp.name, name)
                output = Path(self._tmp.name) / f'fail-{name}'
                result = run_build(root, name, '--build', output,
                                   SPACED_TEST_FAIL_BUILD='1')
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(source_trees(output), [],
                                 f'{name} leaked its tree after a failed build')

    def test_the_xorg_check_tree_dies_with_a_failed_patch_check(self):
        root = make_repo(self._tmp.name, 'xorg-server')
        output = Path(self._tmp.name) / 'out-xorg-damaged'
        result = run_build(root, 'xorg-server', '--build', output,
                           SPACED_TEST_DAMAGED='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('pListHead', result.stderr)
        self.assertEqual(source_trees(output), [])
        self.assertFalse(list(Path(output).glob('check.*')))


if __name__ == '__main__':
    unittest.main()