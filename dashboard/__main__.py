"""python -m dashboard: turn data/output into docs/index.html (English) and docs/id.html (Indonesian) and open the English one."""
import argparse
import sys
import webbrowser
from pathlib import Path

from dashboard.english import english, indonesian, untranslated
from dashboard.metrics import load
from dashboard.render import render

REPO = Path(__file__).resolve().parents[1]


def main(argv=None, root=REPO):
    parser = argparse.ArgumentParser(prog="python -m dashboard", description="Build the dashboard page and open it")
    parser.add_argument("--no-open", action="store_true", help="only write the pages")
    args = parser.parse_args(argv)
    try:
        data = load(root / "data")
    except FileNotFoundError as e:
        print(f'{Path(e.filename).name} not found. Run "python -m pipeline" first.')
        return 1
    except ValueError as e:
        print(e)
        return 1
    page = render(data)
    target = root / "docs" / "index.html"  # not in data/output: the pipeline replaces that folder
    target.parent.mkdir(exist_ok=True)
    target.write_text(english(page), encoding="utf-8", newline="\n")
    other = target.with_name("id.html")
    other.write_text(indonesian(page), encoding="utf-8", newline="\n")
    print(f"Dashboard written to {target} and {other.name}")
    for text in untranslated(page, data.sales["flavor"].dropna().unique()):
        print(f"No English yet, add it to dashboard/english.py: {text}")
    if not args.no_open:
        webbrowser.open(target.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
