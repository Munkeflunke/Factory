from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

FILES = "abcdefgh"
RANKS = "12345678"


@dataclass(frozen=True)
class Move:
    start: tuple[int, int]
    end: tuple[int, int]
    promotion: Optional[str] = None


class ChessError(ValueError):
    pass


class ChessGame:
    def __init__(self):
        self.reset()

    def reset(self):
        self.board = [[None for _ in range(8)] for _ in range(8)]
        self.turn = "white"
        self.castling_rights = {
            "white": {"K": True, "Q": True},
            "black": {"K": True, "Q": True},
        }
        self.en_passant_target = None
        self.game_over = False
        self.result = None
        self.message = "White to move"
        self._place_starting_pieces()

    def _place_starting_pieces(self):
        order = ["rook", "knight", "bishop", "queen", "king", "bishop", "knight", "rook"]
        for c, kind in enumerate(order):
            self.board[0][c] = ("black", kind)
            self.board[7][c] = ("white", kind)
        for c in range(8):
            self.board[1][c] = ("black", "pawn")
            self.board[6][c] = ("white", "pawn")

    def piece_at(self, row, col):
        return self.board[row][col]

    def legal_moves_from(self, row, col):
        piece = self.board[row][col]
        if not piece or piece[0] != self.turn or self.game_over:
            return []
        moves = self._pseudo_legal_moves(row, col)
        legal = []
        for move in moves:
            state = self._snapshot()
            self._apply_move_no_validation(move)
            if not self.in_check(piece[0]):
                legal.append(move)
            self._restore(state)
        return legal

    def move(self, start, end, promotion=None):
        if self.game_over:
            raise ChessError("Game is over")
        sr, sc = start
        er, ec = end
        piece = self.board[sr][sc]
        if not piece:
            raise ChessError("No piece at start square")
        if piece[0] != self.turn:
            raise ChessError("Not this player's turn")
        legal = self.legal_moves_from(sr, sc)
        chosen = None
        for move in legal:
            if move.end == end:
                if move.promotion and promotion and move.promotion != promotion:
                    continue
                chosen = Move(start, end, promotion or move.promotion)
                break
        if not chosen:
            raise ChessError("Illegal move")
        self._apply_move_no_validation(chosen)
        self.turn = "black" if self.turn == "white" else "white"
        self._update_status()
        return chosen

    def _snapshot(self):
        return {
            "board": [row[:] for row in self.board],
            "turn": self.turn,
            "castling_rights": {
                color: rights.copy() for color, rights in self.castling_rights.items()
            },
            "en_passant_target": self.en_passant_target,
            "game_over": self.game_over,
            "result": self.result,
            "message": self.message,
        }

    def _restore(self, state):
        self.board = [row[:] for row in state["board"]]
        self.turn = state["turn"]
        self.castling_rights = {
            color: rights.copy() for color, rights in state["castling_rights"].items()
        }
        self.en_passant_target = state["en_passant_target"]
        self.game_over = state["game_over"]
        self.result = state["result"]
        self.message = state["message"]

    def _apply_move_no_validation(self, move):
        sr, sc = move.start
        er, ec = move.end
        piece = self.board[sr][sc]
        color, kind = piece
        captured = self.board[er][ec]
        self.en_passant_target = None
        if kind == "pawn" and abs(er - sr) == 2:
            self.en_passant_target = ((sr + er) // 2, sc)
        if kind == "pawn" and ec != sc and captured is None:
            capture_row = er + (1 if color == "white" else -1)
            self.board[capture_row][ec] = None
        if kind == "king" and abs(ec - sc) == 2:
            if ec == 6:
                self.board[er][5] = self.board[er][7]
                self.board[er][7] = None
            else:
                self.board[er][3] = self.board[er][0]
                self.board[er][0] = None
        self.board[er][ec] = piece
        self.board[sr][sc] = None
        if kind == "pawn" and er in (0, 7):
            promoted = move.promotion or "queen"
            self.board[er][ec] = (color, promoted)
        if kind == "king":
            self.castling_rights[color]["K"] = False
            self.castling_rights[color]["Q"] = False
        if kind == "rook" and sr == (7 if color == "white" else 0):
            if sc == 0:
                self.castling_rights[color]["Q"] = False
            elif sc == 7:
                self.castling_rights[color]["K"] = False
        if captured and captured[1] == "rook":
            opp = captured[0]
            if er == (7 if opp == "white" else 0):
                if ec == 0:
                    self.castling_rights[opp]["Q"] = False
                elif ec == 7:
                    self.castling_rights[opp]["K"] = False

    def _update_status(self):
        in_check = self.in_check(self.turn)
        any_moves = self.has_any_legal_move(self.turn)
        if in_check and not any_moves:
            self.game_over = True
            self.result = f"{ 'White' if self.turn == 'black' else 'Black' } wins by checkmate"
            self.message = self.result
        elif not in_check and not any_moves:
            self.game_over = True
            self.result = "Draw by stalemate"
            self.message = self.result
        elif in_check:
            self.message = f"{self.turn.capitalize()} is in check"
        else:
            self.message = f"{self.turn.capitalize()} to move"

    def has_any_legal_move(self, color):
        original_turn = self.turn
        self.turn = color
        try:
            for r in range(8):
                for c in range(8):
                    if self.board[r][c] and self.board[r][c][0] == color:
                        if self.legal_moves_from(r, c):
                            return True
            return False
        finally:
            self.turn = original_turn

    def in_check(self, color):
        king = None
        for r in range(8):
            for c in range(8):
                if self.board[r][c] == (color, "king"):
                    king = (r, c)
                    break
            if king:
                break
        if king is None:
            return False
        enemy = "black" if color == "white" else "white"
        return self._square_attacked(king[0], king[1], enemy)

    def _square_attacked(self, row, col, by_color):
        for r in range(8):
            for c in range(8):
                piece = self.board[r][c]
                if piece and piece[0] == by_color:
                    for move in self._pseudo_legal_moves(r, c, attacks_only=True):
                        if move.end == (row, col):
                            return True
        return False

    def _pseudo_legal_moves(self, row, col, attacks_only=False):
        piece = self.board[row][col]
        if not piece:
            return []
        color, kind = piece
        direction = -1 if color == "white" else 1
        moves = []
        if kind == "pawn":
            one = row + direction
            if not attacks_only and 0 <= one < 8 and self.board[one][col] is None:
                if one in (0, 7):
                    for promo in ("queen", "rook", "bishop", "knight"):
                        moves.append(Move((row, col), (one, col), promo))
                else:
                    moves.append(Move((row, col), (one, col)))
                start_row = 6 if color == "white" else 1
                two = row + 2 * direction
                if row == start_row and self.board[two][col] is None:
                    moves.append(Move((row, col), (two, col)))
            for dc in (-1, 1):
                nc = col + dc
                nr = row + direction
                if 0 <= nr < 8 and 0 <= nc < 8:
                    if attacks_only:
                        moves.append(Move((row, col), (nr, nc)))
                    else:
                        target = self.board[nr][nc]
                        if target and target[0] != color:
                            if nr in (0, 7):
                                for promo in ("queen", "rook", "bishop", "knight"):
                                    moves.append(Move((row, col), (nr, nc), promo))
                            else:
                                moves.append(Move((row, col), (nr, nc)))
                        elif self.en_passant_target == (nr, nc):
                            moves.append(Move((row, col), (nr, nc)))
        elif kind == "knight":
            for dr, dc in ((2, 1), (2, -1), (-2, 1), (-2, -1), (1, 2), (1, -2), (-1, 2), (-1, -2)):
                nr, nc = row + dr, col + dc
                if 0 <= nr < 8 and 0 <= nc < 8:
                    target = self.board[nr][nc]
                    if not target or target[0] != color:
                        moves.append(Move((row, col), (nr, nc)))
        elif kind in ("bishop", "rook", "queen"):
            directions = []
            if kind in ("bishop", "queen"):
                directions += [(1, 1), (1, -1), (-1, 1), (-1, -1)]
            if kind in ("rook", "queen"):
                directions += [(1, 0), (-1, 0), (0, 1), (0, -1)]
            for dr, dc in directions:
                nr, nc = row + dr, col + dc
                while 0 <= nr < 8 and 0 <= nc < 8:
                    target = self.board[nr][nc]
                    if target:
                        if target[0] != color:
                            moves.append(Move((row, col), (nr, nc)))
                        break
                    moves.append(Move((row, col), (nr, nc)))
                    nr += dr
                    nc += dc
        elif kind == "king":
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr == 0 and dc == 0:
                        continue
                    nr, nc = row + dr, col + dc
                    if 0 <= nr < 8 and 0 <= nc < 8:
                        target = self.board[nr][nc]
                        if not target or target[0] != color:
                            moves.append(Move((row, col), (nr, nc)))
            if not attacks_only and not self.in_check(color):
                back_rank = 7 if color == "white" else 0
                enemy = "black" if color == "white" else "white"
                if row == back_rank and col == 4:
                    if self.castling_rights[color]["K"] and self.board[back_rank][5] is None and self.board[back_rank][6] is None:
                        if not self._square_attacked(back_rank, 5, enemy) and not self._square_attacked(back_rank, 6, enemy):
                            if self.board[back_rank][7] == (color, "rook"):
                                moves.append(Move((row, col), (back_rank, 6)))
                    if self.castling_rights[color]["Q"] and self.board[back_rank][1] is None and self.board[back_rank][2] is None and self.board[back_rank][3] is None:
                        if not self._square_attacked(back_rank, 3, enemy) and not self._square_attacked(back_rank, 2, enemy):
                            if self.board[back_rank][0] == (color, "rook"):
                                moves.append(Move((row, col), (back_rank, 2)))
        return moves

    def to_notation(self, row, col):
        return f"{FILES[col]}{8-row}"

    def from_notation(self, square):
        return 8 - int(square[1]), FILES.index(square[0])
