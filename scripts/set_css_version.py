"""Point every page at the current stylesheet.

    python3 scripts/set_css_version.py

Run it after editing public/assets/site.css. It writes a short code taken from
the stylesheet's contents into each page's link, for example
/assets/site.css?v=1a2b3c4d. A browser treats a new address as a new file, so a
changed stylesheet is always fetched and nobody is left looking at an old copy.
The tests fail if the code on a page does not match the stylesheet.
"""

import hashlib
import re
from pathlib import Path

PUBLIC = Path(__file__).resolve().parent.parent / "public"
LINK = re.compile(r'href="/assets/site\.css(\?v=[0-9a-f]+)?"')


def version() -> str:
    return hashlib.sha1((PUBLIC / "assets" / "site.css").read_bytes()).hexdigest()[:8]


def main() -> None:
    code = version()
    changed = 0
    for page in sorted(PUBLIC.glob("**/index.html")):
        text = page.read_text(encoding="utf-8")
        new, count = LINK.subn(f'href="/assets/site.css?v={code}"', text)
        if count != 1:
            raise SystemExit(f"{page} must link the stylesheet exactly once, found {count}")
        if new != text:
            page.write_text(new, encoding="utf-8")
            changed += 1
    print(f"stylesheet version {code}: updated {changed} page(s)")


if __name__ == "__main__":
    main()
