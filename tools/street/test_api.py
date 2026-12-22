#!/usr/bin/env python3
"""The limits of api.py hold before a request leaves.
    uv run --no-project --with anthropic python -m unittest discover -s tools/street
"""
import json, os, pathlib, sys, tempfile, types, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import api  # noqa: E402


class Wire:
    """Stands for the client of the SDK: it counts what would leave, and answers with a fixed usage."""

    def __init__(self):
        self.sent = 0
        self.messages = self
        self.batches = types.SimpleNamespace(create=self.create)

    def create(self, **_):
        self.sent += 1
        usage = types.SimpleNamespace(input_tokens=1000, output_tokens=100, cache_creation_input_tokens=0, cache_read_input_tokens=0)
        return types.SimpleNamespace(id=f'm{self.sent}', usage=usage, stop_reason='end_turn', content=[types.SimpleNamespace(type='text', text='ok')])


class Budget(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.ledger = os.path.join(self.dir.name, 'ledger.jsonl')
        self.wire = Wire()

    def api(self, *rows):
        with open(self.ledger, 'w', encoding='utf-8') as f:
            f.writelines(json.dumps(r) + '\n' for r in rows)
        return api.Api(self.ledger, self.wire, total=api.TOTAL_LIMIT)

    def ask(self):
        return api.request(api.SURVEY, 'system', 'question', 2000)

    def refused(self, a, block):
        before = pathlib.Path(self.ledger).read_text()
        with self.assertRaises(api.BudgetExceeded):
            a.ask(self.ask(), block, 'test')
        with self.assertRaises(api.BudgetExceeded):
            a.batch({'a': self.ask(), 'b': self.ask()}, block, 'test')
        self.assertEqual(self.wire.sent, 0)
        self.assertEqual(pathlib.Path(self.ledger).read_text(), before)

    def test_total(self):
        self.refused(self.api({'type': 'call', 'block': 'old', 'task': 't', 'usd': 329.99}), 'new')

    def test_block(self):
        a = self.api({'type': 'call', 'block': 'z1-h01', 'task': 't', 'usd': 11.99})
        self.refused(a, 'z1-h01')
        self.assertEqual(a.ask(self.ask(), 'z1-h02', 'test'), 'ok')

    def test_open_hold_counts(self):
        self.refused(self.api({'type': 'hold', 'id': 'h', 'block': 'old', 'task': 't', 'usd': 329.99}), 'new')

    def test_answer_replaces_the_estimate(self):
        a = self.api()
        a.ask(self.ask(), 'b', 'test')
        self.assertAlmostEqual(a.spent(), (1000 * 2 + 100 * 10) / 1e6)


if __name__ == '__main__':
    unittest.main()
