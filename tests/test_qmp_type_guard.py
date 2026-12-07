"""Offline guards for the never-tested Qmp class of scripts/vm/bench/qmp-type.py.

Issue #424's typer drives a headless guest over QEMU's QMP unix socket, but no
existing test touches the Qmp class in-process: test_bench_sweep.py only checks
the CHAR_KEYS/SHIFTED tables and that the script refuses without a socket. These
cases drive every Qmp method (connect is skipped on purpose) against a scripted
fake fifo peer: write() records the JSON line the method sends, readline() pops
the next reply the fake "VM" answers. QEMU is never launched.
"""
from pathlib import Path
import importlib.util
import json
import unittest

ROOT = Path(__file__).resolve().parents[1]
QMP_TYPE = ROOT / 'scripts/vm/bench/qmp-type.py'


def load_qmp_module():
    # The file name has a dash, so a plain import will not work; load it the way
    # tests/test_bench_sweep.py does: a module spec from the file path.
    spec = importlib.util.spec_from_file_location('qmp_type', str(QMP_TYPE))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_qmp_module()


class FakeFifo:
    """A scripted QMP peer standing in for sock.makefile('rwb').

    write() parses and records the JSON line the method sends; readline() pops
    the next reply queued for it, so one send/read pair consumes one queued
    reply (read() skips queued 'event' lines on its own, and pops b'' when the
    queue runs dry, which read() turns into OSError).
    """

    def __init__(self, replies=()):
        self._replies = list(replies)
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    def flush(self):
        pass

    def readline(self):
        if not self._replies:
            return b''
        item = self._replies.pop(0)
        if item is None:
            return b''
        if isinstance(item, bytes):
            return item
        return (json.dumps(item) + '\n').encode()


class QmpGuardTests(unittest.TestCase):
    def qmp(self, replies=(), key_names=None, payload_form=None):
        q = MODULE.Qmp('/unused')
        q.fifo = FakeFifo(replies)
        if key_names is not None:
            q.key_names = set(key_names)
        if payload_form is not None:
            q.payload_form = payload_form
        return q

    # --- protocol plumbing: read() / command() -------------------------------

    def test_read_returns_first_non_event_line(self):
        q = self.qmp([{'event': 'WARPED'}, {'event': 'X'}, {'return': {'x': 1}}])
        self.assertEqual(q.read(), {'return': {'x': 1}})

    def test_read_eof_raises_oserror(self):
        q = self.qmp([{'event': 'X'}, None])
        with self.assertRaises(OSError):
            q.read()

    def test_command_return_passthrough_and_plain_execute(self):
        q = self.qmp([{'return': 'ok'}])
        self.assertEqual(q.command('foo'), 'ok')
        self.assertEqual(q.fifo.sent, [{'execute': 'foo'}])

    def test_command_plain_return_is_empty_dict(self):
        q = self.qmp([{'return': {}}])
        self.assertEqual(q.command('qmp_capabilities'), {})

    def test_command_with_arguments_sends_arguments(self):
        q = self.qmp([{'return': {}}])
        self.assertEqual(q.command('bar', {'a': 1}), {})
        self.assertEqual(q.fifo.sent,
                         [{'execute': 'bar', 'arguments': {'a': 1}}])

    def test_command_error_raises_runtime_named_class_desc(self):
        q = self.qmp([{'error': {'class': 'GenericError', 'desc': 'boom'}}])
        with self.assertRaises(RuntimeError) as ctx:
            q.command('foo')
        self.assertEqual(str(ctx.exception), 'GenericError: boom')

    def test_command_error_defaults_when_class_and_desc_absent(self):
        q = self.qmp([{'error': {}}])
        with self.assertRaises(RuntimeError) as ctx:
            q.command('foo')
        self.assertEqual(str(ctx.exception), 'error: ')

    # --- send-key form negotiation -------------------------------------------

    def test_sendkey_qemu11_accepted_and_form_cached(self):
        q = self.qmp([{'return': {}}, {'return': {}}])
        self.assertTrue(q.sendkey(['a']))
        self.assertEqual(q.payload_form, 'qemu11')
        # second call must reuse the cached form: only qemu11, never 'old'.
        self.assertTrue(q.sendkey(['b']))
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key',
             'arguments': {'keys': [{'type': 'qcode', 'data': 'a'}]}},
            {'execute': 'send-key',
             'arguments': {'keys': [{'type': 'qcode', 'data': 'b'}]}},
        ])

    def test_sendkey_falls_back_to_old_when_qemu11_errors(self):
        q = self.qmp([{'error': {'class': 'err'}}, {'return': {}}])
        self.assertTrue(q.sendkey(['a']))
        self.assertEqual(q.payload_form, 'old')
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key',
             'arguments': {'keys': [{'type': 'qcode', 'data': 'a'}]}},
            {'execute': 'send-key', 'arguments': {'key': 'a'}},
        ])

    def test_sendkey_old_refuses_lists_with_more_than_one_name(self):
        # payload_form None: qemu11 errors, then 'old' is refused for a list of
        # two names, so nothing is accepted and the form stays unset.
        q = self.qmp([{'error': {'class': 'err'}}])
        self.assertFalse(q.sendkey(['a', 'b']))
        self.assertIsNone(q.payload_form)
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key',
             'arguments': {'keys': [{'type': 'qcode', 'data': 'a'},
                                    {'type': 'qcode', 'data': 'b'}]}},
        ])

    def test_sendkey_both_forms_rejected_returns_false(self):
        q = self.qmp([{'error': {'class': 'e1'}}, {'error': {'class': 'e2'}}])
        self.assertFalse(q.sendkey(['a']))
        self.assertIsNone(q.payload_form)
        self.assertEqual(len(q.fifo.sent), 2)

    def test_sendkey_old_form_with_hold_flag(self):
        q = self.qmp([{'return': {}}], payload_form='old')
        self.assertTrue(q.sendkey(['shift'], hold=True))
        self.assertEqual(q.fifo.sent,
                         [{'execute': 'send-key',
                           'arguments': {'key': 'shift', 'hold': True}}])

    # --- read_key_names() ----------------------------------------------------

    def test_read_key_names_finds_enum_with_ret_shift_spc(self):
        q = self.qmp([{'return': [
            {'values': ['ret']},
            {'values': ['ret', 'shift', 'spc', 'a', 'b']},
        ]}])
        self.assertEqual(q.read_key_names(),
                         {'ret', 'shift', 'spc', 'a', 'b'})

    def test_read_key_names_accepts_sp_variant(self):
        q = self.qmp([{'return': [{'values': ['ret', 'shift', 'sp']}]}])
        self.assertEqual(q.read_key_names(), {'ret', 'shift', 'sp'})

    def test_read_key_names_none_when_command_raises(self):
        q = self.qmp([{'error': {'class': 'err'}}])
        self.assertIsNone(q.read_key_names())

    def test_read_key_names_none_when_no_entry_matches(self):
        q = self.qmp([{'return': [
            {'values': ['ret', 'shift']},          # no spc/sp
            {'values': ['spc', 'shift']},          # no ret
        ]}])
        self.assertIsNone(q.read_key_names())

    # --- resolve() -----------------------------------------------------------

    def test_resolve_enum_first_returns_first_present_without_probing(self):
        q = self.qmp(key_names={'a', 'b'})
        self.assertEqual(q.resolve(['x', 'b', 'a']), 'b')
        self.assertEqual(q.fifo.sent, [])

    def test_resolve_enum_no_match_returns_none_without_probing(self):
        q = self.qmp(key_names={'a'})
        self.assertIsNone(q.resolve(['x', 'y']))
        self.assertEqual(q.fifo.sent, [])

    def test_resolve_reuses_accepted_cache_without_probing(self):
        q = self.qmp()
        q.accepted[('a', 'b')] = 'b'
        self.assertEqual(q.resolve(['a', 'b']), 'b')
        self.assertEqual(q.fifo.sent, [])

    def test_resolve_probes_and_caches_first_accepted(self):
        q = self.qmp([{'return': {}}])
        self.assertEqual(q.resolve(['a', 'b']), 'a')
        self.assertEqual(q.accepted[('a', 'b')], 'a')
        # cached now: no further probe.
        self.assertEqual(q.resolve(['a', 'b']), 'a')
        self.assertEqual(len(q.fifo.sent), 1)

    def test_resolve_probe_skips_rejected_candidates(self):
        # 'a' is rejected by both forms, 'b' accepted on the first (qemu11).
        q = self.qmp([{'error': {'class': 'e'}}, {'error': {'class': 'e'}},
                      {'return': {}}])
        self.assertEqual(q.resolve(['a', 'b']), 'b')
        self.assertEqual(q.accepted[('a', 'b')], 'b')

    def test_resolve_probe_none_when_every_candidate_rejected(self):
        q = self.qmp([{'error': {'class': 'e'}}, {'error': {'class': 'e'}},
                      {'error': {'class': 'e'}}, {'error': {'class': 'e'}}])
        self.assertIsNone(q.resolve(['a']))
        self.assertNotIn(('a',), q.accepted)

    # --- character() ---------------------------------------------------------

    def test_character_upper_uses_shift_chord(self):
        q = self.qmp([{'return': {}}], key_names={'shift', 'a'})
        self.assertTrue(q.character('A'))
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key',
             'arguments': {'keys': [{'type': 'qcode', 'data': 'shift'},
                                    {'type': 'qcode', 'data': 'a'}]}},
        ])

    def test_character_alnum_types_alone(self):
        q = self.qmp([{'return': {}}], key_names={'a'})
        self.assertTrue(q.character('a'))
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key',
             'arguments': {'keys': [{'type': 'qcode', 'data': 'a'}]}},
        ])

    def test_character_uses_char_keys_candidates(self):
        # ' ' -> CHAR_KEYS[' '] = [spc, sp, space]; only 'sp' is accepted here.
        q = self.qmp([{'return': {}}], key_names={'sp'})
        self.assertTrue(q.character(' '))
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key',
             'arguments': {'keys': [{'type': 'qcode', 'data': 'sp'}]}},
        ])

    def test_character_shifted_presses_shift_with_base_key(self):
        # ':' -> SHIFTED[':'] = ';' -> CHAR_KEYS[';'] = [semicolon, semi].
        q = self.qmp([{'return': {}}], key_names={'shift', 'semi'})
        self.assertTrue(q.character(':'))
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key',
             'arguments': {'keys': [{'type': 'qcode', 'data': 'shift'},
                                    {'type': 'qcode', 'data': 'semi'}]}},
        ])

    def test_character_unknown_returns_false_without_sending(self):
        q = self.qmp(key_names={'a'})
        self.assertFalse(q.character('\u20ac'))  # euro sign: not typeable
        self.assertEqual(q.fifo.sent, [])

    # --- shortcut() ----------------------------------------------------------

    def test_shortcut_pairs_key_with_its_alias(self):
        # KEY_ALIASES['space'] = 'spc'; only the alias name is in key_names, so
        # resolving proves the alias candidate was offered alongside 'space'.
        q = self.qmp([{'return': {}}], key_names={'ctrl', 'spc'})
        self.assertTrue(q.shortcut(['ctrl', 'space']))
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key',
             'arguments': {'keys': [{'type': 'qcode', 'data': 'ctrl'},
                                    {'type': 'qcode', 'data': 'spc'}]}},
        ])

    def test_shortcut_unknown_key_keeps_both_names_identical(self):
        q = self.qmp([{'return': {}}], key_names={'x'})
        self.assertTrue(q.shortcut(['x']))
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key',
             'arguments': {'keys': [{'type': 'qcode', 'data': 'x'}]}},
        ])

    # --- chord() -------------------------------------------------------------

    def test_chord_single_press_when_one_sendkey_works(self):
        q = self.qmp([{'return': {}}], key_names={'ctrl', 'a'})
        self.assertTrue(q.chord([['ctrl'], ['a']]))
        self.assertEqual(len(q.fifo.sent), 1)

    def test_chord_returns_false_if_any_candidate_unresolved(self):
        q = self.qmp(key_names={'a'})
        self.assertFalse(q.chord([['x'], ['a']]))
        self.assertEqual(q.fifo.sent, [])

    def test_chord_qemu10_fallback_holds_modifiers_and_releases_reverse(self):
        # payload_form 'old' makes the single chord (3 names) refuse, forcing
        # the hold/tap/release fallback. names = shift, a, b.
        q = self.qmp(payload_form='old', key_names={'shift', 'a', 'b'},
                     replies=[{'return': {}}] * 5)
        self.assertTrue(q.chord([['shift'], ['a'], ['b']]))
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key',
             'arguments': {'key': 'shift', 'hold': True}},
            {'execute': 'send-key',
             'arguments': {'key': 'a', 'hold': True}},
            {'execute': 'send-key', 'arguments': {'key': 'b'}},
            {'execute': 'send-key',
             'arguments': {'key': 'a', 'hold': False}},
            {'execute': 'send-key',
             'arguments': {'key': 'shift', 'hold': False}},
        ])

    def test_chord_fallback_fails_when_a_hold_send_fails(self):
        # old form: chord (3 names) refuses; the first hold modifier errors too.
        q = self.qmp(payload_form='old', key_names={'shift', 'a', 'b'},
                     replies=[{'error': {'class': 'e'}}])
        self.assertFalse(q.chord([['shift'], ['a'], ['b']]))
        self.assertEqual(q.fifo.sent, [
            {'execute': 'send-key', 'arguments': {'key': 'shift',
                                                  'hold': True}},
        ])

    # --- type_text() ---------------------------------------------------------

    def test_type_text_collects_only_the_failed_characters(self):
        # 'A' and 'a' type through the enum; the euro sign is untypeable.
        q = self.qmp([{'return': {}}, {'return': {}}],
                     key_names={'shift', 'a'})
        self.assertEqual(q.type_text('A\u20aca', 0), ['\u20ac'])
        self.assertEqual(len(q.fifo.sent), 2)


if __name__ == '__main__':
    unittest.main()
