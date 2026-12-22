"""crhy/spaced a02-8: the XDG_RUNTIME_DIR fallback used a predictable path
and never checked who owned it.

The old profile.d script fell back to /tmp/runtime-<uid>: another local user
could pre-create or symlink that directory and then receive the session's
PulseAudio, dconf and D-Bus files. libpam-elogind already provides
/run/user/<uid> for every PAM session, so the fallback now uses that path and
creates a missing directory with install -d -m 700, which fails on a
directory owned by someone else. The graphical session never reads
/etc/profile.d, so it gets the same logic through Xsession.d.
"""
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / 'overlays' / 'etc' / 'profile.d' / 'spaced-xdg-runtime.sh'
XSESSION = ROOT / 'overlays' / 'etc' / 'X11' / 'Xsession.d' / '10spaced-xdg-runtime'
BUILDER = ROOT / 'scripts' / 'iso' / 'build-local-packages.sh'


def source_profile(script, extra_env):
    env = {key: value for key, value in os.environ.items()
           if key != 'XDG_RUNTIME_DIR'}
    env.update(extra_env)
    return subprocess.run(
        ['sh', '-c', '. "$1"; printf %s "$XDG_RUNTIME_DIR"', 'sh', str(script)],
        env=env, text=True, capture_output=True, timeout=30)


class XdgRuntimeProfileTests(unittest.TestCase):
    def test_the_predictable_tmp_fallback_is_gone(self):
        text = PROFILE.read_text(encoding='utf-8')
        self.assertNotIn('/tmp/runtime-', text,
                         'the predictable /tmp fallback is still there (a02-8)')
        self.assertIn('/run/user/$(id -u)', text,
                      'the fallback no longer uses the elogind runtime path')
        self.assertIn('install -d -m 700', text,
                      'the fallback does not create the directory privately')

    def test_unset_falls_back_to_the_elogind_runtime_path(self):
        result = source_profile(PROFILE, {})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'/run/user/{os.getuid()}')

    def test_an_existing_setting_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_dir = Path(tmp) / 'runtime'
            runtime_dir.mkdir()
            result = source_profile(PROFILE, {'XDG_RUNTIME_DIR': str(runtime_dir)})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, str(runtime_dir))


@unittest.skipIf(os.getuid() == 0, 'a root run would chmod the host directories')
class InstallDDoesCheckOwnershipTests(unittest.TestCase):
    """The creation the profile script relies on refuses a foreign owner."""

    def test_foreign_owned_directory_is_refused(self):
        etc = Path('/etc')
        before = stat.S_IMODE(etc.stat().st_mode)
        result = subprocess.run(['install', '-d', '-m', '700', str(etc)],
                                text=True, capture_output=True, timeout=30)
        self.assertNotEqual(result.returncode, 0,
                            'install -d adopted a directory it does not own')
        self.assertEqual(stat.S_IMODE(etc.stat().st_mode), before,
                         'install -d changed a directory it does not own')

    def test_own_directory_is_normalised_to_700(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime_dir = Path(tmp) / 'runtime'
            runtime_dir.mkdir()
            runtime_dir.chmod(0o755)
            result = subprocess.run(['install', '-d', '-m', '700', str(runtime_dir)],
                                    text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(stat.S_IMODE(runtime_dir.stat().st_mode), 0o700)


class XdgRuntimeSessionWiringTests(unittest.TestCase):
    def test_graphical_session_sources_the_profile_script(self):
        self.assertTrue(XSESSION.is_file(),
                        'the graphical session never reads /etc/profile.d (a02-8)')
        text = XSESSION.read_text(encoding='utf-8')
        self.assertIn('. /etc/profile.d/spaced-xdg-runtime.sh', text,
                      'the X session does not load the XDG_RUNTIME_DIR logic')

    def test_the_new_paths_are_packaged_for_updates(self):
        text = BUILDER.read_text(encoding='utf-8')
        self.assertIn('etc/X11/Xsession.d/10spaced-xdg-runtime', text,
                      'the X session hook is not staged into the update package')
        self.assertIn('etc/profile.d/spaced-xdg-runtime.sh', text,
                      'the profile script is not staged into the update package')


if __name__ == '__main__':
    unittest.main()