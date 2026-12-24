"""Issue #526: files in /etc become conffiles without losing or freezing anything.

A real dpkg upgrades a fixture package in a throwaway root, with the real preinst,
postinst and postrm blocks. The old version declares no conffiles, like 12.26.3.
"""
import re
import unittest
from pathlib import Path

import test_settings_conffiles as base

DEBIAN = base.PKG_DEBIAN
FILES = {'/etc/default/unedited': 'old\n', '/etc/default/edited': 'old\n', '/etc/default/same': 'x\n'}


def block(name, start, end):
    text = (DEBIAN / name).read_text()
    match = re.search(re.escape(start) + r'.*?' + re.escape(end), text, re.S)
    assert match, (name, start)
    return '#!/bin/sh\nset -e\n' + match.group(0) + '\nexit 0\n'


class TakeoverTests(base.ConffileUpgradeBehaviourTests):
    test_declared_conffile_keeps_the_admin_edit_across_an_upgrade = None

    def package(self, version, content, conffiles):
        stage = Path(self.work) / f'stage-{version}'
        (stage / 'DEBIAN').mkdir(parents=True)
        (stage / 'DEBIAN').chmod(0o755)
        (stage / 'DEBIAN/control').write_text(
            f'Package: spacedtakeover\nVersion: {version}\nArchitecture: all\n'
            'Maintainer: t <t@t.lan>\nDescription: fixture\n')
        for name, text in content.items():
            path = stage / name.lstrip('/')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        if conffiles:
            (stage / 'DEBIAN/conffiles').write_text(''.join(f'{n}\n' for n in content))
            for name, start, end in (
                    ('preinst', '# --- conffile takeover', '# --- end of conffile takeover ---'),
                    ('postinst', 'if [ -n "${2:-}" ]; then\n    rm -rf', '\nfi'),
                    ('postrm', 'if [ "${1:-}" = abort-upgrade ]', '\nfi')):
                script = stage / 'DEBIAN' / name
                script.write_text(block(name, start, end))
                script.chmod(0o755)
        deb = Path(self.work) / f'{version}.deb'
        base.subprocess.run(['dpkg-deb', '--root-owner-group', '--build', str(stage), str(deb)],
                            check=True, capture_output=True)
        return str(deb)

    def test_new_versions_go_in_and_edited_files_stay(self):
        old = self.package('1', FILES, False)
        new = self.package('2', {n: t.replace('old', 'new') for n, t in FILES.items()}, True)
        self.assertEqual(self._dpkg(['--install', old]).returncode, 0)
        etc = Path(self.root) / 'etc/default'
        (etc / 'edited').write_text('mine\n')
        result = self._dpkg(['--install', '--force-confdef', '--force-confold',
                             '--force-script-chrootless', new])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((etc / 'unedited').read_text(), 'new\n')
        self.assertEqual((etc / 'edited').read_text(), 'mine\n')
        self.assertEqual((etc / 'same').read_text(), 'x\n')
        self.assertFalse((Path(self.root) / 'var/lib/spaced-linux/conffile-takeover').exists())

    def test_an_aborted_upgrade_puts_every_file_back(self):
        old = self.package('1', FILES, False)
        new = self.package('2', {n: t.replace('old', 'new') for n, t in FILES.items()}, True)
        self.assertEqual(self._dpkg(['--install', old]).returncode, 0)
        # A path that another package owns makes the unpack fail after the preinst.
        blocker = self.package('9', {'/usr/share/taken': 'x'}, False)
        control = Path(self.work) / 'stage-9/DEBIAN/control'
        control.write_text(control.read_text().replace('spacedtakeover', 'blocker'))
        base.subprocess.run(['dpkg-deb', '--root-owner-group', '--build',
                             str(control.parents[1]), blocker], check=True, capture_output=True)
        self.assertEqual(self._dpkg(['--install', blocker]).returncode, 0)
        stage = Path(self.work) / 'stage-2'
        (stage / 'usr/share').mkdir(parents=True)
        (stage / 'usr/share/taken').write_text('y')
        base.subprocess.run(['dpkg-deb', '--root-owner-group', '--build', str(stage), new],
                            check=True, capture_output=True)
        self.assertNotEqual(self._dpkg(['--install', '--force-script-chrootless', new]).returncode, 0)
        for name, text in FILES.items():
            self.assertEqual((Path(self.root) / name.lstrip('/')).read_text(), text)

    def test_the_build_declares_every_file_in_etc(self):
        build = base.read(base.BUILD_SCRIPT)
        self.assertIn('> "$stage/DEBIAN/conffiles"', build)
        for path in ('etc/init.d', 'etc/kernel', 'etc/apt/apt.conf.d'):
            self.assertIn(f"! -path '{path}/*'", build)
        # The patched-package pin (issue #601) is a conffile; the init-system
        # pins stay ordinary files, so only those two are excluded.
        for path in ('etc/apt/preferences.d/spaced-init',
                     'etc/apt/preferences.d/spaced-xorg-abi'):
            self.assertIn(f"! -path '{path}'", build)


if __name__ == '__main__':
    unittest.main()
