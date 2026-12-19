"""Tests for GPU roles applying: AI & compute CUDA env, Games render offload,
Xsession script safety, steam.desktop override. crhy/spaced#426/#439."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
spec = importlib.util.spec_from_file_location('spaced_gpu', LIB / 'spaced_gpu.py')
gpu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpu)


def nvidia_card(pci='0000:01:00.0', uuid='GPU-b38e5856-b893-b0e3-5e2e-74253b1fe303',
                name='NVIDIA GeForce RTX 4070 Ti SUPER', vram=16384):
    return dict(pci=pci, driver='nvidia', vendor='NVIDIA', uuid=uuid,
                name=name, vram_total=vram,
                connectors=[dict(status='connected', enabled='enabled', name='HDMI-A-1')])


def amd_card(pci='0000:10:00.0', name='AMD Radeon 610M', vram=512):
    return dict(pci=pci, driver='amdgpu', vendor='AMD', uuid=None,
                name=name, vram_total=vram,
                connectors=[dict(status='connected', enabled='disabled', name='HDMI-A-2')])


# A stand-in spaced_gpu for subprocess runs of spaced-gpu-env: it records how
# often each stage runs, so a cache hit is observable as "no new discovery".
FAKE_GPU_MODULE = """
import os


def _record(name):
    with open(os.environ['SPACED_TEST_GPU_CALLS'], 'a') as handle:
        handle.write(name + '\\n')


def discover():
    _record('discover')
    if os.environ.get('SPACED_TEST_GPU_NO_CARDS'):
        return []
    return [dict(pci='0000:01:00.0', driver='nvidia', vendor='NVIDIA',
                 uuid='GPU-b38e5856-b893-b0e3-5e2e-74253b1fe303',
                 name='NVIDIA GeForce RTX 4070 Ti SUPER', vram_total=16384,
                 connectors=[])]


def load_roles(path):
    _record('roles')
    if os.environ.get('SPACED_TEST_GPU_NO_ROLES'):
        return {}
    return {'0000:01:00.0': ['AI & compute']}


def desktop_gpu(gpus):
    return gpus[0]


def session_environment(gpus, roles):
    _record('session')
    return {'CUDA_DEVICE_ORDER': 'PCI_BUS_ID',
            'CUDA_VISIBLE_DEVICES': 'GPU-b38e5856-b893-b0e3-5e2e-74253b1fe303',
            '_reasons': []}


def game_environment(gpus, roles, desktop):
    _record('game')
    return {'DRI_PRIME': '1', '_reasons': []}
"""


class SessionEnvironmentTests(unittest.TestCase):
    """Rule 1: CUDA environment for AI & compute cards."""

    def test_zero_ai_cards_nothing_changes(self):
        gpus = [nvidia_card()]
        env = gpu.session_environment(gpus, {})
        self.assertNotIn('CUDA_VISIBLE_DEVICES', env)
        self.assertIn('No card has the AI', env['_reasons'][0])

    def test_one_ai_card_exports_uuid(self):
        card = nvidia_card()
        roles = {card['pci']: ['AI & compute']}
        env = gpu.session_environment([card], roles)
        self.assertEqual(env['CUDA_DEVICE_ORDER'], 'PCI_BUS_ID')
        self.assertEqual(env['CUDA_VISIBLE_DEVICES'], card['uuid'])

    def test_two_ai_cards_pci_order(self):
        card1 = nvidia_card('0000:08:00.0', uuid='GPU-8c4b1594-c374-3f99-1354-953ba52ab76a',
                            name='NVIDIA RTX 3050')
        card2 = nvidia_card('0000:01:00.0', name='NVIDIA RTX 4070 Ti SUPER')
        roles = {card1['pci']: ['AI & compute'], card2['pci']: ['AI & compute']}
        env = gpu.session_environment([card1, card2], roles)
        uuids = env['CUDA_VISIBLE_DEVICES'].split(',')
        self.assertEqual(len(uuids), 2)
        self.assertEqual(uuids[0], card2['uuid'])  # 01:00.0 before 08:00.0
        self.assertEqual(uuids[1], card1['uuid'])

    def test_off_card_excluded(self):
        card = nvidia_card()
        roles = {card['pci']: ['AI & compute', 'Off']}
        env = gpu.session_environment([card], roles)
        self.assertNotIn('CUDA_VISIBLE_DEVICES', env)

    def test_non_nvidia_ai_card_no_cuda_var(self):
        card = amd_card()
        roles = {card['pci']: ['AI & compute']}
        env = gpu.session_environment([card], roles)
        self.assertNotIn('CUDA_VISIBLE_DEVICES', env)
        self.assertTrue(any('not NVIDIA' in r for r in env['_reasons']))

    def test_invalid_uuid_refused(self):
        card = nvidia_card(uuid='GPU-invalid')
        roles = {card['pci']: ['AI & compute']}
        env = gpu.session_environment([card], roles)
        # Refused means hidden: an EMPTY value hides the card from CUDA, an unset
        # one would expose every card (12.26 review item 5).
        self.assertEqual(env['CUDA_VISIBLE_DEVICES'], '')
        self.assertTrue(any('no valid GPU UUID' in r for r in env['_reasons']))

    def test_ai_card_without_ai_role_hidden(self):
        card1 = nvidia_card('0000:01:00.0')
        card2 = nvidia_card('0000:08:00.0', uuid='GPU-8c4b1594-c374-3f99-1354-953ba52ab76a',
                            name='NVIDIA RTX 3050')
        roles = {card1['pci']: ['AI & compute']}
        env = gpu.session_environment([card1, card2], roles)
        self.assertEqual(env['CUDA_VISIBLE_DEVICES'], card1['uuid'])
        self.assertNotIn(card2['uuid'], env['CUDA_VISIBLE_DEVICES'])


class GameEnvironmentTests(unittest.TestCase):
    """Rule 2: Game launch environment for the Games card."""

    def test_no_games_cards_nothing_changes(self):
        gpus = [nvidia_card()]
        env = gpu.game_environment(gpus, {}, None)
        self.assertNotIn('DRI_PRIME', env)
        self.assertNotIn('__NV_PRIME_RENDER_OFFLOAD', env)
        self.assertIn('No card has the Games', env['_reasons'][0])

    def test_games_card_is_desktop_card_nothing(self):
        card = nvidia_card()
        roles = {card['pci']: ['Games']}
        env = gpu.game_environment([card], roles, card)
        self.assertNotIn('DRI_PRIME', env)
        self.assertNotIn('__NV_PRIME_RENDER_OFFLOAD', env)
        self.assertIn('desktop card', env['_reasons'][0])

    def test_single_nvidia_games_prime_and_dxvk(self):
        desktop = amd_card()
        game = nvidia_card()
        roles = {game['pci']: ['Games']}
        env = gpu.game_environment([desktop, game], roles, desktop)
        self.assertEqual(env['__NV_PRIME_RENDER_OFFLOAD'], '1')
        self.assertEqual(env['__GLX_VENDOR_LIBRARY_NAME'], 'nvidia')
        self.assertEqual(env['DXVK_FILTER_DEVICE_NAME'], game['name'])
        self.assertEqual(env['VKD3D_FILTER_DEVICE_NAME'], game['name'])

    def test_two_nvidia_games_no_prime_guess_dxvk_only(self):
        card1 = nvidia_card('0000:01:00.0', name='NVIDIA RTX 4070 Ti SUPER')
        card2 = nvidia_card('0000:08:00.0', uuid='GPU-8c4b1594-c374-3f99-1354-953ba52ab76a',
                            name='NVIDIA RTX 3050')
        roles = {card2['pci']: ['Games']}
        env = gpu.game_environment([card1, card2], roles, card1)
        self.assertNotIn('__NV_PRIME_RENDER_OFFLOAD', env)
        self.assertEqual(env['DXVK_FILTER_DEVICE_NAME'], card2['name'])
        self.assertEqual(env['VKD3D_FILTER_DEVICE_NAME'], card2['name'])
        self.assertTrue(any('PRIME provider is not guessed' in r for r in env['_reasons']))

    def test_mesa_games_card_dri_prime(self):
        desktop = nvidia_card()
        game = amd_card()
        roles = {game['pci']: ['Games']}
        env = gpu.game_environment([desktop, game], roles, desktop)
        self.assertEqual(env['DRI_PRIME'], 'pci-0000_10_00_0')
        self.assertNotIn('DXVK_FILTER_DEVICE_NAME', env)

    def test_games_card_most_vram_selected(self):
        small = nvidia_card('0000:01:00.0', name='NVIDIA RTX 3050', vram=8192)
        big = nvidia_card('0000:08:00.0', uuid='GPU-8c4b1594-c374-3f99-1354-953ba52ab76a',
                          name='NVIDIA RTX 4070 Ti SUPER', vram=16384)
        desktop = amd_card()
        roles = {small['pci']: ['Games'], big['pci']: ['Games']}
        env = gpu.game_environment([desktop, small, big], roles, desktop)
        self.assertEqual(env['DXVK_FILTER_DEVICE_NAME'], big['name'])

    def test_off_games_card_never_chosen(self):
        card = nvidia_card()
        roles = {card['pci']: ['Games', 'Off']}
        env = gpu.game_environment([card], roles, None)
        self.assertNotIn('DRI_PRIME', env)
        self.assertNotIn('__NV_PRIME_RENDER_OFFLOAD', env)


class LoadRolesTests(unittest.TestCase):
    """load_roles: old string form, bad file, normalisation."""

    def test_old_string_form_normalised(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as handle:
            json.dump({'roles': {'0000:01:00.0': 'AI & compute'}}, handle)
            handle.flush()
            roles = gpu.load_roles(handle.name)
        self.assertEqual(roles, {'0000:01:00.0': ['AI & compute']})
        os.unlink(handle.name)

    def test_bad_file_returns_empty(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as handle:
            handle.write('not json')
            handle.flush()
            roles = gpu.load_roles(handle.name)
        self.assertEqual(roles, {})
        os.unlink(handle.name)

    def test_missing_file_returns_empty(self):
        roles = gpu.load_roles('/nonexistent/path/gpu-roles.json')
        self.assertEqual(roles, {})

    def test_valid_roles_loaded(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as handle:
            json.dump({'roles': {'0000:01:00.0': ['AI & compute', 'Games']}}, handle)
            handle.flush()
            roles = gpu.load_roles(handle.name)
        self.assertEqual(roles, {'0000:01:00.0': ['AI & compute', 'Games']})
        os.unlink(handle.name)


class DesktopGpuTests(unittest.TestCase):
    """desktop_gpu: enabled port, connected port, boot_vga."""

    def test_enabled_port_wins(self):
        card1 = nvidia_card()
        card2 = amd_card()
        card2['connectors'] = [dict(status='connected', enabled='disabled', name='HDMI-A-2')]
        found = gpu.desktop_gpu([card1, card2])
        self.assertEqual(found['pci'], card1['pci'])

    def test_connected_port_second(self):
        card1 = nvidia_card()
        card1['connectors'] = [dict(status='disconnected', enabled='disabled', name='HDMI-A-1')]
        card2 = amd_card()
        found = gpu.desktop_gpu([card1, card2])
        self.assertEqual(found['pci'], card2['pci'])

    def test_boot_vga_last(self):
        card1 = nvidia_card()
        card1['connectors'] = []
        card1['boot_vga'] = True
        card2 = amd_card()
        card2['connectors'] = []
        found = gpu.desktop_gpu([card1, card2])
        self.assertEqual(found['pci'], card1['pci'])


class XsessionScriptTests(unittest.TestCase):
    """35spaced-gpu-roles is POSIX sh and survives a missing helper."""

    def test_script_exists_and_is_valid_sh(self):
        script = ROOT / 'overlays/etc/X11/Xsession.d/35spaced-gpu-roles'
        self.assertTrue(script.is_file())
        result = subprocess.run(['sh', '-n', str(script)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_script_guarded_missing_helper(self):
        script = ROOT / 'overlays/etc/X11/Xsession.d/35spaced-gpu-roles'
        text = script.read_text()
        self.assertIn('-x /usr/lib/spaced-linux/spaced-gpu-env', text)
        self.assertIn('2>/dev/null', text)
        self.assertIn('|| true', text)


class SessionEnvCacheTests(unittest.TestCase):
    """spaced-gpu-env --session caches per boot and per roles-file state, so
    the login path skips GPU discovery on a cache hit (issue #424, r1262c)."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.lib = self.base / 'lib'
        self.lib.mkdir()
        shutil.copy2(ROOT / 'overlays/usr/lib/spaced-linux/spaced-gpu-env',
                     self.lib / 'spaced-gpu-env')
        (self.lib / 'spaced_gpu.py').write_text(FAKE_GPU_MODULE)
        self.calls = self.base / 'calls'
        self.cache = self.base / 'cache'
        self.data = self.base / 'data'
        self.boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        self.env = {
            'PATH': os.environ['PATH'],
            'HOME': str(self.base),
            'XDG_CACHE_HOME': str(self.cache),
            'XDG_DATA_HOME': str(self.data),
            'SPACED_TEST_GPU_CALLS': str(self.calls),
        }

    def tearDown(self):
        self.temp.cleanup()

    def run_env(self, mode='--session', extra_env=None):
        env = dict(self.env, **(extra_env or {}))
        return subprocess.run([str(self.lib / 'spaced-gpu-env'), mode],
                              env=env, capture_output=True, text=True)

    def call_count(self, name):
        text = self.calls.read_text() if self.calls.exists() else ''
        return text.count(name + '\n')

    def cache_path(self):
        return self.cache / 'spaced' / 'gpu-session-env.sh'

    def test_first_run_discovers_caches_and_replays(self):
        first = self.run_env()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn('export CUDA_VISIBLE_DEVICES=GPU-b38e5856', first.stdout)
        self.assertEqual(self.call_count('discover'), 1)
        self.assertTrue(self.cache_path().is_file())
        header = self.cache_path().read_text().split('\n', 1)[0]
        self.assertTrue(header.startswith(f'# spaced-gpu-env-cache {self.boot_id} '),
                        header)
        second = self.run_env()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, first.stdout)
        self.assertEqual(self.call_count('discover'), 1)

    def test_empty_result_is_cached_too(self):
        first = self.run_env(extra_env={'SPACED_TEST_GPU_NO_CARDS': '1'})
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, '')
        self.assertTrue(self.cache_path().is_file())
        second = self.run_env(extra_env={'SPACED_TEST_GPU_NO_CARDS': '1'})
        self.assertEqual(second.stdout, '')
        self.assertEqual(self.call_count('discover'), 1)

    def test_roles_change_invalidates_the_cache(self):
        self.run_env()
        roles = self.data / 'spaced-linux' / 'gpu-roles.json'
        roles.parent.mkdir(parents=True, exist_ok=True)
        roles.write_text('{}')
        third = self.run_env()
        self.assertEqual(third.returncode, 0, third.stderr)
        self.assertEqual(self.call_count('discover'), 2)

    def test_cache_from_another_boot_is_ignored(self):
        self.run_env()
        body = self.cache_path().read_text().partition('\n')[2]
        self.cache_path().write_text(
            f'# spaced-gpu-env-cache 00000000-0000-0000-0000-000000000000 absent\n{body}')
        third = self.run_env()
        self.assertEqual(third.returncode, 0, third.stderr)
        self.assertEqual(self.call_count('discover'), 2)

    def test_a_corrupt_cache_never_fails_the_login(self):
        (self.cache / 'spaced').mkdir(parents=True)
        self.cache_path().write_bytes(b'\x00\xff not text')
        result = self.run_env()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('export CUDA_VISIBLE_DEVICES=GPU-b38e5856', result.stdout)
        self.assertEqual(self.call_count('discover'), 1)

    def test_game_mode_is_never_cached(self):
        self.run_env()
        game = self.run_env('--game')
        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertIn('export DRI_PRIME=1', game.stdout)
        self.assertEqual(self.call_count('discover'), 2)


class BootPrewarmTests(unittest.TestCase):
    """spaced-gpu-guard warms every user's env cache at boot, detached, so the
    first login does not pay GPU discovery (issue #424, r1262c)."""

    def setUp(self):
        self.script = ROOT / 'overlays/etc/init.d/spaced-gpu-guard'
        self.text = self.script.read_text()

    def test_script_is_valid_sh(self):
        result = subprocess.run(['sh', '-n', str(self.script)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_start_still_launches_the_watchdog_helper_first(self):
        self.assertIn('--startas /usr/lib/spaced-linux/spaced-gpu-helper', self.text)
        self.assertIn('X-Start-Before:    lightdm', self.text)

    def test_prewarm_warms_every_home_and_never_blocks_start(self):
        self.assertIn('/home/*', self.text)
        self.assertIn('spaced-gpu-env --session', self.text)
        self.assertIn('XDG_DATA_HOME=', self.text)  # the user's roles file
        # The pre-warm runs in a detached subshell: start returns at once.
        self.assertIn(') >/dev/null 2>&1 &', self.text)

    def test_prewarm_never_writes_into_a_home_as_root(self):
        # #496: root created ~/.cache on a fresh install and broke every Flatpak.
        # The helper must run as the home's owner; the only root write in a
        # home is the one-directory repair of a root-owned ~/.cache.
        env_lines = [line for line in self.text.splitlines()
                     if 'spaced-gpu-env --session' in line]
        self.assertEqual(len(env_lines), 1, env_lines)
        block = self.text.split('runuser -u "$spaced_user" -- env HOME=', 1)
        self.assertEqual(len(block), 2, 'spaced-gpu-env must run through runuser')
        self.assertIn('spaced-gpu-env --session', block[1].split('done', 1)[0])
        self.assertNotIn('chown -R', self.text)
        self.assertIn('chown "$spaced_uid:$spaced_gid" "$spaced_home/.cache"\n', self.text)

    def test_prewarm_runs_as_each_user_in_a_fake_boot(self):
        # Run the start block for real against a fake /home with stat, id,
        # runuser and chown stubbed, and record what would run as whom.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            log = tmp / 'calls.log'
            stubs = tmp / 'bin'
            stubs.mkdir()
            (tmp / 'home/alice/.cache').mkdir(parents=True)
            (tmp / 'home/bob').mkdir(parents=True)
            owners = {str(tmp / 'home/alice'): '1000', str(tmp / 'home/bob'): '1001',
                      str(tmp / 'home/alice/.cache'): '0'}
            stub = {
                'stat': 'case "$3" in ' + ' '.join(f'"{k}") echo {v};;' for k, v in owners.items())
                        + ' *) echo 0;; esac',
                'id': 'case "$1 $2" in "-nu 1000") echo alice;; "-nu 1001") echo bob;; '
                      '"-g 1000"|"-g 1001") echo 100;; '
                      '"-u alice") echo 1000;; "-u bob") echo 1001;; "-g alice"|"-g bob") echo 100;; '
                      '*) exit 1;; esac',
                'runuser': f'echo "runuser $*" >> {log}',
                'env': f'echo "root-env $*" >> {log}',
                'chown': f'echo "chown $*" >> {log}',
                'start-stop-daemon': 'exit 0',
            }
            for name, body in stub.items():
                path = stubs / name
                path.write_text('#!/bin/sh\n' + body + '\n')
                path.chmod(0o755)
            text = (self.text.replace('/sbin/start-stop-daemon', 'start-stop-daemon')
                    .replace('/home/*', f'{tmp}/home/*')
                    .replace('[ -x /usr/lib/spaced-linux/spaced-gpu-env ]', 'true')
                    .replace(') >/dev/null 2>&1 &', ')'))
            script = tmp / 'guard'
            script.write_text(text)
            env = dict(os.environ, PATH=f'{stubs}:/usr/bin:/bin')
            result = subprocess.run(['/bin/sh', str(script), 'start'], env=env,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = log.read_text().splitlines() if log.exists() else []
            self.assertFalse([c for c in calls if c.startswith('root-env')],
                             'spaced-gpu-env ran as root: ' + repr(calls))
            self.assertIn(f'chown 1000:100 {tmp}/home/alice/.cache', calls)
            self.assertFalse([c for c in calls if c.startswith('chown') and '/bob' in c], calls)
            for user in ('alice', 'bob'):
                self.assertTrue(
                    [c for c in calls if c.startswith(f'runuser -u {user} -- env HOME={tmp}/home/{user}')
                     and c.endswith('spaced-gpu-env --session')], calls)


class SteamOverrideTests(unittest.TestCase):
    """steam.desktop override: every Exec line goes through spaced-game-launch."""

    def test_steam_override_exists(self):
        override = ROOT / 'overlays/usr/local/share/applications/steam.desktop'
        self.assertTrue(override.is_file())

    def test_all_exec_lines_prefixed(self):
        override = ROOT / 'overlays/usr/local/share/applications/steam.desktop'
        text = override.read_text()
        exec_lines = [line for line in text.splitlines() if line.startswith('Exec=')]
        self.assertGreater(len(exec_lines), 0)
        for line in exec_lines:
            self.assertIn('spaced-game-launch', line,
                          f'Exec line not prefixed: {line}')

    def test_no_raw_steam_exec(self):
        override = ROOT / 'overlays/usr/local/share/applications/steam.desktop'
        text = override.read_text()
        for line in text.splitlines():
            if line.startswith('Exec=') and '/usr/bin/steam' in line:
                self.assertIn('spaced-game-launch', line)


class GameLauncherTests(unittest.TestCase):
    """spaced-game-launch wrapper calls spaced-gpu-env --game then exec."""

    def test_launcher_exists_and_is_executable(self):
        launcher = ROOT / 'overlays/usr/local/bin/spaced-game-launch'
        self.assertTrue(launcher.is_file())
        self.assertTrue(os.access(launcher, os.X_OK))

    def test_launcher_calls_game_env(self):
        launcher = ROOT / 'overlays/usr/local/bin/spaced-game-launch'
        text = launcher.read_text()
        self.assertIn('spaced-gpu-env --game', text)
        self.assertIn('exec "$@"', text)


class BuildPathsTests(unittest.TestCase):
    """New files are listed in build-local-packages.sh SETTINGS_PATHS."""

    def test_xsession_script_listed(self):
        build = (ROOT / 'scripts/iso/build-local-packages.sh').read_text()
        self.assertIn('etc/X11/Xsession.d/35spaced-gpu-roles', build)

    def test_steam_override_listed(self):
        build = (ROOT / 'scripts/iso/build-local-packages.sh').read_text()
        self.assertIn('usr/local/share/applications/steam.desktop', build)


if __name__ == '__main__':
    unittest.main()