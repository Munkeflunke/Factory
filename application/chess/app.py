from __future__ import annotations

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json

from chess import ChessError, ChessGame

GAME = ChessGame()
ROOT = Path(__file__).resolve().parent

HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Two-Player Chess</title>
<style>
  :root { color-scheme: dark; font-family: Inter, system-ui, sans-serif; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: radial-gradient(circle at top, #27324a, #10131a); color: #eef2ff; }
  .app { width: min(92vw, 860px); display: grid; gap: 20px; grid-template-columns: minmax(320px, 1fr) 280px; align-items: start; }
  .board { aspect-ratio: 1; width: 100%; display: grid; grid-template-columns: repeat(8, 1fr); border-radius: 18px; overflow: hidden; box-shadow: 0 30px 70px rgba(0,0,0,.4); border: 1px solid rgba(255,255,255,.08); }
  .square { display:grid; place-items:center; font-size: clamp(1.9rem, 4vw, 3.25rem); user-select:none; cursor:pointer; position:relative; }
  .light { background: #d8d0c0; color: #1c1c1c; }
  .dark { background: #8e5b3c; color: #101010; }
  .square.selected::after { content:''; position:absolute; inset:6px; border:3px solid #6ee7ff; border-radius:12px; }
  .square.legal::before { content:''; width: 18px; height: 18px; border-radius:50%; background: rgba(110,231,255,.55); box-shadow: 0 0 0 4px rgba(110,231,255,.18); }
  .panel { background: rgba(10,14,22,.74); border: 1px solid rgba(255,255,255,.08); border-radius: 18px; padding: 18px; box-shadow: 0 20px 50px rgba(0,0,0,.25); }
  button { width:100%; padding: 12px 14px; border:0; border-radius:12px; background: linear-gradient(135deg,#7c3aed,#06b6d4); color:white; font-weight:700; cursor:pointer; margin-top: 12px; }
  .status { font-size: 1rem; line-height: 1.45; }
  .caption { opacity:.8; font-size:.9rem; margin-top:8px; }
  @media (max-width: 760px){ .app{grid-template-columns:1fr;} }
</style>
</head>
<body>
  <main class="app">
    <section>
      <div id="board" class="board" aria-label="Chess board"></div>
    </section>
    <aside class="panel">
      <h1>Two-Player Chess</h1>
      <div id="status" class="status"></div>
      <div class="caption">Select a piece, then choose a legal destination.</div>
      <button id="newGame">New Game</button>
    </aside>
  </main>
<script>
const unicode = {white:{king:'♔',queen:'♕',rook:'♖',bishop:'♗',knight:'♘',pawn:'♙'},black:{king:'♚',queen:'♛',rook:'♜',bishop:'♝',knight:'♞',pawn:'♟'}};
let selected = null;
let legal = [];

async function api(path, body){
  const response = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body || {})});
  return await response.json();
}

async function render(){
  const state = await (await fetch('/state')).json();
  const board = document.getElementById('board');
  board.innerHTML = '';
  for(let r=0;r<8;r++) for(let c=0;c<8;c++){
    const cell = document.createElement('div');
    cell.className = `square ${((r+c)%2===0)?'light':'dark'}`;
    if(selected && selected[0]===r && selected[1]===c) cell.classList.add('selected');
    if(legal.some(m => m[0]===r && m[1]===c)) cell.classList.add('legal');
    const piece = state.board[r][c];
    if(piece) cell.textContent = unicode[piece[0]][piece[1]];
    cell.addEventListener('click', () => onClick(r,c,state));
    board.appendChild(cell);
  }
  document.getElementById('status').textContent = state.message;
}

async function onClick(r,c,state){
  const piece = state.board[r][c];
  if(selected){
    const hit = legal.find(m => m[0]===r && m[1]===c);
    if(hit){
      const promotion = hit[2] ? prompt('Promote to queen, rook, bishop or knight', hit[2]) || hit[2] : null;
      const result = await api('/move', {start:selected, end:[r,c], promotion});
      if(result.error){ alert(result.error); }
      selected = null; legal = []; await render(); return;
    }
  }
  if(piece && piece[0]===state.turn && !state.game_over){
    selected = [r,c];
    legal = state.legal_moves[r+','+c] || [];
  } else {
    selected = null; legal = [];
  }
  await render();
}

document.getElementById('newGame').addEventListener('click', async () => { await api('/new-game'); selected = null; legal = []; await render(); });
render();
</script>
</body>
</html>'''

class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/':
            data = HTML.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path == '/state':
            payload = self._state_payload()
            data = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        return super().do_GET()

    def do_POST(self):
        length = int(self.headers.get('Content-Length', '0'))
        body = json.loads(self.rfile.read(length) or b'{}')
        if self.path == '/move':
            try:
                move = GAME.move(tuple(body['start']), tuple(body['end']), body.get('promotion'))
                payload = self._state_payload()
                payload['moved'] = [move.start, move.end, move.promotion]
            except Exception as exc:
                payload = {'error': str(exc), **self._state_payload()}
            self._send_json(payload)
            return
        if self.path == '/new-game':
            GAME.reset()
            self._send_json(self._state_payload())
            return
        self.send_error(404)

    def _state_payload(self):
        legal_moves = {}
        for r in range(8):
            for c in range(8):
                moves = GAME.legal_moves_from(r, c)
                if moves:
                    legal_moves[f'{r},{c}'] = [[m.end[0], m.end[1], m.promotion] for m in moves]
        return {
            'board': GAME.board,
            'turn': GAME.turn,
            'message': GAME.message,
            'game_over': GAME.game_over,
            'result': GAME.result,
            'legal_moves': legal_moves,
        }

    def _send_json(self, payload):
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    server = ThreadingHTTPServer(('127.0.0.1', 8000), Handler)
    print('Serving on http://127.0.0.1:8000', flush=True)
    server.serve_forever()

if __name__ == '__main__':
    main()
