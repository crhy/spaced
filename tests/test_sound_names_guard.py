"""Guard the never-tested naming helpers of spaced_sound_names.py (#429 layer).

tests/test_sound_device_names.py only drives classify() end-to-end, so the
seven helpers underneath it (_tokens, _is_input, _is_webcam, _has, _kind,
_raw_name, _friendly_name) have zero direct coverage. These tests pin their
measured behaviour offline — including the deliberate split where _is_input
matches mic tokens EXACTLY while _kind matches them by startswith — so a
regression in any single helper is named, not only seen through classify().
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
sys.path.insert(0, str(LIB))

import spaced_sound_names as naming  # noqa: E402


class TokensTests(unittest.TestCase):
    def test_string_value_splits_on_comma_and_lowercases(self):
        self.assertEqual(
            naming._tokens({'ports': 'analog-output,headphones'}),
            ['analog-output', 'headphones'])

    def test_list_skips_falsy_entries_splits_each_and_lowercases(self):
        self.assertEqual(
            naming._tokens({'ports': ['HDMI-0', '', None]}), ['hdmi-0'])

    def test_port_as_string_is_the_fallback(self):
        self.assertEqual(naming._tokens({'port': 'hdmi/1'}), ['hdmi', '1'])

    def test_empty_descriptor_yields_no_tokens(self):
        self.assertEqual(naming._tokens({}), [])

    def test_hyphen_is_not_a_separator(self):
        self.assertEqual(naming._tokens({'ports': ['analog-input-mic']}),
                         ['analog-input-mic'])


class IsInputTests(unittest.TestCase):
    def test_media_class_words_make_an_input(self):
        self.assertTrue(naming._is_input({'media_class': 'source/float16'},
                                         []))

    def test_sink_media_class_is_not_an_input(self):
        self.assertFalse(naming._is_input({'media_class': 'sink/float32'},
                                          []))

    def test_exact_mic_token_without_media_class_is_an_input(self):
        self.assertTrue(naming._is_input({'media_class': ''}, ['mic']))

    def test_mic_substring_is_not_a_token(self):
        self.assertFalse(naming._is_input({'media_class': ''},
                                          ['analog-input-mic']))


class IsWebcamTests(unittest.TestCase):
    def test_webcam_flag_wins(self):
        self.assertTrue(naming._is_webcam({'webcam': True}, []))

    def test_video_media_class_is_a_webcam(self):
        self.assertTrue(naming._is_webcam({'media_class': 'video/input'}, []))

    def test_name_hint_is_a_webcam(self):
        self.assertTrue(
            naming._is_webcam({'name': 'Logitech C920 Camera'}, []))

    def test_plain_microphone_is_not_a_webcam(self):
        self.assertFalse(naming._is_webcam({'name': 'Front Mic'}, []))


class HasTests(unittest.TestCase):
    def test_token_starting_with_group_member_matches(self):
        self.assertTrue(naming._has(['hdmi-stereo'], naming._HDMI_TOKENS))

    def test_exact_token_in_group_matches(self):
        self.assertTrue(naming._has(['mic'], naming._MIC_TOKENS))

    def test_startswith_counts_for_has(self):
        self.assertTrue(
            naming._has(['analog-input-mic'], naming._MIC_TOKENS))

    def test_unrelated_token_does_not_match(self):
        self.assertFalse(naming._has(['bluetooth'], naming._SPEAKER_TOKENS))


class KindTests(unittest.TestCase):
    def test_hdmi_port_on_an_output_is_hdmi_output(self):
        self.assertEqual(
            naming._kind({'ports': ['hdmi-stereo'],
                          'media_class': 'audio/sink'}), 'hdmi_output')

    def test_hdmi_port_on_an_input_is_none(self):
        self.assertIsNone(
            naming._kind({'ports': ['hdmi-stereo'],
                          'media_class': 'source'}))

    def test_digital_port_is_digital(self):
        self.assertEqual(
            naming._kind({'ports': ['optical'],
                          'media_class': 'audio/sink'}), 'digital')

    def test_headphone_port_is_headphones(self):
        self.assertEqual(
            naming._kind({'ports': ['headphones'],
                          'media_class': 'audio/sink'}), 'headphones')

    def test_speaker_port_is_speakers(self):
        self.assertEqual(
            naming._kind({'ports': ['analog-output'],
                          'media_class': 'audio/sink'}), 'speakers')

    def test_startswith_mic_token_is_microphone(self):
        self.assertEqual(
            naming._kind({'ports': ['analog-input-mic']}), 'microphone')

    def test_startswith_mic_token_on_a_webcam_is_webcam(self):
        self.assertEqual(
            naming._kind({'ports': ['mic'], 'webcam': True}), 'webcam')

    def test_portless_input_is_microphone(self):
        self.assertEqual(
            naming._kind({'media_class': 'source', 'name': 'Yeti'}),
            'microphone')

    def test_portless_input_with_camera_name_is_webcam(self):
        self.assertEqual(
            naming._kind({'media_class': 'source',
                          'name': 'C920 Camera'}), 'webcam')

    def test_nvidia_driver_output_is_hdmi_output(self):
        self.assertEqual(
            naming._kind({'driver': 'HDA NVidia'}), 'hdmi_output')

    def test_gpu_output_is_hdmi_output(self):
        self.assertEqual(
            naming._kind({'gpu': 'NVIDIA GP102'}), 'hdmi_output')

    def test_usb_bus_without_port_is_none(self):
        self.assertEqual(
            naming._kind({'bus': 'usb', 'driver': 'snd-usb-audio'}), None)

    def test_other_driver_output_is_speakers(self):
        self.assertEqual(
            naming._kind({'driver': 'snd-hda-intel'}), 'speakers')

    def test_bare_descriptor_is_none(self):
        self.assertIsNone(naming._kind({}))


class RawNameTests(unittest.TestCase):
    def test_description_is_stripped(self):
        self.assertEqual(
            naming._raw_name({'description': '  Built in Audio  '}),
            'Built in Audio')

    def test_name_wins_over_description(self):
        self.assertEqual(
            naming._raw_name({'name': 'AlsaSink',
                              'description': 'Ignored'}), 'AlsaSink')

    def test_missing_names_fall_back(self):
        self.assertEqual(naming._raw_name({}), 'Unknown audio device')


class FriendlyNameTests(unittest.TestCase):
    def test_speakers_exact_strings(self):
        self.assertEqual(
            naming._friendly_name({'onboard': True}, 'speakers'),
            'Speakers (onboard audio)')
        self.assertEqual(naming._friendly_name({}, 'speakers'), 'Speakers')

    def test_headphones_exact_strings(self):
        self.assertEqual(
            naming._friendly_name({'connector': 'green jack'}, 'headphones'),
            'Headphones (green jack)')
        self.assertEqual(
            naming._friendly_name({'onboard': True,
                                   'connector': 'green jack'}, 'headphones'),
            'Headphones (onboard audio, green jack)')
        self.assertEqual(naming._friendly_name({}, 'headphones'),
                         'Headphones')

    def test_microphone_exact_strings(self):
        self.assertEqual(
            naming._friendly_name({'bus': 'usb',
                                   'product': 'Blue Yeti'}, 'microphone'),
            'Blue Yeti microphone (USB)')
        self.assertEqual(
            naming._friendly_name({'bus': 'usb'}, 'microphone'),
            'USB microphone')
        self.assertEqual(
            naming._friendly_name({'product': 'Galyimage'}, 'microphone'),
            'Galyimage microphone')
        self.assertEqual(naming._friendly_name({}, 'microphone'),
                         'Microphone')

    def test_webcam_exact_strings(self):
        self.assertEqual(
            naming._friendly_name({'product': 'C920'}, 'webcam'),
            'C920 webcam microphone')
        self.assertEqual(naming._friendly_name({}, 'webcam'),
                         'Webcam microphone')

    def test_hdmi_output_exact_strings(self):
        self.assertEqual(
            naming._friendly_name({'monitor': 'U2412',
                                   'gpu': 'NVIDIA GP102'}, 'hdmi_output'),
            'U2412 (HDMI on NVIDIA GP102)')
        self.assertEqual(
            naming._friendly_name({'monitor': 'U2412'}, 'hdmi_output'),
            'U2412 (HDMI)')
        self.assertEqual(naming._friendly_name({}, 'hdmi_output'),
                         'HDMI output')

    def test_digital_exact_string(self):
        self.assertEqual(naming._friendly_name({}, 'digital'),
                         'Digital output (optical)')

    def test_none_kind_falls_back_to_raw_name(self):
        self.assertEqual(naming._friendly_name({'name': 'AlsaSink'}, None),
                         'AlsaSink')


if __name__ == '__main__':
    unittest.main()
