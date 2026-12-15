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
  const friction = 0.992;
  const cushionBounce = 0.94;
  const minShotDistance = 16;
  const maxShotDistance = 260;
  const aimPower = 0.112;
  const targetScore = 70;
  const pinCross = [
    { id: 'pin-north', x: 640, y: 230 },
    { id: 'pin-west', x: 610, y: 280 },
    { id: 'pin-center', x: 640, y: 280 },
    { id: 'pin-east', x: 670, y: 280 },
    { id: 'pin-south', x: 640, y: 330 }
  ];

  const state = {
    balls: [],
    pins: [],
    turn: 0,
    scores: [0, 0],
    aiming: false,
    shotInProgress: false,
    pointer: null,
    winner: null,
    lastShot: null
  };

  const cueBall = () => ({ id: 'cue', x: 220, y: 280, vx: 0, vy: 0, color: '#f5f1e8', cue: true, pocketed: false });
  const redBall = () => ({ id: 'red', x: 430, y: 280, vx: 0, vy: 0, color: '#d94848', pocketed: false, category: 'red' });
  const whiteBalls = () => [
    { id: 'white-1', x: 300, y: 245, vx: 0, vy: 0, color: '#f0efe8', pocketed: false, category: 'white' },
    { id: 'white-2', x: 300, y: 315, vx: 0, vy: 0, color: '#f0efe8', pocketed: false, category: 'white' }
  ];
  const pins = () => pinCross.map((pin) => ({ ...pin, vx: 0, vy: 0, standing: true }));

  function resetGame() {
    state.balls = [cueBall(), redBall(), ...whiteBalls()];
    state.pins = pins();
    state.turn = 0;
    state.scores = [0, 0];
    state.aiming = false;
    state.shotInProgress = false;
    state.pointer = null;
    state.winner = null;
    state.lastShot = null;
    updateHud('Aim the red ball directly. White balls and cushions create scoring chances on the pins.');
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
    return state.balls.some((ball) => Math.hypot(ball.vx, ball.vy) > 0.02) || state.pins.some((pin) => Math.hypot(pin.vx, pin.vy) > 0.02);
  }

  function resolveWalls(ball) {
    if (ball.x < board.left + ballRadius) { ball.x = board.left + ballRadius; ball.vx = Math.abs(ball.vx) * cushionBounce; }
    if (ball.x > board.right - ballRadius) { ball.x = board.right - ballRadius; ball.vx = -Math.abs(ball.vx) * cushionBounce; }
    if (ball.y < board.top + ballRadius) { ball.y = board.top + ballRadius; ball.vy = Math.abs(ball.vy) * cushionBounce; }
    if (ball.y > board.bottom - ballRadius) { ball.y = board.bottom - ballRadius; ball.vy = -Math.abs(ball.vy) * cushionBounce; }
  }

  function resolvePinWalls(pin) {
    if (pin.x < board.left + 8) { pin.x = board.left + 8; pin.vx = Math.abs(pin.vx) * cushionBounce; }
    if (pin.x > board.right - 8) { pin.x = board.right - 8; pin.vx = -Math.abs(pin.vx) * cushionBounce; }
    if (pin.y < board.top + 8) { pin.y = board.top + 8; pin.vy = Math.abs(pin.vy) * cushionBounce; }
    if (pin.y > board.bottom - 8) { pin.y = board.bottom - 8; pin.vy = -Math.abs(pin.vy) * cushionBounce; }
  }

  function pocketForBall(ball) {
    for (const pocket of pockets) {
      if (Math.hypot(ball.x - pocket.x, ball.y - pocket.y) < pocketRadius) {
        return pocket;
      }
    }
    return null;
  }

  function transferMotion(first, second) {
    const dx = second.x - first.x;
    const dy = second.y - first.y;
    const distance = Math.hypot(dx, dy) || 1;
    const overlap = ballRadius * 2 - distance;
    const nx = dx / distance;
    const ny = dy / distance;
    if (overlap > 0) {
      first.x -= nx * (overlap / 2);
      first.y -= ny * (overlap / 2);
      second.x += nx * (overlap / 2);
      second.y += ny * (overlap / 2);
    }
    const relativeVelocity = (first.vx - second.vx) * nx + (first.vy - second.vy) * ny;
    if (relativeVelocity <= 0) return;
    first.vx -= relativeVelocity * nx;
    first.vy -= relativeVelocity * ny;
    second.vx += relativeVelocity * nx;
    second.vy += relativeVelocity * ny;
  }

  function collideBalls() {
    const activeBalls = state.balls.filter((ball) => !ball.pocketed);
    for (let index = 0; index < activeBalls.length; index += 1) {
      for (let other = index + 1; other < activeBalls.length; other += 1) {
        const ballA = activeBalls[index];
        const ballB = activeBalls[other];
        const distance = Math.hypot(ballA.x - ballB.x, ballA.y - ballB.y);
        if (distance < ballRadius * 2 - 0.1) transferMotion(ballA, ballB);
      }
    }
  }

  function collidePins() {
    for (const pin of state.pins) {
      if (!pin.standing) continue;
      for (const ball of state.balls) {
        if (ball.pocketed) continue;
        const distance = Math.hypot(ball.x - pin.x, ball.y - pin.y);
        if (distance < ballRadius + 6) {
          const dx = pin.x - ball.x;
          const dy = pin.y - ball.y;
          const length = Math.hypot(dx, dy) || 1;
          const impulse = Math.max(Math.hypot(ball.vx, ball.vy), 3.5);
          pin.vx += (dx / length) * impulse * 0.6;
          pin.vy += (dy / length) * impulse * 0.6;
          pin.standing = false;
          state.lastShot.pinHits += 1;
          if (pin.id === 'pin-center') state.lastShot.kingDown = true;
        }
      }
    }
  }

  function scorePocketedBall(ball) {
    if (ball.category === 'red') {
      state.scores[1 - state.turn] += 4;
      state.lastShot.redPocketed = true;
      updateHud(`Red ball pocketed. Player ${2 - state.turn} gains 4 points.`);
      return;
    }
    if (ball.category === 'white') {
      state.scores[state.turn] += 2;
      state.lastShot.whitePocketed += 1;
      updateHud(`White ball pocketed. Player ${state.turn + 1} gains 2 points.`);
    }
  }

  function scorePinResult() {
    const { pinHits, kingDown, allPinsDown, redPocketed, whitePocketed, touchedCushion } = state.lastShot;
    if (allPinsDown) {
      state.scores[state.turn] += 16;
      updateHud(`All five kegler fell. Player ${state.turn + 1} gains 16 points.`);
      return;
    }
    if (kingDown && pinHits === 1) {
      state.scores[state.turn] += 6;
      updateHud(`The king fell alone. Player ${state.turn + 1} gains 6 points.`);
      return;
    }
    if (redPocketed || whitePocketed > 0) return;
    if (pinHits > 0) {
      state.scores[state.turn] += pinHits * 2;
      updateHud(`Pins fell. Player ${state.turn + 1} gains ${pinHits * 2} points.`);
      return;
    }
    if (touchedCushion && state.lastShot.hitWhite) {
      state.scores[1 - state.turn] += 4;
      updateHud(`Skæve/direct hit. Player ${2 - state.turn} gains 4 points.`);
      return;
    }
    if (state.lastShot.hitWhite && !state.lastShot.hitRed) {
      state.scores[1 - state.turn] += 4;
      updateHud(`White contact without red. Player ${2 - state.turn} gains 4 points.`);
    }
  }

  function evaluateShot() {
    if (!state.lastShot) return;
    if (state.lastShot.redPocketed || state.lastShot.whitePocketed > 0) {
      if (state.lastShot.redPocketed && state.lastShot.whitePocketed > 0) {
        state.scores[state.turn] += 0;
      }
      if (state.lastShot.redPocketed) state.lastShot.hitRed = true;
    }
    if (state.lastShot.redPocketed) {
      state.lastShot.cannotCombine = true;
      state.lastShot.whitePocketed = 0;
    }
    scorePinResult();
    if (state.scores[state.turn] >= targetScore) {
      state.winner = state.turn;
      updateHud(`Player ${state.turn + 1} wins with ${state.scores[state.turn]} points.`);
      return;
    }
    state.turn = 1 - state.turn;
    syncScores();
    updateHud(`Player ${state.turn + 1}'s turn.`);
  }

  function advancePhysics() {
    for (const ball of state.balls) {
      if (ball.pocketed) continue;
      ball.x += ball.vx;
      ball.y += ball.vy;
      ball.vx *= friction;
      ball.vy *= friction;
      if (Math.hypot(ball.vx, ball.vy) < 0.02) {
        ball.vx = 0;
        ball.vy = 0;
      }
      resolveWalls(ball);
      if (ball === state.balls[0] && pocketForBall(ball)) {
        ball.pocketed = true;
        ball.vx = 0;
        ball.vy = 0;
        state.lastShot.cuePocketed = true;
        updateHud('Cue ball pocketed. Turn ends and the cue ball resets.');
      }
      if (ball !== state.balls[0] && pocketForBall(ball)) {
        ball.pocketed = true;
        ball.vx = 0;
        ball.vy = 0;
        scorePocketedBall(ball);
      }
    }
    collideBalls();
    collidePins();
    for (const pin of state.pins) {
      if (!pin.standing) {
        pin.x += pin.vx;
        pin.y += pin.vy;
        pin.vx *= 0.96;
        pin.vy *= 0.96;
        resolvePinWalls(pin);
        if (Math.hypot(pin.vx, pin.vy) < 0.02) {
          pin.vx = 0;
          pin.vy = 0;
        }
      }
    }
    state.lastShot.allPinsDown = state.pins.every((pin) => !pin.standing);
    state.lastShot.touchedCushion = state.lastShot.touchedCushion || state.balls.some((ball) => !ball.pocketed && (ball.x <= board.left + ballRadius || ball.x >= board.right - ballRadius || ball.y <= board.top + ballRadius || ball.y >= board.bottom - ballRadius));
  }

  function resetCueIfNeeded() {
    const cue = state.balls[0];
    if (cue.pocketed) {
      cue.pocketed = false;
      cue.x = 220;
      cue.y = 280;
      cue.vx = 0;
      cue.vy = 0;
    }
  }

  function step() {
    if (!state.winner) {
      advancePhysics();
      if (state.shotInProgress && !ballsMoving()) {
        state.shotInProgress = false;
        evaluateShot();
        resetCueIfNeeded();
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

  function drawPin(pin) {
    if (!pin.standing && Math.hypot(pin.vx, pin.vy) === 0) return;
    ctx.save();
    ctx.translate(pin.x, pin.y);
    const angle = Math.atan2(pin.vy, pin.vx) || 0;
    ctx.rotate(angle);
    ctx.fillStyle = '#e9d8a6';
    ctx.beginPath();
    ctx.moveTo(0, -14);
    ctx.lineTo(10, 8);
    ctx.lineTo(-10, 8);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = '#b08968';
    ctx.fillRect(-4, 8, 8, 6);
    ctx.restore();
    if (!pin.standing) {
      ctx.strokeStyle = '#f4d35e';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(pin.x, pin.y, 11, 0, Math.PI * 2);
      ctx.stroke();
    }
  }

  function drawBalls() {
    for (const ball of state.balls) {
      if (ball.pocketed) continue;
      ctx.beginPath();
      ctx.fillStyle = ball.color;
      ctx.arc(ball.x, ball.y, ballRadius, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,0.35)';
      ctx.lineWidth = 2;
      ctx.stroke();
    }
    state.pins.forEach(drawPin);
  }

  function drawAim() {
    if (!state.aiming || !state.pointer || state.winner) return;
    const cue = state.balls[0];
    const dx = cue.x - state.pointer.x;
    const dy = cue.y - state.pointer.y;
    const distance = Math.min(Math.hypot(dx, dy), maxShotDistance);
    const length = Math.hypot(dx, dy) || 1;
    const lineEnd = { x: cue.x + (dx / length) * distance, y: cue.y + (dy / length) * distance };
    ctx.beginPath();
    ctx.setLineDash([10, 8]);
    ctx.moveTo(cue.x, cue.y);
    ctx.lineTo(lineEnd.x, lineEnd.y);
    ctx.strokeStyle = '#f4d35e';
    ctx.lineWidth = 3;
    ctx.stroke();
    ctx.setLineDash([]);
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
    state.lastShot = { cuePocketed: false, redPocketed: false, whitePocketed: 0, pinHits: 0, kingDown: false, allPinsDown: false, touchedCushion: false, hitWhite: false, hitRed: false };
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
    collideBalls,
    stepOnce: () => {
      if (state.winner) return state;
      advancePhysics();
      if (state.shotInProgress && !ballsMoving()) {
        state.shotInProgress = false;
        evaluateShot();
        resetCueIfNeeded();
      }
      return state;
    }
  };

  resetGame();
  step();
})();
