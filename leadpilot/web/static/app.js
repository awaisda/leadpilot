document.addEventListener('DOMContentLoaded', () => {
  const hDash = document.getElementById('chat-history-dash');
  if (hDash) hDash.scrollTop = hDash.scrollHeight;

  const hChat = document.getElementById('chat-history');
  if (hChat) hChat.scrollTop = hChat.scrollHeight;
});
