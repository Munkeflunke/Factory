import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chess import ChessGame, ChessError


class ChessRulesTests(unittest.TestCase):
    def setUp(self):
        self.game = ChessGame()

    def clear_board(self):
        self.game.board = [[None for _ in range(8)] for _ in range(8)]

    def test_starting_position(self):
        self.assertEqual(self.game.board[7][4], ('white', 'king'))
        self.assertEqual(self.game.board[0][3], ('black', 'queen'))
        self.assertEqual(self.game.turn, 'white')

    def test_pawn_double_step_and_block(self):
        self.game.move((6, 4), (4, 4))
        self.assertEqual(self.game.board[4][4], ('white', 'pawn'))
        with self.assertRaises(ChessError):
            self.game.move((1, 4), (3, 4))
            self.game.move((3, 4), (4, 4))

    def test_illegal_move_rejected(self):
        with self.assertRaises(ChessError):
            self.game.move((6, 4), (5, 5))

    def test_castling(self):
        self.clear_board()
        self.game.board[7][4] = ('white', 'king')
        self.game.board[7][7] = ('white', 'rook')
        self.game.board[0][4] = ('black', 'king')
        self.assertTrue(any(m.end == (7, 6) for m in self.game.legal_moves_from(7, 4)))
        self.game.move((7, 4), (7, 6))
        self.assertEqual(self.game.board[7][6], ('white', 'king'))
        self.assertEqual(self.game.board[7][5], ('white', 'rook'))


    def test_castling_blocked_by_attacked_path_square_white_kingside(self):
        self.clear_board()
        self.game.board[7][4] = ('white', 'king')
        self.game.board[7][7] = ('white', 'rook')
        self.game.board[0][4] = ('black', 'king')
        self.game.board[6][5] = ('black', 'pawn')
        self.assertFalse(any(m.end == (7, 6) for m in self.game.legal_moves_from(7, 4)))
        with self.assertRaises(ChessError):
            self.game.move((7, 4), (7, 6))

    def test_castling_blocked_by_attacked_path_square_white_queenside(self):
        self.clear_board()
        self.game.board[7][4] = ('white', 'king')
        self.game.board[7][0] = ('white', 'rook')
        self.game.board[0][4] = ('black', 'king')
        self.game.board[6][3] = ('black', 'pawn')
        self.assertFalse(any(m.end == (7, 2) for m in self.game.legal_moves_from(7, 4)))
        with self.assertRaises(ChessError):
            self.game.move((7, 4), (7, 2))

    def test_castling_blocked_by_attacked_path_square_black_kingside(self):
        self.clear_board()
        self.game.board[0][4] = ('black', 'king')
        self.game.board[0][7] = ('black', 'rook')
        self.game.board[7][4] = ('white', 'king')
        self.game.board[1][5] = ('white', 'pawn')
        self.game.turn = 'black'
        self.assertFalse(any(m.end == (0, 6) for m in self.game.legal_moves_from(0, 4)))
        with self.assertRaises(ChessError):
            self.game.move((0, 4), (0, 6))

    def test_castling_blocked_by_attacked_path_square_black_queenside(self):
        self.clear_board()
        self.game.board[0][4] = ('black', 'king')
        self.game.board[0][0] = ('black', 'rook')
        self.game.board[7][4] = ('white', 'king')
        self.game.board[1][3] = ('white', 'pawn')
        self.game.turn = 'black'
        self.assertFalse(any(m.end == (0, 2) for m in self.game.legal_moves_from(0, 4)))
        with self.assertRaises(ChessError):
            self.game.move((0, 4), (0, 2))
    def test_en_passant(self):
        self.clear_board()
        self.game.board[7][4] = ('white', 'king')
        self.game.board[0][4] = ('black', 'king')
        self.game.board[3][4] = ('white', 'pawn')
        self.game.board[1][5] = ('black', 'pawn')
        self.game.turn = 'black'
        self.game.move((1, 5), (3, 5))
        self.assertTrue(any(m.end == (2, 5) for m in self.game.legal_moves_from(3, 4)))
        self.game.move((3, 4), (2, 5))
        self.assertEqual(self.game.board[3][5], None)
        self.assertEqual(self.game.board[2][5], ('white', 'pawn'))

    def test_promotion_choices(self):
        self.clear_board()
        self.game.board[7][4] = ('white', 'king')
        self.game.board[0][4] = ('black', 'king')
        self.game.board[1][0] = ('white', 'pawn')
        move = self.game.move((1, 0), (0, 0), 'knight')
        self.assertEqual(move.promotion, 'knight')
        self.assertEqual(self.game.board[0][0], ('white', 'knight'))

    def test_check_detection(self):
        self.clear_board()
        self.game.board[7][4] = ('white', 'king')
        self.game.board[0][4] = ('black', 'king')
        self.game.board[1][4] = ('black', 'rook')
        self.assertTrue(self.game.in_check('white'))

    def test_checkmate_detection(self):
        self.clear_board()
        self.game.board[7][7] = ('white', 'king')
        self.game.board[5][5] = ('black', 'king')
        self.game.board[6][5] = ('black', 'queen')
        self.game.board[5][7] = ('black', 'rook')
        self.game.turn = 'white'
        self.game._update_status()
        self.assertTrue(self.game.game_over)
        self.assertIn('checkmate', self.game.message.lower())

    def test_stalemate_detection(self):
        self.clear_board()
        self.game.board[7][7] = ('white', 'king')
        self.game.board[6][5] = ('black', 'king')
        self.game.board[5][6] = ('black', 'queen')
        self.game.turn = 'white'
        self.game._update_status()
        self.assertTrue(self.game.game_over)
        self.assertIn('stalemate', self.game.message.lower())

    def test_new_game_resets(self):
        self.game.move((6, 4), (4, 4))
        self.game.reset()
        self.assertEqual(self.game.board[6][4], ('white', 'pawn'))
        self.assertEqual(self.game.turn, 'white')


if __name__ == '__main__':
    unittest.main()
