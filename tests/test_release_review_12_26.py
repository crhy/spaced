"""Regression tests for the 12.26 release-candidate review (2026-12-10).

Item 3: a failed user Flatpak update must not be reported as success.
Item 4: the Games role text claims only what is wired (Spaced's Steam entry).
Item 5: NVIDIA cards ticked for AI without a valid UUID are really hidden
        from CUDA (an EMPTY CUDA_VISIBLE_DEVICES; an unset one shows all).
Item 6: the native Steam entry is hidden while /usr/bin/steam is absent.
"""
import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
spec = importlib.util.spec_from_file_location('spaced_gpu', LIB / 'spaced_gpu.py')
gpu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpu)


class FlatpakFailureTests(unittest.TestCase):
    def test_user_flatpak_status_goes_through_check_status(self):
        text = (LIB / 'spaced-update.py').read_text(encoding='utf-8')
        block = text[text.index('status = self.run_flatpak_update("--user"'):]
        block = block[:block.index('"Updates installed successfully"')]
        self.assertIn('check_status(status)', block)
        self.assertNotIn('if not status:', block)


def role_text():
    """The GPU Manager source with adjacent string literals joined."""
    text = (LIB / 'spaced-gpu-manager.py').read_text(encoding='utf-8')
    return re.sub(r"'\s*\n\s*'", '', text)


class GpuRoleTextTests(unittest.TestCase):
    def test_games_text_claims_only_the_spaced_steam_entry(self):
        text = role_text()
        self.assertNotIn('Steam, Lutris, Bottles and Wine launches use this card', text)
        self.assertIn('Steam started from the Spaced menu entry uses this card', text)
        self.assertIn('not steered yet', text)

    def test_ai_text_says_nothing_is_hidden_without_an_ai_card(self):
        text = role_text()
        self.assertIn('If no card is ticked', text)


class CudaHidingTests(unittest.TestCase):
    def test_ai_cards_without_valid_uuid_hide_every_card(self):
        card = dict(pci='0000:08:00.0', driver='nvidia', vendor='NVIDIA', uuid='not-a-uuid',
                    name='NVIDIA GeForce RTX 3050', vram_total=8192, connectors=[])
        env = gpu.session_environment([card], {card['pci']: ['AI & compute']})
        self.assertIn('CUDA_VISIBLE_DEVICES', env)
        self.assertEqual(env['CUDA_VISIBLE_DEVICES'], '')
        self.assertTrue(any('hidden from CUDA' in r for r in env['_reasons']))


class SteamEntryTests(unittest.TestCase):
    def test_native_entry_has_tryexec_in_its_main_group(self):
        text = (ROOT / 'overlays/usr/local/share/applications/steam.desktop').read_text(encoding='utf-8')
        main = text.split('\n[Desktop Action', 1)[0]
        self.assertRegex(main, re.compile(r'^TryExec=/usr/bin/steam$', re.M))


if __name__ == '__main__':
    unittest.main()
