/* Noor: the assistant character. Moods, gestures, emoji and cursor-following eyes.
   Strict CSP: classes, data attributes and CSSOM custom properties only. */
(() => {
  const all = () => [...document.querySelectorAll('[data-noor]')];
  const visible = () => all().filter((n) => n.offsetParent !== null);
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const LINES = {
    happy: 'Main yahin hun 😊', think: 'Ek minute, dekh rahi hun…', excited: 'Mil gaya! Garam leads hain 🔥',
    sad: 'Hmm, kuch nahi mila… 😢', love: 'Shukriya! 💖', surprised: 'Arre! 😮', hello: 'Assalam-o-alaikum! 👋',
  };
  let timer = 0, talkTimer = 0, thinking = false;

  const line = (text) => document.querySelectorAll('[data-noor-line]').forEach((l) => { l.textContent = text; });

  function mood(name, hold = 0) {
    clearTimeout(timer);
    all().forEach((n) => { n.dataset.mood = name; });
    if (hold) timer = setTimeout(() => mood('happy'), hold);
  }

  function emote(list, count = 3) {
    if (reduce) return;
    visible().forEach((n) => {
      const layer = n.querySelector('.emo-layer');
      for (let i = 0; i < count; i += 1) {
        const e = document.createElement('i');
        e.textContent = list[Math.floor(Math.random() * list.length)];
        e.style.setProperty('--dx', `${Math.round((Math.random() - .5) * 90)}px`);
        e.style.setProperty('--d', `${i * 160}ms`);
        layer.appendChild(e);
        setTimeout(() => e.remove(), 2200 + i * 160);
      }
    });
  }

  function wave() {
    all().forEach((n) => { n.classList.add('wave'); setTimeout(() => n.classList.remove('wave'), 2200); });
  }

  function talk(ms) {
    clearTimeout(talkTimer);
    all().forEach((n) => n.classList.add('talk'));
    talkTimer = setTimeout(() => all().forEach((n) => n.classList.remove('talk')), ms);
  }

  const api = {
    hello() { mood('happy', 3000); line(LINES.hello); wave(); emote(['👋', '✨', '😊'], 2); },
    think(on) {
      thinking = on;
      if (on) { mood('think'); line(LINES.think); emote(['💭', '🤔'], 1); } else if (document.querySelector('[data-noor][data-mood=think]')) mood('happy');
    },
    sad() { mood('sad', 5000); line('Maaf kijiye, jawab nahi aa saka 😢'); emote(['😢', '💧'], 2); },
    reply(text, question, data) {
      const cards = (data && data.cards) || [];
      const hot = JSON.stringify(cards).includes('"hot"');
      let m = 'happy', face = ['😊', '✨'], say = LINES.happy;
      if (/shukr|thank|thanks|شکریہ/i.test(question)) { m = 'love'; face = ['💖', '🥰', '✨']; say = LINES.love; }
      else if (!cards.length && /nahi mil|no lead|0 lead|koi lead nahi|not found/i.test(text)) { m = 'sad'; face = ['😢']; say = LINES.sad; }
      else if (hot) { m = 'excited'; face = ['🔥', '🎉', '⭐']; say = LINES.excited; }
      else if (cards.length) { m = 'surprised'; face = ['📊', '✨', '👍']; say = 'Ye lijiye 📊'; }
      mood(m, 6000); line(say); emote(face, 3); talk(Math.min(5000, 700 + text.length * 30));
    },
  };
  window.Noor = api;

  all().forEach((n) => n.addEventListener('click', () => {
    mood('surprised', 700); setTimeout(() => { mood('love', 2500); emote(['💕', '😆'], 3); }, 700); line('Hehe, gudgudi! 😆');
  }));

  /* eyes follow the pointer */
  if (!reduce) {
    addEventListener('pointermove', (e) => {
      if (thinking) return;
      visible().forEach((n) => {
        const r = n.getBoundingClientRect();
        const dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height * .45);
        const d = Math.hypot(dx, dy) || 1, k = Math.min(1, d / 260);
        n.style.setProperty('--lx', ((dx / d) * 4.5 * k).toFixed(2));
        n.style.setProperty('--ly', ((dy / d) * 5.5 * k).toFixed(2));
      });
    }, { passive: true });
    /* small idle life: a wave or a wink now and then */
    setInterval(() => {
      if (document.hidden || thinking || !visible().length) return;
      if (Math.random() < .5) { wave(); emote(['👋'], 1); } else { mood('love', 1400); emote(['💫'], 1); }
    }, 14000);
  }
})();
