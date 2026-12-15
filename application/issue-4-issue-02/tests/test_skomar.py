import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SkomarAppTests(unittest.TestCase):
    def test_entry_files_exist(self):
        for name in ('index.html', 'styles.css', 'game.js'):
            self.assertTrue((ROOT / name).exists(), name)

    def test_browser_ui_contains_table_and_turn_based_controls(self):
        html = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn('<canvas id="table"', html)
        self.assertIn('Player 1', html)
        self.assertIn('Player 2', html)
        self.assertIn('Reset game', html)
        self.assertIn('billiard-style tabletop challenge', html)

    def test_mobile_friendly_styles_are_present(self):
        css = (ROOT / 'styles.css').read_text(encoding='utf-8')
        self.assertIn('@media (max-width: 900px)', css)
        self.assertIn('touch-action: none', css)
        self.assertIn('aspect-ratio: 900 / 560', css)

    def test_game_logic_enforces_turns_and_scoring(self):
        js = (ROOT / 'game.js').read_text(encoding='utf-8')
        for snippet in [
            'state.turn = 1 - state.turn',
            'state.scores[state.turn] += 1',
            'state.winner = state.turn',
            'ball-in-hand',
            'First player to reach the target score wins',
        ]:
            self.assertIn(snippet, js + (ROOT / 'index.html').read_text(encoding='utf-8'))
        self.assertRegex(js, re.compile(r'const winScore = 5;'))


if __name__ == '__main__':
    unittest.main()
