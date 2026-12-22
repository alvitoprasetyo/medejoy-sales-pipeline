"""python -m dashboard: turn data/output into docs/index.html and open it in the browser."""
import argparse
import sys
import webbrowser
from pathlib import Path

from dashboard.metrics import load
from dashboard.render import render

REPO = Path(__file__).resolve().parents[1]


def main(argv=None, root=REPO):
    parser = argparse.ArgumentParser(prog="python -m dashboard", description="Build the dashboard page and open it")
    parser.add_argument("--no-open", action="store_true", help="only write docs/index.html")
    args = parser.parse_args(argv)
    try:
        page = render(load(root / "data"))
    except FileNotFoundError as e:
        print(f'{Path(e.filename).name} not found. Run "python -m pipeline" first.')
        return 1
    target = root / "docs" / "index.html"  # not in data/output: the pipeline replaces that folder
    target.parent.mkdir(exist_ok=True)
    target.write_text(page, encoding="utf-8", newline="\n")
    print(f"Dashboard written to {target}")
    if not args.no_open:
        webbrowser.open(target.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
