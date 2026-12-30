// "Write summary and send": stays on the same page and types the summary out, letter by letter.
// Without JavaScript the form still works the old way (the page reloads with the summary).
document.addEventListener('submit', async (e) => {
  const form = e.target.closest('form.typer');
  if (!form) return;
  e.preventDefault();
  const box = document.createElement('div');
  box.className = 'typed';
  box.setAttribute('aria-live', 'polite');
  box.innerHTML = '<p class="typed-text"><span class="typed-wait">Writing the summary</span><i class="caret"></i></p>';
  form.replaceWith(box);
  const text = box.querySelector('.typed-text');
  let d;
  try {
    const r = await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { 'X-Typing': '1' } });
    d = await r.json();
  } catch (err) {
    d = { ok: false, msg: 'Could not reach the tool. Is it still running?' };
  }
  if (!d.summary) { text.textContent = d.msg; text.classList.add('typed-err'); return; }
  text.innerHTML = '<span></span><i class="caret"></i>';
  const out = text.firstChild;
  const fast = matchMedia('(prefers-reduced-motion: reduce)').matches;
  for (let i = 0; i <= d.summary.length; i += fast ? d.summary.length : 2) {
    out.textContent = d.summary.slice(0, i);
    await new Promise((ok) => setTimeout(ok, 18));
  }
  out.textContent = d.summary;
  text.querySelector('.caret').remove();
  const foot = document.createElement('p');
  foot.className = 'small muted';
  foot.textContent = d.source + (d.to ? ' · Emailed to ' + d.to : '') + (d.ok ? '' : ' · ' + d.msg);
  box.append(foot);
});
