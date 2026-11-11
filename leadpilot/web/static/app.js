document.addEventListener('DOMContentLoaded', () => {
  const hDash = document.getElementById('chat-history-dash');
  if (hDash) hDash.scrollTop = hDash.scrollHeight;

  const hChat = document.getElementById('chat-history');
  if (hChat) hChat.scrollTop = hChat.scrollHeight;

  const root = document.documentElement;
  const toggle = document.querySelector('[data-theme-toggle]');
  const label = document.querySelector('[data-theme-label]');
  const systemDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;

  function currentTheme() {
    const explicit = root.getAttribute('data-theme');
    if (explicit === 'dark' || explicit === 'light') return explicit;
    return systemDark ? 'dark' : 'light';
  }

  function renderTheme() {
    if (!label) return;
    label.textContent = currentTheme() === 'dark' ? 'Light' : 'Dark';
  }

  if (toggle) {
    renderTheme();
    toggle.addEventListener('click', () => {
      const next = currentTheme() === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try {
        localStorage.setItem('lp-theme', next);
      } catch (err) {
        /* ignore blocked storage */
      }
      renderTheme();
    });
  }

  const menu = document.querySelector('[data-menu-toggle]');
  const sidebar = document.getElementById('sidebar');
  if (menu && sidebar) {
    menu.addEventListener('click', () => {
      const open = sidebar.classList.toggle('is-open');
      menu.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  }

  const form = document.querySelector('[data-chat-form]');
  const history = document.getElementById('chat-history');
  if (!form || !history) return;

  const input = form.querySelector('[data-chat-input]');
  const submit = form.querySelector('[data-chat-submit]');
  const statusLine = document.getElementById('chat-status');
  const emptyState = document.getElementById('chat-empty');
  const csrf = form.querySelector('input[name="csrf_token"]');
  let inFlight = false;

  if (!input || !submit) return;

  function setStatus(message, isError) {
    if (!statusLine) return;
    statusLine.textContent = message || '';
    statusLine.classList.toggle('is-error', Boolean(isError));
  }

  function setPending(pending) {
    inFlight = pending;
    form.setAttribute('aria-busy', pending ? 'true' : 'false');
    submit.disabled = pending;
    submit.textContent = pending ? 'Sending…' : 'Send';
    input.readOnly = pending;
  }

  function scrollToBottom() {
    history.scrollTop = history.scrollHeight;
  }

  function addMessage(role, text, options) {
    const opts = options || {};
    const wrapper = document.createElement('div');
    wrapper.className = 'chat-msg ' + role;
    if (opts.className) wrapper.classList.add(opts.className);
    wrapper.setAttribute('data-chat-message', '');

    const body = document.createElement('div');
    body.className = 'chat-msg-body';
    body.textContent = text;
    wrapper.appendChild(body);

    if (opts.meta) {
      const meta = document.createElement('div');
      meta.className = 'chat-msg-meta';
      meta.textContent = opts.meta;
      wrapper.appendChild(meta);
    }

    if (emptyState && emptyState.parentNode) emptyState.remove();
    history.appendChild(wrapper);
    scrollToBottom();
    return wrapper;
  }

  function metaLabel(meta, sources) {
    const bits = [];
    if (meta.source === 'live_database') bits.push('Live database');
    else if (meta.source === 'verified_repository') bits.push('Verified project source');
    else if (meta.source === 'mixed') bits.push('Live database + verified source');
    else if (meta.source === 'local_model') bits.push('Local AI');
    if (meta.used_model && meta.source !== 'local_model') bits.push('AI explanation');
    if (sources.length) bits.push('Sources: ' + sources.slice(0, 3).join(', '));
    return bits.join(' · ');
  }

  async function sendQuestion(question) {
    const userBubble = addMessage('user', question);
    input.value = '';
    setStatus('');
    const typing = addMessage('assistant', 'Thinking…', { className: 'typing' });
    setPending(true);

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 100000);

    try {
      const headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json'
      };
      if (csrf && csrf.value) headers['X-CSRFToken'] = csrf.value;

      const response = await fetch(form.dataset.endpoint || '/api/chat', {
        method: 'POST',
        headers: headers,
        credentials: 'same-origin',
        body: JSON.stringify({ question: question }),
        signal: controller.signal
      });

      const contentType = response.headers.get('content-type') || '';
      let data = null;
      if (contentType.indexOf('application/json') !== -1) {
        try {
          data = await response.json();
        } catch (err) {
          data = null;
        }
      }

      if (response.status === 401) {
        throw new Error('Your session expired. Refresh the page and sign in again.');
      }
      if (response.status === 429) {
        throw new Error('Too many questions. Wait a minute and try again.');
      }
      if (!response.ok) {
        const detail = data && (data.error || data.answer);
        throw new Error(detail || ('The assistant request failed (' + response.status + ').'));
      }
      if (!data || typeof data.answer !== 'string' || !data.answer.trim()) {
        throw new Error('The server returned an unexpected response. Please try again.');
      }

      typing.remove();
      const sources = Array.isArray(data.sources) ? data.sources : [];
      const metaText = metaLabel(data.meta || {}, sources);
      addMessage('assistant', data.answer, {
        className: data.ok === false ? 'unavailable' : '',
        meta: metaText
      });
      if (data.ok === false) {
        setStatus(
          data.error_code === 'model_not_configured'
            ? 'The local model is not configured; this answer uses verified data only.'
            : 'The assistant could not fully complete that answer.',
          true
        );
      }
    } catch (error) {
      if (typing.parentNode) typing.remove();
      if (userBubble.parentNode) userBubble.remove();
      input.value = question;
      let message = 'Could not reach the assistant. Check your connection and try again.';
      if (error && error.name === 'AbortError') {
        message = 'The assistant took too long to respond. Your question was not sent. Try again.';
      } else if (error && error.message) {
        message = error.message;
      }
      setStatus(message, true);
      addMessage('assistant', message, { className: 'unavailable' });
    } finally {
      clearTimeout(timeout);
      setPending(false);
      scrollToBottom();
      input.focus();
    }
  }

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    if (inFlight) return;
    const question = input.value.trim();
    if (!question) {
      setStatus('Type a question first.', true);
      input.focus();
      return;
    }
    sendQuestion(question);
  });

  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (inFlight) return;
      if (typeof form.requestSubmit === 'function') form.requestSubmit();
      else form.dispatchEvent(new Event('submit', { cancelable: true, bubbles: true }));
    }
  });

  input.addEventListener('input', () => {
    if (statusLine && statusLine.textContent) setStatus('');
  });
});
