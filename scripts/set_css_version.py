"""Point every page at the current stylesheet and player script.

    python3 scripts/set_css_version.py

Run it after editing public/assets/site.css or public/assets/player.js. It
writes a short code taken from each file's contents into the pages, for example
/assets/site.css?v=1a2b3c4d. A browser treats a new address as a new file, so a
changed file is always fetched and nobody is left looking at an old copy.
The tests fail if the code on a page does not match the file.
"""

import hashlib
import re
from pathlib import Path

PUBLIC = Path(__file__).resolve().parent.parent / "public"
LINK = re.compile(r'href="/assets/site\.css(\?v=[0-9a-f]+)?"')
SCRIPT = re.compile(r'src="/assets/player\.js(\?v=[0-9a-f]+)?"')


def version(name: str = "site.css") -> str:
    return hashlib.sha1((PUBLIC / "assets" / name).read_bytes()).hexdigest()[:8]


def main() -> None:
    code = version()
    player = version("player.js")
    changed = 0
    for page in sorted(PUBLIC.glob("**/index.html")):
        text = page.read_text(encoding="utf-8")
        new, count = LINK.subn(f'href="/assets/site.css?v={code}"', text)
        if count != 1:
            raise SystemExit(f"{page} must link the stylesheet exactly once, found {count}")
        new = SCRIPT.sub(f'src="/assets/player.js?v={player}"', new)
        if new != text:
            page.write_text(new, encoding="utf-8")
            changed += 1
    print(f"stylesheet {code}, player {player}: updated {changed} page(s)")


if __name__ == "__main__":
    main()
