// Summaries type themselves out on the same page, letter by letter.
// 1. "Write summary and send" (form.typer): one alert.
// 2. "Play the sample check-ins" (form.player, Patient side): every unsent alert, one after another.
// Without JavaScript both forms still work the old way (the page reloads).

const fast = matchMedia('(prefers-reduced-motion: reduce)').matches;
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));

// Sends one alert (key "P010|2026-12-02") and types its summary into `box`. Returns the reply.
async function sendAndType(action, data, box) {
  box.innerHTML = '<p class="typed-text"><span class="typed-wait">Writing the summary</span><i class="caret"></i></p>';
  const text = box.querySelector('.typed-text');
  let d;
  try {
    const r = await fetch(action, { method: 'POST', body: data, headers: { 'X-Typing': '1' } });
    d = await r.json();
  } catch (err) {
    d = { ok: false, msg: 'Could not reach the tool. Is it still running?' };
  }
  if (!d.summary) { text.textContent = d.msg; text.classList.add('typed-err'); return d; }
  text.innerHTML = '<span></span><i class="caret"></i>';
  const out = text.firstChild;
  for (let i = 0; i <= d.summary.length; i += fast ? d.summary.length : 2) {
    out.textContent = d.summary.slice(0, i);
    await wait(18);
  }
  out.textContent = d.summary;
  text.querySelector('.caret').remove();
  const foot = document.createElement('p');
  foot.className = 'small muted';
  foot.textContent = d.source + (d.to ? ' · Emailed to ' + d.to : '') + (d.ok ? '' : ' · ' + d.msg);
  box.append(foot);
  return d;
}

document.addEventListener('submit', async (e) => {
  const one = e.target.closest('form.typer');
  const all = e.target.closest('form.player');
  if (!one && !all) return;
  e.preventDefault();

  if (one) {
    const box = document.createElement('div');
    box.className = 'typed';
    box.setAttribute('aria-live', 'polite');
    one.replaceWith(box);
    await sendAndType(one.action, new FormData(one), box);
    return;
  }

  // Play: one alert at a time, most urgent first, as if each check-in just arrived.
  const button = all.querySelector('button');
  button.disabled = true;
  const rows = [...document.querySelectorAll('.plays li[data-key]')];
  let sent = 0;
  for (const li of rows) {
    li.classList.add('now');
    li.scrollIntoView({ block: 'nearest', behavior: fast ? 'auto' : 'smooth' });
    const data = new FormData();
    data.append('only', li.dataset.key);
    const box = li.querySelector('.pl-out');
    box.setAttribute('aria-live', 'polite');
    const d = await sendAndType(all.action, data, box);
    li.classList.remove('now');
    li.classList.add(d.ok ? 'sent' : 'failed');
    if (!d.ok) break; // the inbox is down: the rest would fail too
    sent += 1;
    button.textContent = `Playing: ${sent} of ${rows.length} emailed`;
    await wait(fast ? 0 : 400);
  }
  button.textContent = sent === rows.length ? `Done: ${sent} emails sent` : `Stopped after ${sent} of ${rows.length}`;
});
