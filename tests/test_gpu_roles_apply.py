"""Tests for GPU roles applying: AI & compute CUDA env, Games render offload,
Xsession script safety, steam.desktop override. crhy/spaced#426/#439."""
import importlib.util
import json
import os
import subprocess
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