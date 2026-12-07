"""Write the "Built for real ceremonies" section of the home page.

    python3 scripts/build_why.py

The words live in content/why-ceremoni.json and the icon shapes in
content/icons.json (Lucide, see public/assets/icons/LICENSE.txt). This
rewrites the <section id="why"> block of public/index.html from them, so a
card is added or reworded in the data file and not in the markup. The site has
no JavaScript and no build step, so this runs by hand and its output is
committed. The tests fail if the page and the data disagree.
"""

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "public" / "index.html"
SECTION = re.compile(r'<section id="why".*?</section>', re.S)


def _text(value: str) -> str:
    return html.escape(value, quote=False)


def _attr(value: str) -> str:
    return html.escape(value, quote=True)


def _icon(nodes: list) -> str:
    shapes = "".join(
        f"<{tag} " + " ".join(f'{name}="{_attr(str(value))}"' for name, value in attrs.items()) + " />"
        for tag, attrs in nodes
    )
    return (
        '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" focusable="false">'
        + shapes
        + "</svg>"
    )


def render() -> str:
    content = json.loads((ROOT / "content" / "why-ceremoni.json").read_text(encoding="utf-8"))
    icons = json.loads((ROOT / "content" / "icons.json").read_text(encoding="utf-8"))
    cards = []
    for card in content["cards"]:
        cards.append(
            '      <article class="card">\n'
            f'        <span class="card__icon" aria-hidden="true">{_icon(icons[card["icon"]])}</span>\n'
            f'        <h3 class="card__title">{_text(card["title"])}</h3>\n'
            f'        <p class="card__text">{_text(card["text"])}</p>\n'
            "      </article>"
        )
    return (
        '<section id="why" class="section section--surface">\n'
        '  <div class="wrap">\n'
        f'    <h2 class="h-section">{_text(content["heading"])}</h2>\n'
        f'    <p class="lede">{_text(content["intro"])}</p>\n'
        '    <div class="why-grid">\n'
        + "\n".join(cards)
        + "\n    </div>\n  </div>\n</section>"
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
