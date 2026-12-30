"""Build a read-only HTML snapshot of the dashboard into docs/ for GitHub Pages.
The real tool runs locally (python run.py). Buttons and forms are removed in the snapshot.

It gives the same pages on any computer, with no API key: it uses only the sample data and the
real AI summaries saved by the last `python evaluate.py` run (data/eval_results.json)."""
import json
import re
import shutil
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
from healthalerts import app as web, rules, waiting  # noqa: E402
from healthalerts.ai import check_summary, facts_for  # noqa: E402

app = web.app

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs"
PAGES = {"/": "index.html", "/working": "working.html", "/levels": "levels.html", "/quality": "quality.html"}
PAGES.update({f"/patient/P0{i:02d}": f"P0{i:02d}.html" for i in range(1, 11)})

BANNER = ('<div style="background:#0f1b2d;color:#fff;padding:8px 24px;font-size:12.5px">'
          'Read-only snapshot of the tool, made from its real results on the sample data. Buttons are turned off here. '
          'The working tool runs on your computer: see the <a style="color:#7fb0ff" '
          'href="https://github.com/redhasanh1/health-alerts#run-it">README</a>.</div>')


def fix(html: str) -> str:
    html = re.sub(r"<!--tool-->.*?<!--/tool-->", "", html, flags=re.S)  # needs the running tool
    html = re.sub(r"<form[^>]*>.*?</form>", "", html, flags=re.S)
    html = html.replace('href="/static/style.css"', 'href="style.css"')
    for route, file in PAGES.items():
        html = re.sub(rf'href="{re.escape(route)}(#[^"]*)?"', lambda m: f'href="{file}{m.group(1) or ""}"', html)
    html = re.sub(r'<a[^>]*href="/(add|nurses)"[^>]*>.*?</a>', "", html)
    html = re.sub(r'<a[^>]*href="http://localhost:8025"[^>]*>.*?</a>', "", html)
    # These summaries come from the saved test run, not from an email sent just now.
    html = html.replace("emailed ", "written ").replace("Emailed summary:", "Summary:")
    html = html.replace('<body>', '<body>' + BANNER, 1)
    return html


def saved_summaries() -> dict:
    """The saved AI summaries in the dashboard's format. Each is checked again here."""
    ai = json.loads((ROOT / "data" / "eval_results.json").read_text(encoding="utf-8"))["ai"]
    cases = {c["key"]: c for c in ai["cases"]}
    out = {}
    for p in rules.run_all()["patients"]:
        for r in p["alerts"]:
            c = cases.get(f"{p['id']} {r.checkin.date}")
            if not c or not c["attempts"] or c["text"] != c["attempts"][-1]["text"]:
                continue
            if check_summary(c["text"], facts_for(p, r)):
                continue
            out[f"{p['id']}|{r.checkin.date}"] = {
                "at": ai.get("at", ""), "summary": c["text"], "checks": [], "attempts": c["attempts"],
                "source": "ai" if len(c["attempts"]) == 1 else "ai_retry"}
    return out


def main():
    load = rules.load_data
    rules.load_data = lambda: load(extra=ROOT / "data" / "none.json")  # sample data only
    waiting.STATE = ROOT / "data" / "none.json"  # not the nurses from a demo
    saved = saved_summaries()
    web._sent = lambda: saved
    web.have_ai = lambda: bool(saved)
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copy(ROOT / "static" / "style.css", OUT / "style.css")
    (OUT / ".nojekyll").write_text("")
    c = app.test_client()
    for route, file in PAGES.items():
        r = c.get(route)
        assert r.status_code == 200, route
        (OUT / file).write_text(fix(r.get_data(as_text=True)), encoding="utf-8", newline="\n")
    print("wrote", len(PAGES), "pages to docs/")
    plan = ROOT / "design-plan.html"
    if plan.exists():  # the team's design plan, served at .../design-plan.html
        shutil.copy(plan, OUT / "design-plan.html")
        print("copied design-plan.html to docs/")


if __name__ == "__main__":
    main()
