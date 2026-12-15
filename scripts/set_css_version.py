"""Point every page at the current stylesheet and scripts.

    python3 scripts/set_css_version.py

Run it after editing public/assets/site.css or any script beside it. It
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
SCRIPTS = ("player.js", "printer.js", "voice.js", "stepper.js")


def version(name: str = "site.css") -> str:
    return hashlib.sha1((PUBLIC / "assets" / name).read_bytes()).hexdigest()[:8]


def main() -> None:
    code = version()
    changed = 0
    for page in sorted(PUBLIC.glob("**/index.html")):
        text = page.read_text(encoding="utf-8")
        new, count = LINK.subn(f'href="/assets/site.css?v={code}"', text)
        if count != 1:
            raise SystemExit(f"{page} must link the stylesheet exactly once, found {count}")
        for name in SCRIPTS:
            link = re.compile(rf'src="/assets/{re.escape(name)}(\?v=[0-9a-f]+)?"')
            new = link.sub(f'src="/assets/{name}?v={version(name)}"', new)
        if new != text:
            page.write_text(new, encoding="utf-8")
            changed += 1
    print(f"stylesheet {code}: updated {changed} page(s)")


if __name__ == "__main__":
    main()
