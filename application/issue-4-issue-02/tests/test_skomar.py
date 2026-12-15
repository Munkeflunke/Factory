import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
INDEX = ROOT / 'index.html'
GAME = ROOT / 'game.js'
STYLES = ROOT / 'styles.css'


class SkomarAppTests(unittest.TestCase):
    def test_required_files_exist(self):
        self.assertTrue(INDEX.exists(), 'index.html should exist')
        self.assertTrue(GAME.exists(), 'game.js should exist')
        self.assertTrue(STYLES.exists(), 'styles.css should exist')

    def test_ui_is_responsive(self):
        styles = STYLES.read_text(encoding='utf-8')
        self.assertIn('aspect-ratio: 900 / 560', styles)
        self.assertIn('max-height: calc(100svh - 250px);', styles)
        self.assertIn('@media (max-width: 900px)', styles)
        self.assertIn('@media (max-width: 640px)', styles)
        self.assertIn('touch-action: manipulation', styles)

    def test_game_rules_match_skomar_summary(self):
        script = GAME.read_text(encoding='utf-8')
        self.assertIn('const targetScore = 70;', script)
        self.assertIn("state.scores[1 - state.turn] += 4;", script)
        self.assertIn("state.scores[state.turn] += 2;", script)
        self.assertIn("state.scores[state.turn] += 2 * hitPins;", script)
        self.assertIn("state.winner = state.turn;", script)
        self.assertIn("if (ball.category === 'red')", script)
        self.assertIn("if (ball.category === 'white')", script)
        self.assertIn("if (ball.category === 'pin')", script)
        self.assertIn('state.lastShot = { cuePocketed: false, pocketedBalls: [], hitWhite: false, hitRed: false, hitPins: 0 };', script)
        self.assertIn('evaluateShot();', script)

    def test_page_explains_mobile_play_and_rules(self):
        html = INDEX.read_text(encoding='utf-8')
        self.assertIn('viewport-fit=cover', html)
        self.assertIn('First player to 70 points wins.', html)
        self.assertIn('Mobile friendly: drag on the table to aim, then release.', html)


if __name__ == '__main__':
    unittest.main()
