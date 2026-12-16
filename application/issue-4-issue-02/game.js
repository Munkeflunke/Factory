(() => {
  const canvas = document.getElementById('table');
  const ctx = canvas.getContext('2d');
  const score1El = document.getElementById('score-1');
  const score2El = document.getElementById('score-2');
  const turnEl = document.getElementById('turn-indicator');
  const messageEl = document.getElementById('message');
  const resetBtn = document.getElementById('reset');

  const board = { left: 24, top: 24, right: canvas.width - 24, bottom: canvas.height - 24 };
  const tableCenter = { x: canvas.width / 2, y: canvas.height / 2 };
  const pockets = [
    { x: board.left, y: board.top }, { x: canvas.width / 2, y: board.top }, { x: board.right, y: board.top },
    { x: board.left, y: board.bottom }, { x: canvas.width / 2, y: board.bottom }, { x: board.right, y: board.bottom }
  ];
  const pocketRadius = 27;
  const ballRadius = 12;
  const pinRadius = 8;
  const friction = 0.992;
  const pinFriction = 0.987;
  const cushionBounce = 0.94;
  const minShotDistance = 16;
  const maxShotDistance = 260;
  const aimPower = 0.112;
  const targetScore = 70;
  const pinCross = [
    { id: 'pin-north', x: tableCenter.x, y: tableCenter.y - 50 },
    { id: 'pin-west', x: tableCenter.x - 30, y: tableCenter.y },
    { id: 'pin-center', x: tableCenter.x, y: tableCenter.y },
    { id: 'pin-east', x: tableCenter.x + 30, y: tableCenter.y },
    { id: 'pin-south', x: tableCenter.x, y: tableCenter.y + 50 }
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
  const pins = () => pinCross.map((pin) => ({ ...pin, vx: 0, vy: 0, standing: true, fellThisShot: false }));

  function resetGame() {
    state.balls = [redBall(), ...whiteBalls()];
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
    return state.balls.some((ball) => !ball.pocketed && Math.hypot(ball.vx, ball.vy) > 0.02) ||
      state.pins.some((pin) => Math.hypot(pin.vx, pin.vy) > 0.02);
  }

  function resolveWalls(ball, log) {
    let hitCushion = false;
    if (ball.x < board.left + ballRadius) { ball.x = board.left + ballRadius; ball.vx = Math.abs(ball.vx) * cushionBounce; hitCushion = true; }
    if (ball.x > board.right - ballRadius) { ball.x = board.right - ballRadius; ball.vx = -Math.abs(ball.vx) * cushionBounce; hitCushion = true; }
    if (ball.y < board.top + ballRadius) { ball.y = board.top + ballRadius; ball.vy = Math.abs(ball.vy) * cushionBounce; hitCushion = true; }
    if (ball.y > board.bottom - ballRadius) { ball.y = board.bottom - ballRadius; ball.vy = -Math.abs(ball.vy) * cushionBounce; hitCushion = true; }
    if (hitCushion && log && !log.cushionHits.includes(ball.id)) {
      log.cushionHits.push(ball.id);
    }
  }

  function resolvePinWalls(pin) {
    if (pin.x < board.left + pinRadius) { pin.x = board.left + pinRadius; pin.vx = Math.abs(pin.vx) * cushionBounce; }
    if (pin.x > board.right - pinRadius) { pin.x = board.right - pinRadius; pin.vx = -Math.abs(pin.vx) * cushionBounce; }
    if (pin.y < board.top + pinRadius) { pin.y = board.top + pinRadius; pin.vy = Math.abs(pin.vy) * cushionBounce; }
    if (pin.y > board.bottom - pinRadius) { pin.y = board.bottom - pinRadius; pin.vy = -Math.abs(pin.vy) * cushionBounce; }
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
    const overlap = (first.radius || ballRadius) + (second.radius || ballRadius) - distance;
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

  function classifyBall(ball) {
    if (ball.category === 'red') return 'red';
    if (ball.category === 'white') return 'white';
    return 'cue';
  }

  function applyShotScoring(log) {
    const points = [0, 0];
    const scoringPlayer = state.turn;
    const opponent = 1 - scoringPlayer;
    let foul = false;

    if (log.firstContact === 'white' && log.hitCushionAfterContact && log.redTouchedAfterCushion) points[scoringPlayer] += 6;
    if (log.firstContact === 'white' && log.hitCushionAfterContact && !log.redTouchedAfterCushion && log.pocketedWhite) points[scoringPlayer] += 2;
    if (log.firstContact === 'white' && !log.hitCushionAfterContact && log.pocketedWhite) points[scoringPlayer] += 2;
    if (log.firstContact === 'pin' && log.pinHitOrder.length > 0) {
      const pinPoints = log.pinHitOrder.reduce((total, pinId) => total + (pinId === 'pin-center' ? 6 : 2), 0);
      points[scoringPlayer] += pinPoints;
    }
    if (log.firstContact === 'white' && log.pocketedRed) {
      points[opponent] += 4;
      foul = true;
    }
    if (log.pocketedCue) {
      points[opponent] += 2;
      foul = true;
    }
    if (log.pocketedWhite && log.firstContact === 'red') points[opponent] += 2;

    state.scores[0] += points[0];
    state.scores[1] += points[1];
    if (foul) updateHud(`Foul. Player ${opponent + 1} receives the penalty points.`);
    syncScores();
  }

  function evaluateShot() {
    const log = state.lastShot;
    if (!log) return;
    applyShotScoring(log);
    if (state.scores[0] >= targetScore || state.scores[1] >= targetScore) {
      state.winner = state.scores[0] >= targetScore && state.scores[1] >= targetScore ? (state.scores[0] >= state.scores[1] ? 0 : 1) : (state.scores[0] >= targetScore ? 0 : 1);
      updateHud(`Player ${state.winner + 1} wins with ${state.scores[state.winner]} points.`);
      return;
    }
    state.turn = 1 - state.turn;
    syncScores();
    updateHud(`Turn over. Player ${state.turn + 1}, line up the red ball.`);
  }

  function finishShotIfStopped() {
    if (state.shotInProgress && !ballsMoving()) {
      for (const pin of state.pins) {
        pin.vx = 0;
        pin.vy = 0;
      }
      state.shotInProgress = false;
      evaluateShot();
    }
  }

  function advancePhysics() {
    if (!state.lastShot) {
      state.lastShot = {
        firstContact: null,
        hitCushionAfterContact: false,
        redTouchedAfterCushion: false,
        pinHitOrder: [],
        pocketedWhite: false,
        pocketedRed: false,
        pocketedCue: false,
        cushionHits: []
      };
    }
    for (const ball of state.balls) {
      if (ball.pocketed) continue;
      ball.x += ball.vx;
      ball.y += ball.vy;
      ball.vx *= friction;
      ball.vy *= friction;
      if (ball.x < board.left || ball.x > board.right || ball.y < board.top || ball.y > board.bottom) {
        resolveWalls(ball, state.lastShot);
      }
      const pocket = pocketForBall(ball);
      if (pocket) {
        ball.pocketed = true;
        ball.vx = 0;
        ball.vy = 0;
        if (ball.category === 'red') state.lastShot.pocketedRed = true;
        if (ball.category === 'white') state.lastShot.pocketedWhite = true;
        if (ball.cue) state.lastShot.pocketedCue = true;
      }
    }

    for (let i = 0; i < state.balls.length; i += 1) {
      for (let j = i + 1; j < state.balls.length; j += 1) {
        const a = state.balls[i];
        const b = state.balls[j];
        if (a.pocketed || b.pocketed) continue;
        const distance = Math.hypot(a.x - b.x, a.y - b.y);
        if (distance < ballRadius * 2 - 0.5) {
          const beforeA = { vx: a.vx, vy: a.vy };
          const beforeB = { vx: b.vx, vy: b.vy };
          transferMotion(a, b);
          const touched = [classifyBall(a), classifyBall(b)];
          if (!state.lastShot.firstContact) {
            if (touched.includes('red') && touched.includes('white')) state.lastShot.firstContact = 'white';
            else if (touched.includes('red') && touched.includes('cue')) state.lastShot.firstContact = 'cue';
          }
          if (touched.includes('red') && touched.includes('white') && state.lastShot.firstContact === 'white') {
            state.lastShot.redTouchedAfterCushion = state.lastShot.redTouchedAfterCushion || state.lastShot.hitCushionAfterContact;
          }
          if (a.category === 'red' || b.category === 'red') {
            const whiteHit = a.category === 'white' || b.category === 'white';
            if (whiteHit && !state.lastShot.firstContact) state.lastShot.firstContact = 'white';
            if (whiteHit && state.lastShot.hitCushionAfterContact) state.lastShot.redTouchedAfterCushion = true;
          }
        }
      }
    }

    for (const pin of state.pins) {
      if (!pin.standing) {
        pin.x += pin.vx;
        pin.y += pin.vy;
        pin.vx *= pinFriction;
        pin.vy *= pinFriction;
        resolvePinWalls(pin);
        continue;
      }
      for (const ball of state.balls) {
        if (ball.pocketed) continue;
        const distance = Math.hypot(ball.x - pin.x, ball.y - pin.y);
        if (distance < ballRadius + pinRadius) {
          const dx = pin.x - ball.x;
          const dy = pin.y - ball.y;
          const angle = Math.atan2(dy, dx);
          pin.standing = false;
          pin.fellThisShot = true;
          pin.vx = Math.cos(angle) * 2.6;
          pin.vy = Math.sin(angle) * 2.6;
          state.lastShot.pinHitOrder.push(pin.id);
          if (!state.lastShot.firstContact) state.lastShot.firstContact = 'pin';
        }
      }
    }

    if (state.lastShot.firstContact && state.lastShot.firstContact !== 'pin') {
      if (state.lastShot.cushionHits.length > 0) state.lastShot.hitCushionAfterContact = true;
    }
    finishShotIfStopped();
  }

  function drawBall(ball) {
    if (ball.pocketed) return;
    ctx.beginPath();
    ctx.fillStyle = ball.color;
    ctx.arc(ball.x, ball.y, ballRadius, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = 'rgba(255,255,255,0.2)';
    ctx.lineWidth = 2;
    ctx.stroke();
  }

  function drawPin(pin) {
    ctx.beginPath();
    ctx.fillStyle = pin.standing ? '#e7cf88' : '#b48f4a';
    ctx.arc(pin.x, pin.y, 8, 0, Math.PI * 2);
    ctx.fill();
  }

  function drawTable() {
    const gradient = ctx.createLinearGradient(0, 0, 0, canvas.height);
    gradient.addColorStop(0, '#147a52');
    gradient.addColorStop(1, '#0d5d40');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    ctx.fillStyle = '#5a3c23';
    ctx.fillRect(0, 0, canvas.width, 16);
    ctx.fillRect(0, canvas.height - 16, canvas.width, 16);
    ctx.fillRect(0, 0, 16, canvas.height);
    ctx.fillRect(canvas.width - 16, 0, 16, canvas.height);

    ctx.strokeStyle = '#2f1d13';
    ctx.lineWidth = 5;
    ctx.strokeRect(board.left, board.top, board.right - board.left, board.bottom - board.top);

    for (const pocket of pockets) {
      ctx.beginPath();
      ctx.fillStyle = '#111';
      ctx.arc(pocket.x, pocket.y, pocketRadius, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.strokeStyle = 'rgba(255,255,255,0.08)';
    ctx.lineWidth = 1;
    ctx.setLineDash([10, 10]);
    ctx.beginPath();
    ctx.arc(tableCenter.x, tableCenter.y, 92, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);

    for (const pin of state.pins) drawPin(pin);
    for (const ball of state.balls) drawBall(ball);

    if (state.aiming && state.pointer) {
      const redBall = state.balls.find((ball) => ball.category === 'red' && !ball.pocketed);
      if (redBall) {
        ctx.beginPath();
        ctx.strokeStyle = 'rgba(255,255,255,0.85)';
        ctx.lineWidth = 2;
        ctx.setLineDash([8, 8]);
        ctx.moveTo(redBall.x, redBall.y);
        ctx.lineTo(state.pointer.x, state.pointer.y);
        ctx.stroke();
        ctx.setLineDash([]);
      }
    }
  }

  function step() {
    advancePhysics();
    drawTable();
    requestAnimationFrame(step);
  }

  function beginShot(pointer) {
    if (state.winner !== null || state.shotInProgress || ballsMoving()) return;
    const redBall = state.balls.find((ball) => ball.category === 'red' && !ball.pocketed);
    if (!redBall) return;
    const distance = Math.hypot(pointer.x - redBall.x, pointer.y - redBall.y);
    if (distance > ballRadius * 2.2) return;
    state.aiming = true;
    state.pointer = pointer;
  }

  function updateShot(pointer) {
    if (!state.aiming) return;
    state.pointer = pointer;
  }

  function endShot(pointer) {
    if (!state.aiming || state.winner !== null) return;
    const redBall = state.balls.find((ball) => ball.category === 'red' && !ball.pocketed);
    if (!redBall) return;
    const dx = redBall.x - pointer.x;
    const dy = redBall.y - pointer.y;
    const rawDistance = Math.hypot(dx, dy);
    const distance = Math.min(maxShotDistance, Math.max(minShotDistance, rawDistance));
    redBall.vx = (dx / (rawDistance || 1)) * distance * aimPower;
    redBall.vy = (dy / (rawDistance || 1)) * distance * aimPower;
    state.lastShot = {
      firstContact: null,
      hitCushionAfterContact: false,
      redTouchedAfterCushion: false,
      pinHitOrder: [],
      pocketedWhite: false,
      pocketedRed: false,
      pocketedCue: false,
      cushionHits: []
    };
    state.aiming = false;
    state.pointer = null;
    state.shotInProgress = true;
    updateHud(`Player ${state.turn + 1} shot the red ball.`);
  }

  canvas.addEventListener('pointerdown', (event) => beginShot(getPointerPosition(event)));
  canvas.addEventListener('pointermove', (event) => updateShot(getPointerPosition(event)));
  window.addEventListener('pointerup', (event) => endShot(getPointerPosition(event)));
  resetBtn.addEventListener('click', resetGame);

  resetGame();
  step();
})();
