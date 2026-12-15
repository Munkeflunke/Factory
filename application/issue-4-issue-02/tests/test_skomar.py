import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
INDEX = ROOT / 'index.html'
GAME = ROOT / 'game.js'


class SkomarAppTests(unittest.TestCase):
    def test_required_files_exist(self):
        self.assertTrue(INDEX.exists(), 'index.html should exist')
        self.assertTrue(GAME.exists(), 'game.js should exist')

    def test_ui_is_responsive(self):
        styles = (ROOT / 'styles.css').read_text(encoding='utf-8')
        self.assertIn('aspect-ratio: 900 / 560', styles)
        self.assertIn('@media (max-width: 900px)', styles)
        self.assertIn('@media (max-width: 640px)', styles)

    def test_game_logic_supports_regression_cases(self):
        script = GAME.read_text(encoding='utf-8')
        self.assertIn('const cushionBounce = 0.92;', script)
        self.assertIn('const minShotDistance = 16;', script)
        self.assertIn('const maxShotDistance = 260;', script)
        self.assertIn('const aimPower = 0.11;', script)
        self.assertIn('function resolveCollisions()', script)
        self.assertIn('window.SkomarGame = {', script)
        self.assertRegex(script, r'if \(distance === 0 \|\| distance >= ballDiameter\) return false;')
        self.assertRegex(script, r'state\.shotInProgress && !ballsMoving\(\)')
        self.assertRegex(script, r'canvas\.setPointerCapture\(event\.pointerId\)')
        self.assertRegex(script, r'canvas\.releasePointerCapture\(event\.pointerId\)')


if __name__ == '__main__':
    unittest.main()
