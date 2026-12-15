(() => {
  const canvas = document.getElementById('table');
  const ctx = canvas.getContext('2d');
  const score1El = document.getElementById('score-1');
  const score2El = document.getElementById('score-2');
  const turnEl = document.getElementById('turn-indicator');
  const messageEl = document.getElementById('message');
  const resetBtn = document.getElementById('reset');

  const pockets = [
    { x: 32, y: 32 }, { x: 450, y: 24 }, { x: 868, y: 32 },
    { x: 32, y: 528 }, { x: 450, y: 536 }, { x: 868, y: 528 }
  ];
  const pocketRadius = 26;
  const ballRadius = 12;
  const friction = 0.992;
  const winScore = 5;
  const state = { balls: [], turn: 0, scores: [0, 0], aiming: false, shotInProgress: false, pointer: null, winner: null };

  const cueBall = () => ({ id: 'cue', x: 220, y: 280, vx: 0, vy: 0, color: '#f5f1e8', cue: true });
  const objectBalls = () => [
    { id: '1', x: 640, y: 250, vx: 0, vy: 0, color: '#f04e4e' },
    { id: '2', x: 670, y: 278, vx: 0, vy: 0, color: '#f7b731' },
    { id: '3', x: 700, y: 220, vx: 0, vy: 0, color: '#4ecdc4' },
    { id: '4', x: 700, y: 310, vx: 0, vy: 0, color: '#9b5de5' },
    { id: '5', x: 730, y: 250, vx: 0, vy: 0, color: '#f8961e' }
  ];

  function resetGame() {
    state.balls = [cueBall(), ...objectBalls()];
    state.turn = 0;
    state.scores = [0, 0];
    state.aiming = false;
    state.shotInProgress = false;
    state.winner = null;
    updateHud('Drag from the cue ball to aim. Release to shoot.');
    syncScores();
  }

  function syncScores() {
    score1El.textContent = state.scores[0];
    score2El.textContent = state.scores[1];
    turnEl.textContent = `Player ${state.turn + 1}`;
  }

  function updateHud(text) { messageEl.textContent = text; }

  function getPointerPosition(event) {
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    return { x: (event.clientX - rect.left) * scaleX, y: (event.clientY - rect.top) * scaleY };
  }

  function ballsMoving() { return state.balls.some((ball) => Math.hypot(ball.vx, ball.vy) > 0.08); }

  function resolveWalls(ball) {
    if (ball.x < ballRadius) { ball.x = ballRadius; ball.vx *= -0.9; }
    if (ball.x > canvas.width - ballRadius) { ball.x = canvas.width - ballRadius; ball.vx *= -0.9; }
    if (ball.y < ballRadius) { ball.y = ballRadius; ball.vy *= -0.9; }
    if (ball.y > canvas.height - ballRadius) { ball.y = canvas.height - ballRadius; ball.vy *= -0.9; }
  }

  function handlePocketing(ball, index) {
    for (const pocket of pockets) {
      if (Math.hypot(ball.x - pocket.x, ball.y - pocket.y) < pocketRadius) {
        if (ball.cue) {
          ball.x = 220;
          ball.y = 280;
          ball.vx = 0;
          ball.vy = 0;
          state.turn = 1 - state.turn;
          updateHud(`Cue ball pocketed. Player ${state.turn + 1} gets ball-in-hand.`);
          syncScores();
          return;
        }
        state.balls.splice(index, 1);
        state.scores[state.turn] += 1;
        updateHud(`Player ${state.turn + 1} scored!`);
        if (state.scores[state.turn] >= winScore) {
          state.winner = state.turn;
          updateHud(`Player ${state.turn + 1} wins Skomar!`);
        }
        syncScores();
        return;
      }
    }
  }

  function collide(a, b) {
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const distance = Math.hypot(dx, dy);
    if (distance === 0 || distance > ballRadius * 2) return;
    const nx = dx / distance;
    const ny = dy / distance;
    const overlap = ballRadius * 2 - distance;
    a.x -= nx * overlap / 2;
    a.y -= ny * overlap / 2;
    b.x += nx * overlap / 2;
    b.y += ny * overlap / 2;
    const dvx = a.vx - b.vx;
    const dvy = a.vy - b.vy;
    const impact = dvx * nx + dvy * ny;
    if (impact > 0) return;
    const impulse = impact;
    a.vx -= impulse * nx;
    a.vy -= impulse * ny;
    b.vx += impulse * nx;
    b.vy += impulse * ny;
  }

  function step() {
    if (!state.winner) {
      for (const ball of state.balls) {
        ball.x += ball.vx;
        ball.y += ball.vy;
        ball.vx *= friction;
        ball.vy *= friction;
        if (Math.abs(ball.vx) < 0.01) ball.vx = 0;
        if (Math.abs(ball.vy) < 0.01) ball.vy = 0;
        resolveWalls(ball);
      }
      for (let i = 0; i < state.balls.length; i += 1) {
        for (let j = i + 1; j < state.balls.length; j += 1) {
          collide(state.balls[i], state.balls[j]);
        }
      }
      for (let i = state.balls.length - 1; i >= 0; i -= 1) {
        handlePocketing(state.balls[i], i);
      }
      if (state.shotInProgress && !ballsMoving()) {
        state.shotInProgress = false;
        if (!state.winner) {
          state.turn = 1 - state.turn;
          updateHud(`Player ${state.turn + 1}'s turn.`);
          syncScores();
        }
      }
    }
    draw();
    requestAnimationFrame(step);
  }

  function drawTable() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#5b371a';
    roundRect(0, 0, canvas.width, canvas.height, 28, true, false);
    ctx.fillStyle = '#0f6b4a';
    roundRect(24, 24, canvas.width - 48, canvas.height - 48, 18, true, false);
    ctx.fillStyle = '#181818';
    pockets.forEach((pocket) => { ctx.beginPath(); ctx.arc(pocket.x, pocket.y, pocketRadius, 0, Math.PI * 2); ctx.fill(); });
  }

  function drawBalls() {
    for (const ball of state.balls) {
      ctx.beginPath();
      ctx.fillStyle = ball.color;
      ctx.arc(ball.x, ball.y, ballRadius, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,0.35)';
      ctx.lineWidth = 2;
      ctx.stroke();
    }
  }

  function drawAim() {
    if (!state.aiming || !state.pointer || state.winner) return;
    const cue = state.balls[0];
    ctx.beginPath();
    ctx.setLineDash([10, 8]);
    ctx.moveTo(cue.x, cue.y);
    ctx.lineTo(state.pointer.x, state.pointer.y);
    ctx.strokeStyle = '#f4d35e';
    ctx.lineWidth = 3;
    ctx.stroke();
    ctx.setLineDash([]);
  }

  function draw() { drawTable(); drawAim(); drawBalls(); }

  function roundRect(x, y, width, height, radius, fill, stroke) {
    const r = Math.min(radius, width / 2, height / 2);
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + width, y, x + width, y + height, r);
    ctx.arcTo(x + width, y + height, x, y + height, r);
    ctx.arcTo(x, y + height, x, y, r);
    ctx.arcTo(x, y, x + width, y, r);
    ctx.closePath();
    if (fill) ctx.fill();
    if (stroke) ctx.stroke();
  }

  function canShoot() { return !state.shotInProgress && !state.winner && !ballsMoving(); }

  canvas.addEventListener('pointerdown', (event) => {
    if (!canShoot()) return;
    const pointer = getPointerPosition(event);
    const cue = state.balls[0];
    if (Math.hypot(pointer.x - cue.x, pointer.y - cue.y) <= 32) {
      state.aiming = true;
      state.pointer = pointer;
      canvas.setPointerCapture(event.pointerId);
    }
  });

  canvas.addEventListener('pointermove', (event) => {
    if (!state.aiming) return;
    state.pointer = getPointerPosition(event);
  });

  canvas.addEventListener('pointerup', (event) => {
    if (!state.aiming) return;
    const pointer = getPointerPosition(event);
    const cue = state.balls[0];
    const dx = cue.x - pointer.x;
    const dy = cue.y - pointer.y;
    cue.vx = dx * 0.08;
    cue.vy = dy * 0.08;
    state.aiming = false;
    state.pointer = null;
    state.shotInProgress = true;
    updateHud(`Player ${state.turn + 1} shot.`);
    if (event.pointerId !== undefined) canvas.releasePointerCapture(event.pointerId);
  });

  resetBtn.addEventListener('click', resetGame);

  resetGame();
  step();
})();
