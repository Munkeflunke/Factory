import pathlib
import re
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

    def test_game_logic_supports_regression_cases(self):
        script = GAME.read_text(encoding='utf-8')
        self.assertIn('const cushionBounce = 0.92;', script)
        self.assertIn('const minShotDistance = 16;', script)
        self.assertIn('const maxShotDistance = 260;', script)
        self.assertIn('const aimPower = 0.11;', script)
        self.assertIn('function resolveCollisions()', script)
        self.assertIn('function advancePhysics()', script)
        self.assertIn('function drawPowerMeter()', script)
        self.assertIn("state.shotInProgress && !ballsMoving()", script)
        self.assertIn('canvas.setPointerCapture(event.pointerId)', script)
        self.assertIn('canvas.releasePointerCapture(event.pointerId)', script)
        self.assertRegex(script, r'const restitution = 0\.98;')
        self.assertRegex(script, r'const impulse = \-\(1 \+ restitution\) \* relativeVelocity / 2;')


if __name__ == '__main__':
    unittest.main()
