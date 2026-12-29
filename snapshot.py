"""Build a read-only HTML snapshot of the dashboard into docs/ for GitHub Pages.
The real tool runs locally (python run.py). Buttons and forms are removed in the snapshot."""
import re
import shutil
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
from healthalerts.app import app  # noqa: E402

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs"
PAGES = {"/": "index.html", "/levels": "levels.html", "/quality": "quality.html"}
PAGES.update({f"/patient/P0{i:02d}": f"P0{i:02d}.html" for i in range(1, 11)})

BANNER = ('<div style="background:#0f1b2d;color:#fff;padding:8px 24px;font-size:12.5px">'
          'Read-only snapshot of the tool, made {t} from the real results. Buttons are turned off here. '
          'The working tool runs on your computer: see the <a style="color:#7fb0ff" '
          'href="https://github.com/redhasanh1/health-alerts#run-it">README</a>.</div>')


def fix(html: str) -> str:
    html = re.sub(r"<form[^>]*>.*?</form>", "", html, flags=re.S)
    html = html.replace('href="/static/style.css"', 'href="style.css"')
    for route, file in PAGES.items():
        html = re.sub(rf'href="{re.escape(route)}(#[^"]*)?"', lambda m: f'href="{file}{m.group(1) or ""}"', html)
    html = re.sub(r'<a[^>]*href="/add"[^>]*>.*?</a>', "", html)
    html = re.sub(r'<a[^>]*href="http://localhost:8025"[^>]*>.*?</a>', "", html)
    html = html.replace('<body>', '<body>' + BANNER.format(t=datetime.now().strftime("%b %d, %Y %H:%M")), 1)
    return html


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copy(ROOT / "static" / "style.css", OUT / "style.css")
    (OUT / ".nojekyll").write_text("")
    c = app.test_client()
    for route, file in PAGES.items():
        r = c.get(route)
        assert r.status_code == 200, route
        (OUT / file).write_text(fix(r.get_data(as_text=True)), encoding="utf-8")
    print("wrote", len(PAGES), "pages to docs/")


if __name__ == "__main__":
    main()
