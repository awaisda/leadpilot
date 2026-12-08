/* Noor: the assistant character. A tiny joint rig (poses blend into each other), moods, speech,
   and a buddy on the screen that can be dragged anywhere. Strict CSP: attributes and CSSOM only. */
(() => {
  const nodes = [...document.querySelectorAll('[data-noor]')];
  if (!nodes.length) return;
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const buddy = document.querySelector('.fab');
  const panel = document.querySelector('#bot-panel');
  const rigs = nodes.map((el) => ({ el, joints: Object.fromEntries([...el.querySelectorAll('[data-j]')].map((g) => [g.dataset.j, g])), now: {} }));
  const visible = () => nodes.filter((n) => n.offsetParent !== null || n.closest('.fab'));

  let mood = 'happy', moodTimer = 0, act = '', actUntil = 0, thinking = false, talkUntil = 0;
  let t = 0, last = 0, tilt = 0, tiltV = 0, squash = 0, dragging = false, walk = null, quiet = performance.now();

  /* ---------- poses (degrees; a limb at 0 hangs down, positive is clockwise) ---------- */
  function pose() {
    const w = Math.sin;
    const p = { armL: 14 + 4 * w(t * 2), foreL: 8, armR: -14 - 4 * w(t * 2), foreR: -8, legL: 3, shinL: 0, legR: -3, shinR: 0,
      neck: 3 * w(t * 0.9), y: 2.5 * w(t * 2.2), sway: 1.2 * w(t * 1.1) };
    const set = (o) => Object.assign(p, o);
    const name = dragging ? 'drag' : (thinking ? 'think' : (t < actUntil ? act : (t < talkUntil && mood !== 'excited' && mood !== 'love' ? 'talk' : mood)));
    if (name === 'wave') set({ armR: -142 + 6 * w(t * 12), foreR: -18 + 36 * w(t * 12), neck: -8, sway: -4, legL: 8 });
    else if (name === 'dance') set({ armL: 95 + 60 * w(t * 7), foreL: 40 * w(t * 7 + 1), armR: -95 + 60 * w(t * 7), foreR: -40 * w(t * 7 + 2), legL: 16 * Math.max(0, w(t * 7)), shinL: -26 * Math.max(0, w(t * 7)), legR: -16 * Math.max(0, -w(t * 7)), shinR: 26 * Math.max(0, -w(t * 7)), sway: 10 * w(t * 7), neck: -10 * w(t * 7), y: -9 * Math.abs(w(t * 7)) });
    else if (name === 'walk') set({ legL: 26 * w(t * 9), legR: -26 * w(t * 9), shinL: 24 * Math.max(0, w(t * 9 + 1.6)), shinR: -24 * Math.max(0, -w(t * 9 + 1.6)), armL: 14 - 24 * w(t * 9), armR: -14 - 24 * w(t * 9), y: -5 * Math.abs(Math.cos(t * 9)), sway: 3 * w(t * 9), neck: 2 });
    else if (name === 'drag') set({ armL: 118 + 28 * w(t * 13), foreL: 30 * w(t * 11), armR: -118 - 28 * w(t * 13 + 1), foreR: -30 * w(t * 11 + 1), legL: 12 + 22 * w(t * 8), legR: -12 + 22 * w(t * 8 + 2), shinL: 20, shinR: -20, y: -6, neck: -tilt * 0.4 });
    else if (name === 'excited') set({ armL: 148 + 18 * w(t * 14), foreL: 18, armR: -148 - 18 * w(t * 14), foreR: -18, legL: 20, shinL: -30, legR: -20, shinR: 30, y: -26 * Math.abs(w(t * 6.5)), neck: 6 * w(t * 6.5), sway: 0 });
    else if (name === 'think') set({ armR: -22, foreR: 164 + 5 * w(t * 6), armL: -18, foreL: -62, neck: 11 + 2 * w(t * 2), legL: 6, legR: 4, sway: 3 });
    else if (name === 'talk') set({ armL: 34 + 20 * w(t * 5), foreL: 36 + 30 * w(t * 6), armR: -34 - 20 * w(t * 4), foreR: -36 - 30 * w(t * 5 + 1), neck: 7 * w(t * 3.2), y: -2 + 3 * w(t * 6) });
    else if (name === 'love') set({ armL: -8, foreL: -142, armR: 8, foreR: 142, neck: 12 * w(t * 3), sway: 7 * w(t * 3), legL: -4, legR: 14, shinR: 24 });
    else if (name === 'sad') set({ armL: 4, foreL: 2, armR: -4, foreR: -2, neck: 13, y: 9, sway: 0, legL: -6, legR: 6 });
    else if (name === 'surprised') set({ armL: 72, foreL: 62, armR: -72, foreR: -62, y: -9, neck: -3, legL: 14, legR: -14 });
    else if (name === 'sleep') set({ armL: 6, foreL: -10, armR: -6, foreR: 10, neck: 20 + 3 * w(t * 1.2), y: 8 + 2 * w(t * 1.2), sway: 4 });
    return p;
  }

  function paint(dt) {
    const target = pose(), k = dt ? Math.min(1, dt * 13) : 1;
    /* a swing for dragging and a bounce for landing, both springs */
    tiltV += (-tilt * 90 - tiltV * 7) * dt; tilt += tiltV * dt;
    squash *= Math.exp(-dt * 7);
    const s = squash * Math.cos(t * 22);
    rigs.forEach((r) => {
      Object.keys(target).forEach((j) => { r.now[j] = r.now[j] === undefined ? target[j] : r.now[j] + (target[j] - r.now[j]) * k; });
      const n = r.now;
      Object.entries(r.joints).forEach(([j, g]) => {
        if (j === 'root') g.setAttribute('transform', `rotate(${(n.sway * 0.5 + tilt).toFixed(2)} 100 ${dragging ? 60 : 290}) translate(100 ${(292 + n.y).toFixed(2)}) scale(${(1 + s).toFixed(3)} ${(1 - s).toFixed(3)}) translate(-100 -292)`);
        else if (j === 'neck') g.setAttribute('transform', `rotate(${n.neck.toFixed(2)} 100 158)`);
        else g.setAttribute('transform', `rotate(${n[j].toFixed(2)})`);
      });
    });
  }

  function frame(time) {
    const dt = Math.min(0.05, (time - (last || time)) / 1000);
    last = time; t += dt;
    if (walk && !dragging) {
      walk.k = Math.min(1, walk.k + dt / walk.secs);
      place(walk.from + (walk.to - walk.from) * walk.k, walk.y);
      if (walk.k >= 1) { walk = null; actUntil = 0; remember(); }
    }
    paint(dt);
    requestAnimationFrame(frame);
  }

  /* ---------- speech, moods, emoji ---------- */
  let sayTimer = 0;
  function line(text, ms = 4200) {
    clearTimeout(sayTimer);
    document.querySelectorAll('[data-noor-line]').forEach((l) => { l.textContent = text; l.classList.add('show'); });
    sayTimer = setTimeout(() => document.querySelectorAll('.buddy-say').forEach((l) => l.classList.remove('show')), ms);
  }
  function feel(name, hold = 0) {
    clearTimeout(moodTimer);
    mood = name;
    nodes.forEach((n) => { n.dataset.mood = name; });
    if (hold) moodTimer = setTimeout(() => feel('happy'), hold);
  }
  const doing = (name, secs) => { act = name; actUntil = t + secs; };
  function emote(list, count = 3) {
    if (reduce) return;
    visible().forEach((n) => {
      const layer = n.querySelector('.emo-layer');
      for (let i = 0; i < count; i += 1) {
        const e = document.createElement('i');
        e.textContent = list[Math.floor(Math.random() * list.length)];
        e.style.setProperty('--dx', `${Math.round((Math.random() - 0.5) * 100)}px`);
        e.style.setProperty('--d', `${i * 160}ms`);
        layer.appendChild(e);
        setTimeout(() => e.remove(), 2300 + i * 160);
      }
    });
  }
  function talk(ms) {
    talkUntil = t + ms / 1000;
    nodes.forEach((n) => n.classList.add('talk'));
    setTimeout(() => nodes.forEach((n) => n.classList.remove('talk')), ms);
  }

  window.Noor = {
    hello() { feel('happy'); doing('wave', 2.4); line('Salam dost! Poochiye, kya dhoondna hai? 👋'); emote(['👋', '✨', '😊'], 2); talk(1400); },
    think(on) {
      thinking = on;
      if (on) { feel('think'); line('Ek minute, main dekhti hun… 🔍', 20000); emote(['💭', '🤔'], 1); } else if (mood === 'think') feel('happy');
    },
    sad() { feel('sad', 5000); line('Maaf kijiye, jawab nahi aa saka. Dobara try karein? 😢'); emote(['😢', '💧'], 2); },
    reply(text, question, data) {
      const cards = (data && data.cards) || [];
      let m = 'happy', face = ['😊', '✨'], say = 'Ho gaya! Aur kuch? 😊';
      if (/shukr|thank|شکریہ/i.test(question)) { m = 'love'; face = ['💖', '🥰', '✨']; say = 'Aap ka bhi shukriya! 💖'; }
      else if (!cards.length && /nahi mil|no lead|0 lead|koi lead nahi|not found/i.test(text)) { m = 'sad'; face = ['😢']; say = 'Hmm, kuch nahi mila… 😢'; }
      else if (JSON.stringify(cards).includes('"hot"')) { m = 'excited'; face = ['🔥', '🎉', '⭐']; say = 'Wah! Garam leads hain, jaldi call karein 🔥'; }
      else if (cards.length) { face = ['📊', '✨', '👍']; say = 'Ye lijiye 📊'; }
      feel(m, 6000); line(say); emote(face, 3); talk(Math.min(5000, 700 + text.length * 30));
    },
  };

  /* ---------- the buddy: drag, drop, keyboard, remembered place ---------- */
  function place(x, y) {
    if (!buddy) return;
    const w = buddy.offsetWidth, h = buddy.offsetHeight;
    x = Math.max(4, Math.min(innerWidth - w - 4, x)); y = Math.max(4, Math.min(innerHeight - h - 2, y));
    buddy.style.setProperty('left', `${x}px`); buddy.style.setProperty('top', `${y}px`);
    buddy.style.setProperty('right', 'auto'); buddy.style.setProperty('bottom', 'auto');
    buddy.classList.toggle('flip', x < innerWidth / 2); buddy.classList.toggle('low', y < 110);
    follow();
  }
  /* the chat window opens beside her, wherever she stands */
  function follow() {
    if (!panel || panel.hidden || innerWidth <= 640) return;
    const b = buddy.getBoundingClientRect(), w = panel.offsetWidth, h = panel.offsetHeight;
    let left = b.left - w - 8;
    if (left < 8) left = Math.min(innerWidth - w - 8, b.right + 8);
    panel.style.setProperty('left', `${left}px`);
    panel.style.setProperty('top', `${Math.max(8, Math.min(innerHeight - h - 8, b.bottom - h))}px`);
    panel.style.setProperty('right', 'auto'); panel.style.setProperty('bottom', 'auto');
  }
  const remember = () => {
    const b = buddy.getBoundingClientRect();
    try { localStorage.setItem('noor', JSON.stringify([b.left / innerWidth, b.top / innerHeight])); } catch (e) { /* private mode */ }
  };

  if (buddy) {
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem('noor')); } catch (e) { saved = null; }
    const b = buddy.getBoundingClientRect();
    if (Array.isArray(saved)) place(saved[0] * innerWidth, saved[1] * innerHeight); else place(b.left, b.top);
    addEventListener('resize', () => { const r = buddy.getBoundingClientRect(); place(r.left, r.top); });

    let grab = null, moved = false;
    buddy.addEventListener('pointerdown', (e) => {
      const r = buddy.getBoundingClientRect();
      grab = { dx: e.clientX - r.left, dy: e.clientY - r.top, x: e.clientX, y: e.clientY, last: e.clientX };
      moved = false; walk = null;
      buddy.setPointerCapture(e.pointerId);
    });
    buddy.addEventListener('pointermove', (e) => {
      if (!grab) return;
      if (!moved && Math.hypot(e.clientX - grab.x, e.clientY - grab.y) < 6) return;
      if (!moved) { moved = true; dragging = true; buddy.classList.add('dragging'); feel('surprised'); line('Waah, main urr rahi hun! 🎈'); }
      tiltV += Math.max(-30, Math.min(30, grab.last - e.clientX)) * 5;
      grab.last = e.clientX;
      place(e.clientX - grab.dx, e.clientY - grab.dy);
    });
    const release = () => {
      if (!grab) return;
      grab = null;
      if (!dragging) return;
      dragging = false; buddy.classList.remove('dragging');
      squash = 0.16; feel('love', 2200); line('Yahan achha hai! 💕'); emote(['💕', '✨'], 2);
      remember();
    };
    buddy.addEventListener('pointerup', release);
    buddy.addEventListener('pointercancel', release);
    /* a drag must not also open the chat (capture runs before app.js's click handler) */
    buddy.addEventListener('click', (e) => {
      if (moved) { moved = false; e.stopImmediatePropagation(); return; }
      setTimeout(follow, 0);
    }, true);
    buddy.addEventListener('keydown', (e) => {
      const step = { ArrowLeft: [-24, 0], ArrowRight: [24, 0], ArrowUp: [0, -24], ArrowDown: [0, 24] }[e.key];
      if (!step) return;
      e.preventDefault();
      const r = buddy.getBoundingClientRect();
      place(r.left + step[0], r.top + step[1]); remember();
    });
  }

  nodes.filter((n) => !n.closest('.fab')).forEach((n) => n.addEventListener('click', () => {
    feel('love', 2500); doing('dance', 2.5); emote(['💕', '😆'], 3); line('Hehe, gudgudi! 😆');
  }));

  if (reduce) { paint(0); return; }
  requestAnimationFrame(frame);

  /* eyes follow the pointer; any activity wakes her */
  addEventListener('pointermove', (e) => {
    quiet = performance.now();
    if (mood === 'sleep') { feel('surprised', 900); doing('surprised', 0.9); line('Oh! Main jaag gayi 😅'); }
    visible().forEach((n) => {
      const r = n.getBoundingClientRect();
      const dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height * 0.35);
      const d = Math.hypot(dx, dy) || 1, k = Math.min(1, d / 260);
      n.style.setProperty('--lx', ((dx / d) * 4.5 * k).toFixed(2));
      n.style.setProperty('--ly', ((dy / d) * 5.5 * k).toFixed(2));
    });
  }, { passive: true });
  addEventListener('keydown', () => { quiet = performance.now(); }, { passive: true });

  const CHAT = ['Chai pee li? Hot leads intezar mein hain ☕', 'Mujhe pakar kar kahin bhi rakh sakte hain 🎈', 'Kuch dhoondna ho to mujh par click karein 💬',
    'Aap bohat achha kaam kar rahe hain! 🌟', 'Aaj ki dhoop zabardast hai ☀️', 'Naye order check karein? 📋'];
  let turn = 0;
  setInterval(() => {
    if (document.hidden || thinking || dragging || mood === 'sleep' || (panel && !panel.hidden)) return;
    if (performance.now() - quiet > 60000) { feel('sleep'); line('Zzz…', 3000); emote(['💤'], 2); return; }
    turn += 1;
    const what = ['wave', 'talk', 'walk', 'dance'][turn % 4];
    if (what === 'wave') { doing('wave', 2.2); line('Salam! 👋'); emote(['👋'], 1); }
    else if (what === 'talk') { line(CHAT[Math.floor(turn / 4) % CHAT.length], 5000); talk(1800); }
    else if (what === 'dance') { doing('dance', 3); emote(['🎵', '🎶'], 3); }
    else if (buddy) {
      const r = buddy.getBoundingClientRect(), way = r.left > innerWidth / 2 ? -1 : 1;
      walk = { from: r.left, to: r.left + way * (60 + Math.random() * 90), y: r.top, k: 0, secs: 2.2 };
      doing('walk', 2.2);
    }
  }, 9000);

  let greeted = false;
  try { greeted = sessionStorage.getItem('noor-hi') === '1'; sessionStorage.setItem('noor-hi', '1'); } catch (e) { /* private mode */ }
  setTimeout(() => {
    const h = new Date().getHours();
    const when = h < 12 ? 'Subah bakhair' : h < 17 ? 'Dopahar mubarak' : 'Shaam bakhair';
    doing('wave', 2.6); emote(['👋', '✨'], 2);
    if (!greeted && buddy) line(`${when}! Main Noor hun, aap ki madadgar 😊`, 5000);
  }, 700);
})();
