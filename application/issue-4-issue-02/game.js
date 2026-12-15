(() => {
  const canvas = document.getElementById('table');
  const ctx = canvas.getContext('2d');
  const score1El = document.getElementById('score-1');
  const score2El = document.getElementById('score-2');
  const turnEl = document.getElementById('turn-indicator');
  const messageEl = document.getElementById('message');
  const resetBtn = document.getElementById('reset');

  const board = { left: 24, top: 24, right: canvas.width - 24, bottom: canvas.height - 24 };
  const pockets = [
    { x: board.left, y: board.top }, { x: canvas.width / 2, y: board.top }, { x: board.right, y: board.top },
    { x: board.left, y: board.bottom }, { x: canvas.width / 2, y: board.bottom }, { x: board.right, y: board.bottom }
  ];
  const pocketRadius = 27;
  const ballRadius = 12;
  const ballDiameter = ballRadius * 2;
  const friction = 0.992;
  const cushionBounce = 0.93;
  const minShotDistance = 16;
  const maxShotDistance = 260;
  const aimPower = 0.115;
  const targetScore = 70;
  const state = {
    balls: [],
    turn: 0,
    scores: [0, 0],
    aiming: false,
    shotInProgress: false,
    pointer: null,
    winner: null,
    lastShot: null,
    awaitingResult: false
  };

  const cueBall = () => ({ id: 'cue', x: 220, y: 280, vx: 0, vy: 0, color: '#f5f1e8', cue: true, pocketed: false });
  const targetBalls = () => [
    { id: 'red', x: 612, y: 280, vx: 0, vy: 0, color: '#d94848', pocketed: false, category: 'red' },
    { id: 'white-2', x: 672, y: 250, vx: 0, vy: 0, color: '#f0efe8', pocketed: false, category: 'white' },
    { id: 'white-3', x: 672, y: 310, vx: 0, vy: 0, color: '#f0efe8', pocketed: false, category: 'white' },
    { id: 'k1', x: 726, y: 224, vx: 0, vy: 0, color: '#f7b731', pocketed: false, category: 'pin' },
    { id: 'k2', x: 726, y: 280, vx: 0, vy: 0, color: '#4ecdc4', pocketed: false, category: 'pin' },
    { id: 'k3', x: 726, y: 336, vx: 0, vy: 0, color: '#9b5de5', pocketed: false, category: 'pin' }
  ];

  function resetGame() {
    state.balls = [cueBall(), ...targetBalls()];
    state.turn = 0;
    state.scores = [0, 0];
    state.aiming = false;
    state.shotInProgress = false;
    state.pointer = null;
    state.winner = null;
    state.lastShot = null;
    state.awaitingResult = false;
    updateHud('Aim the red ball into a white ball, then let the bander do the rest.');
    syncScores();
  }

  function syncScores() {
    score1El.textContent = state.scores[0];
    score2El.textContent = state.scores[1];
    turnEl.textContent = `Player ${state.turn + 1}`;
  }

  function updateHud(text) {
    messageEl.textContent = text;
  }

  function getPointerPosition(event) {
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    return { x: (event.clientX - rect.left) * scaleX, y: (event.clientY - rect.top) * scaleY };
  }

  function ballsMoving() {
    return state.balls.some((ball) => Math.hypot(ball.vx, ball.vy) > 0.02);
  }

  function resolveWalls(ball) {
    if (ball.x < board.left + ballRadius) { ball.x = board.left + ballRadius; ball.vx = Math.abs(ball.vx) * cushionBounce; }
    if (ball.x > board.right - ballRadius) { ball.x = board.right - ballRadius; ball.vx = -Math.abs(ball.vx) * cushionBounce; }
    if (ball.y < board.top + ballRadius) { ball.y = board.top + ballRadius; ball.vy = Math.abs(ball.vy) * cushionBounce; }
    if (ball.y > board.bottom - ballRadius) { ball.y = board.bottom - ballRadius; ball.vy = -Math.abs(ball.vy) * cushionBounce; }
  }

  function pocketForBall(ball) {
    for (const pocket of pockets) {
      if (Math.hypot(ball.x - pocket.x, ball.y - pocket.y) < pocketRadius) {
        return pocket;
      }
    }
    return null;
  }

  function scorePocketedBall(ball, pocketedBalls) {
    if (ball.category === 'red') {
      state.scores[1 - state.turn] += 4;
      pocketedBalls.push('red');
      updateHud(`Red ball pocketed by Player ${state.turn + 1}; 4 points to Player ${2 - state.turn}.`);
      return;
    }
    if (ball.category === 'white') {
      state.scores[state.turn] += 2;
      pocketedBalls.push('white');
      updateHud(`White ball pocketed; Player ${state.turn + 1} gains 2 points.`);
      return;
    }
    if (ball.id === 'k2') {
      state.scores[state.turn] += 2;
      pocketedBalls.push('pin');
      updateHud(`Kegle down; Player ${state.turn + 1} gains 2 points.`);
      return;
    }
    if (ball.id === 'k1') {
      state.scores[state.turn] += 2;
      pocketedBalls.push('pin');
      updateHud(`Kegle down; Player ${state.turn + 1} gains 2 points.`);
      return;
    }
    if (ball.id === 'k3') {
      state.scores[state.turn] += 2;
      pocketedBalls.push('pin');
      updateHud(`Kegle down; Player ${state.turn + 1} gains 2 points.`);
    }
  }

  function evaluateShot() {
    if (!state.lastShot) return;
    const { cuePocketed, pocketedBalls, hitWhite, hitRed, hitPins } = state.lastShot;
    if (cuePocketed || hitRed) {
      state.scores[1 - state.turn] += 2;
      updateHud('Foul! Cue or red ball contact gives the opponent 2 points.');
    } else if (hitWhite) {
      state.scores[state.turn] += 4;
      updateHud(`Player ${state.turn + 1} hit the other white ball for 4 points.`);
    } else if (hitPins) {
      state.scores[state.turn] += 2 * hitPins;
      updateHud(`Player ${state.turn + 1} knocked down ${hitPins} kegler.`);
    } else if (pocketedBalls.length > 0) {
      updateHud(`Player ${state.turn + 1} pocketed ${pocketedBalls.length} ball(s).`);
    } else {
      updateHud(`Player ${state.turn + 1} missed.`);
    }

    if (state.scores[state.turn] >= targetScore) {
      state.winner = state.turn;
      updateHud(`Player ${state.turn + 1} wins Skomar!`);
    }
    syncScores();
    state.lastShot = null;
  }

  function collide(a, b) {
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const distance = Math.hypot(dx, dy);
    if (distance === 0 || distance >= ballDiameter) return false;
    const nx = dx / distance;
    const ny = dy / distance;
    const overlap = ballDiameter - distance;
    a.x -= nx * overlap / 2;
    a.y -= ny * overlap / 2;
    b.x += nx * overlap / 2;
    b.y += ny * overlap / 2;

    const dvx = a.vx - b.vx;
    const dvy = a.vy - b.vy;
    const relativeVelocity = dvx * nx + dvy * ny;
    if (relativeVelocity > 0) return true;

    const restitution = 0.98;
    const impulse = -(1 + restitution) * relativeVelocity / 2;
    const impulseX = impulse * nx;
    const impulseY = impulse * ny;
    a.vx += impulseX;
    a.vy += impulseY;
    b.vx -= impulseX;
    b.vy -= impulseY;
    return true;
  }

  function resolveCollisions() {
    for (let pass = 0; pass < 4; pass += 1) {
      let anyCollision = false;
      for (let i = 0; i < state.balls.length; i += 1) {
        for (let j = i + 1; j < state.balls.length; j += 1) {
          anyCollision = collide(state.balls[i], state.balls[j]) || anyCollision;
        }
      }
      if (!anyCollision) break;
    }
  }

  function handlePocketing(ball, index, pocketedBalls) {
    const pocket = pocketForBall(ball);
    if (!pocket) return;
    ball.pocketed = true;
    if (ball.cue) {
      state.lastShot.cuePocketed = true;
      ball.x = 220;
      ball.y = 280;
      ball.vx = 0;
      ball.vy = 0;
      return;
    }
    if (ball.category === 'white') state.lastShot.hitWhite = true;
    if (ball.category === 'pin') state.lastShot.hitPins += ball.id === 'k2' ? 3 : 1;
    if (ball.category === 'red') state.lastShot.hitRed = true;
    pocketedBalls.push(ball.id);
    scorePocketedBall(ball, pocketedBalls);
    state.balls.splice(index, 1);
  }

  function advancePhysics() {
    if (!state.lastShot) {
      state.lastShot = { cuePocketed: false, pocketedBalls: [], hitWhite: false, hitRed: false, hitPins: 0 };
    }
    for (const ball of state.balls) {
      ball.x += ball.vx;
      ball.y += ball.vy;
      ball.vx *= friction;
      ball.vy *= friction;
      if (Math.abs(ball.vx) < 0.005) ball.vx = 0;
      if (Math.abs(ball.vy) < 0.005) ball.vy = 0;
      resolveWalls(ball);
    }
    resolveCollisions();
    for (let i = state.balls.length - 1; i >= 0; i -= 1) {
      handlePocketing(state.balls[i], i, state.lastShot.pocketedBalls);
    }
  }

  function step() {
    if (!state.winner) {
      advancePhysics();
      if (state.shotInProgress && !ballsMoving()) {
        state.shotInProgress = false;
        evaluateShot();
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
    roundRect(board.left, board.top, board.right - board.left, board.bottom - board.top, 18, true, false);
    ctx.fillStyle = '#181818';
    pockets.forEach((pocket) => { ctx.beginPath(); ctx.arc(pocket.x, pocket.y, pocketRadius, 0, Math.PI * 2); ctx.fill(); });
  }

  function drawBallSymbol(ball) {
    if (ball.category !== 'pin') return;
    ctx.strokeStyle = 'rgba(255,255,255,0.65)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(ball.x - 4, ball.y - 4);
    ctx.lineTo(ball.x + 4, ball.y + 4);
    ctx.moveTo(ball.x + 4, ball.y - 4);
    ctx.lineTo(ball.x - 4, ball.y + 4);
    ctx.stroke();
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
      drawBallSymbol(ball);
    }
  }

  function drawAim() {
    if (!state.aiming || !state.pointer || state.winner) return;
    const cue = state.balls[0];
    const dx = cue.x - state.pointer.x;
    const dy = cue.y - state.pointer.y;
    const distance = Math.min(Math.hypot(dx, dy), maxShotDistance);
    const length = Math.hypot(dx, dy) || 1;
    const lineEnd = {
      x: cue.x + (dx / length) * distance,
      y: cue.y + (dy / length) * distance
    };
    ctx.beginPath();
    ctx.setLineDash([10, 8]);
    ctx.moveTo(cue.x, cue.y);
    ctx.lineTo(lineEnd.x, lineEnd.y);
    ctx.strokeStyle = '#f4d35e';
    ctx.lineWidth = 3;
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.beginPath();
    ctx.moveTo(cue.x, cue.y);
    ctx.lineTo(state.pointer.x, state.pointer.y);
    ctx.strokeStyle = 'rgba(244, 211, 94, 0.22)';
    ctx.lineWidth = 10;
    ctx.stroke();
  }

  function drawPowerMeter() {
    if (!state.aiming || !state.pointer || state.winner) return;
    const cue = state.balls[0];
    const strength = Math.min(Math.max(Math.hypot(cue.x - state.pointer.x, cue.y - state.pointer.y), minShotDistance), maxShotDistance);
    const pct = (strength - minShotDistance) / (maxShotDistance - minShotDistance);
    const meterX = 24;
    const meterY = canvas.height - 18;
    const meterWidth = canvas.width - 48;
    ctx.fillStyle = 'rgba(255,255,255,0.14)';
    roundRect(meterX, meterY, meterWidth, 8, 4, true, false);
    ctx.fillStyle = '#f4d35e';
    roundRect(meterX, meterY, meterWidth * pct, 8, 4, true, false);
  }

  function draw() { drawTable(); drawAim(); drawBalls(); drawPowerMeter(); }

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
    if (Math.hypot(pointer.x - cue.x, pointer.y - cue.y) <= 34) {
      state.aiming = true;
      state.pointer = pointer;
      canvas.setPointerCapture(event.pointerId);
    }
  });

  canvas.addEventListener('pointermove', (event) => {
    if (!state.aiming) return;
    state.pointer = getPointerPosition(event);
    const cue = state.balls[0];
    const shotStrength = Math.min(Math.max(Math.hypot(cue.x - state.pointer.x, cue.y - state.pointer.y), minShotDistance), maxShotDistance);
    updateHud(`Player ${state.turn + 1} aiming with power ${Math.round((shotStrength / maxShotDistance) * 100)}%.`);
  });

  canvas.addEventListener('pointerup', (event) => {
    if (!state.aiming) return;
    const pointer = getPointerPosition(event);
    const cue = state.balls[0];
    const dx = cue.x - pointer.x;
    const dy = cue.y - pointer.y;
    const distance = Math.min(Math.max(Math.hypot(dx, dy), minShotDistance), maxShotDistance);
    const speed = distance * aimPower;
    const length = Math.hypot(dx, dy) || 1;
    cue.vx = (dx / length) * speed;
    cue.vy = (dy / length) * speed;
    state.aiming = false;
    state.pointer = null;
    state.shotInProgress = true;
    state.lastShot = { cuePocketed: false, pocketedBalls: [], hitWhite: false, hitRed: false, hitPins: 0 };
    updateHud(`Player ${state.turn + 1} shot.`);
    if (event.pointerId !== undefined) canvas.releasePointerCapture(event.pointerId);
  });

  resetBtn.addEventListener('click', resetGame);

  window.SkomarGame = {
    state,
    resetGame,
    ballsMoving,
    canShoot,
    getPointerPosition,
    resolveWalls,
    collide,
    stepOnce: () => {
      if (state.winner) return state;
      advancePhysics();
      if (state.shotInProgress && !ballsMoving()) {
        state.shotInProgress = false;
        evaluateShot();
        if (!state.winner) {
          state.turn = 1 - state.turn;
          updateHud(`Player ${state.turn + 1}'s turn.`);
          syncScores();
        }
      }
      return state;
    }
  };

  resetGame();
  step();
})();
