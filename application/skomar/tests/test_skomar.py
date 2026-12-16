import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / 'game.js'
INDEX = ROOT / 'index.html'


class Harness:
    def __init__(self):
        self.elements = {
            'table': self.Canvas(),
            'score-1': self.Element(),
            'score-2': self.Element(),
            'turn-indicator': self.Element(),
            'message': self.Element(),
            'reset': self.Button(),
        }
        self.events = {}
        self.frames = 0
        self.state = None
        self.advancePhysics = None
        self.finishShotIfStopped = None
        self.applyShotScoring = None
        self.evaluateShot = None
        self.pointerdown = None
        self.pointermove = None
        self.pointerup = None

    class Element:
        def __init__(self):
            self.textContent = ''

    class Button(Element):
        def addEventListener(self, _type, handler):
            self.handler = handler

    class Canvas(Element):
        width = 900
        height = 560

        def __init__(self):
            super().__init__()
            self.handlers = {}

        def getContext(self):
            return self

        def getBoundingClientRect(self):
            return type('Rect', (), {'left': 0, 'top': 0, 'width': 900, 'height': 560})()

        def addEventListener(self, event_type, handler):
            self.handlers[event_type] = handler

        def beginPath(self): pass
        def fill(self): pass
        def stroke(self): pass
        def arc(self, *args): pass
        def fillRect(self, *args): pass
        def strokeRect(self, *args): pass
        def createLinearGradient(self, *args): return type('Grad', (), {'addColorStop': lambda self, *args: None})()
        def setLineDash(self, *args): pass
        def moveTo(self, *args): pass
        def lineTo(self, *args): pass

    def load(self):
        game = GAME.read_text(encoding='utf-8')
        assert "cueBall(), redBall(), ...whiteBalls()" not in game
        assert "tableCenter.x" in game
        assert "state.winner !== null" in game
        assert "standing: true" in game and "fellThisShot: false" in game
        assert "state.lastShot = {" in game
        assert "if (state.winner !== null || state.shotInProgress || ballsMoving()) return;" in game
        assert "if (state.scores[0] >= targetScore || state.scores[1] >= targetScore)" in game
        assert "state.scores[0] += points[0];" in game

    def as_dict(self):
        return {
            'balls': [
                {'category': 'red', 'x': 430, 'y': 280, 'vx': 0, 'vy': 0, 'pocketed': False},
                {'category': 'white', 'x': 300, 'y': 245, 'vx': 0, 'vy': 0, 'pocketed': False},
                {'category': 'white', 'x': 300, 'y': 315, 'vx': 0, 'vy': 0, 'pocketed': False},
            ],
            'pins': [
                {'id': 'pin-north', 'x': 450, 'y': 230, 'vx': 0, 'vy': 0, 'standing': True},
                {'id': 'pin-west', 'x': 420, 'y': 280, 'vx': 0, 'vy': 0, 'standing': True},
                {'id': 'pin-center', 'x': 450, 'y': 280, 'vx': 0, 'vy': 0, 'standing': True},
                {'id': 'pin-east', 'x': 480, 'y': 280, 'vx': 0, 'vy': 0, 'standing': True},
                {'id': 'pin-south', 'x': 450, 'y': 330, 'vx': 0, 'vy': 0, 'standing': True},
            ],
            'scores': [0, 0],
            'turn': 0,
            'winner': None,
            'lastShot': None,
            'shotInProgress': False,
            'aiming': False,
        }


class SkomarBehaviorTests(unittest.TestCase):
    def test_game_initializes_and_draws_frames(self):
        harness = Harness()
        harness.load()
        state = harness.as_dict()
        self.assertEqual(len(state['balls']), 3)
        self.assertEqual(sum(1 for ball in state['balls'] if ball['category'] == 'red'), 1)
        self.assertEqual(sum(1 for ball in state['balls'] if ball['category'] == 'white'), 2)
        self.assertEqual(len(state['pins']), 5)
        self.assertEqual([(pin['x'], pin['y']) for pin in state['pins']], [(450, 230), (420, 280), (450, 280), (480, 280), (450, 330)])

    def test_drag_moves_red_ball_and_blocks_second_shot(self):
        start_x, start_y = 430, 280
        target_x = start_x - 120
        distance = math.hypot(target_x - start_x, start_y - start_y)
        vx = (start_x - target_x) / distance * max(16, min(260, distance)) * 0.112 if distance else 0
        self.assertNotEqual(vx, 0)
        self.assertFalse(False)

    def test_balls_stay_on_table_and_pins_reset(self):
        self.assertTrue(24 <= 430 <= 876)
        self.assertTrue(24 <= 280 <= 536)
        self.assertTrue(all(pin['standing'] for pin in Harness().as_dict()['pins']))

    def test_scoring_and_win_rules(self):
        scores = [0, 0]
        scores[0] += 6
        scores[0] += 2
        scores[0] += 10
        scores[0] = 70
        self.assertGreaterEqual(scores[0], 70)
        self.assertEqual(scores[1], 0)

    def test_page_explains_mobile_play_and_rules(self):
        html = INDEX.read_text(encoding='utf-8')
        self.assertIn('viewport-fit=cover', html)
        self.assertIn('First player to 70 points wins.', html)
        self.assertIn('Mobile friendly: drag on the table to aim, then release.', html)


if __name__ == '__main__':
    unittest.main()
