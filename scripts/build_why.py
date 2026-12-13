"""Write the "Built for real ceremonies" section of the home page.

    python3 scripts/build_why.py

The words live in content/why-ceremoni.json. This rewrites the
<section id="why"> block of public/index.html from them as a numbered index,
so an item is added or reworded in the data file and not in the markup. The
numbers come from the order of the items. The site has no JavaScript and no
build step, so this runs by hand and its output is committed. The tests fail
if the page and the data disagree.
"""

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "public" / "index.html"
SECTION = re.compile(r'<section\b[^>]*\bid="why"[^>]*>.*?</section>', re.S)


def _text(value: str) -> str:
    return html.escape(value, quote=False)


def render() -> str:
    content = json.loads((ROOT / "content" / "why-ceremoni.json").read_text(encoding="utf-8"))
    items = []
    for number, item in enumerate(content["items"], start=1):
        items.append(
            '      <li class="index__item">\n'
            f'        <span class="index__num" aria-hidden="true">{number:02d}</span>\n'
            f'        <h3 class="index__title">{_text(item["title"])}</h3>\n'
            f'        <p class="index__text">{_text(item["text"])}</p>\n'
            "      </li>"
        )
    return (
        '<section id="why" class="why">\n'
        '  <div class="wrap why__grid">\n'
        '    <div class="why__intro">\n'
        f'      <h2 class="h-section">{_text(content["heading"])}</h2>\n'
        f'      <p class="why__lede">{_text(content["intro"])}</p>\n'
        "    </div>\n"
        '    <ol class="index">\n'
        + "\n".join(items)
        + "\n    </ol>\n  </div>\n</section>"
    )


def main() -> None:
    page = PAGE.read_text(encoding="utf-8")
    new, count = SECTION.subn(lambda _: render(), page)
    if count != 1:
        raise SystemExit(f"expected exactly one <section id=\"why\"> in {PAGE}, found {count}")
    if new != page:
        PAGE.write_text(new, encoding="utf-8")
        print("rewrote the Why section")
    else:
        print("the Why section is already up to date")


if __name__ == "__main__":
    main()
