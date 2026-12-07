"""Checks on the static site in public/.

Standard library only, plus pytest. Nothing here opens the network. The tests
are strict on purpose: the site is public, makes privacy promises, and must
not drift from them. Checks that need the owner's input (contact email,
retention period, sample audio) are marked `integration` and run before the
site goes live: python -m pytest -m integration
"""

import hashlib
import re
import struct
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
SITE = "https://ceremoni.tech"

PAGES = {
    "": "index.html",
    "demo/": "demo/index.html",
    "privacy/": "privacy/index.html",
    "terms/": "terms/index.html",
}
# Served by the Ceremoni app, not by this folder, so they cannot resolve here.
APP_ROUTES = {"/admin"}
VOID = {"img", "meta", "link", "br", "hr", "input", "source"}


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.elements = []  # (tag, attrs)
        self.headings = []  # (level, text)
        self.links = []  # (attrs, text)
        self.outside_partners = []  # visible text outside <section id="partners">
        self._in_partners = False
        self.title = ""
        self.visible = []
        self._open = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = {k: (v if v is not None else "") for k, v in attrs}
        self.elements.append((tag, attrs))
        if tag in VOID:
            return
        entry = {"tag": tag, "attrs": attrs, "text": []}
        if tag == "section" and attrs.get("id") == "partners":
            self._in_partners = True
        self._open.append(entry)

    def handle_endtag(self, tag):
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i]["tag"] == tag:
                entry = self._open.pop(i)
                if tag == "section" and entry["attrs"].get("id") == "partners":
                    self._in_partners = False
                text = " ".join("".join(entry["text"]).split())
                if tag == "title":
                    self.title = text
                elif re.fullmatch(r"h[1-6]", tag):
                    self.headings.append((int(tag[1]), text))
                elif tag == "a":
                    self.links.append((entry["attrs"], text))
                return

    def handle_data(self, data):
        self.visible.append(data)
        if not self._in_partners:
            self.outside_partners.append(data)
        for entry in self._open:
            entry["text"].append(data)

    def tags(self, name):
        return [a for t, a in self.elements if t == name]

    def meta(self, key, value):
        for attrs in self.tags("meta"):
            if attrs.get(key) == value:
                return attrs.get("content", "")
        return None

    def ids(self):
        return {a["id"] for _, a in self.elements if "id" in a}

    def classes(self):
        found = set()
        for _, a in self.elements:
            found.update(a.get("class", "").split())
        return found


def read(rel):
    return (PUBLIC / rel).read_text(encoding="utf-8")


def parse(rel):
    return Page(read(rel))


LICENCE = PUBLIC / "assets" / "fonts" / "OFL.txt"
ICON_LICENCE = PUBLIC / "assets" / "icons" / "LICENSE.txt"


def all_text_files(include_licence=True):
    files = [p for p in PUBLIC.rglob("*") if p.is_file() and p.suffix in {".html", ".css", ".svg", ".xml", ".txt"}]
    return files if include_licence else [p for p in files if p not in (LICENCE, ICON_LICENCE)]


@pytest.fixture(scope="module")
def pages():
    return {path: parse(rel) for path, rel in PAGES.items()}


@pytest.fixture(scope="module")
def css():
    return read("assets/site.css")


# ---- every page -----------------------------------------------------------

def test_every_page_exists():
    for rel in PAGES.values():
        assert (PUBLIC / rel).is_file(), rel


@pytest.mark.parametrize("path", PAGES)
def test_one_h1_and_headings_never_skip_a_level(pages, path):
    headings = pages[path].headings
    levels = [lvl for lvl, _ in headings]
    assert levels.count(1) == 1, f"{path!r} has {levels.count(1)} h1"
    assert levels[0] == 1
    for before, after in zip(levels, levels[1:]):
        assert after <= before + 1, f"{path!r} jumps from h{before} to h{after}"
    assert all(text for _, text in headings), "an empty heading"


def test_titles_and_descriptions_are_unique_and_sized(pages):
    titles = [p.title for p in pages.values()]
    assert all(titles) and len(set(titles)) == len(titles)
    assert pages[""].title == "Ceremoni | Every Name Deserves to Be Said Right"
    descriptions = [p.meta("name", "description") for p in pages.values()]
    assert all(d and 70 <= len(d) <= 160 for d in descriptions), [len(d or "") for d in descriptions]
    assert len(set(descriptions)) == len(descriptions)


@pytest.mark.parametrize("path", PAGES)
def test_canonical_and_social_tags(pages, path):
    page = pages[path]
    canonical = [a["href"] for a in page.tags("link") if a.get("rel") == "canonical"]
    assert canonical == [f"{SITE}/{path}"]
    assert page.meta("property", "og:title") == page.title
    assert page.meta("property", "og:description") == page.meta("name", "description")
    assert page.meta("property", "og:url") == f"{SITE}/{path}"
    assert page.meta("property", "og:image") == f"{SITE}/assets/og-image.png"
    assert page.meta("property", "og:image:alt")
    assert page.meta("name", "twitter:card") == "summary_large_image"
    assert any(a.get("rel") == "icon" for a in page.tags("link"))
    assert page.meta("name", "viewport")
    assert 'lang="en"' in read(PAGES[path])[:200]


@pytest.mark.parametrize("path", PAGES)
def test_landmarks_and_skip_link(pages, path):
    page = pages[path]
    tag_names = [t for t, _ in page.elements]
    assert tag_names.count("header") == 1 and tag_names.count("footer") == 1 and tag_names.count("main") == 1
    assert any(a.get("id") == "main" for a in page.tags("main"))
    first_link = page.links[0][0]
    assert first_link.get("class") == "skip" and first_link.get("href") == "#main"
    assert all(a.get("aria-label") for a in page.tags("nav")), "every nav needs a label"


def test_header_and_footer_are_identical_on_every_page():
    def grab(text, tag):
        return " ".join(re.search(rf"<{tag}[ >].*?</{tag}>", text, re.S).group(0).split())

    texts = [read(rel) for rel in PAGES.values()]
    for tag in ("header", "footer"):
        assert len({grab(t, tag) for t in texts}) == 1, f"{tag} differs between pages"


def test_login_links_go_to_the_existing_sign_in(pages):
    for path, page in pages.items():
        logins = [(a, t) for a, t in page.links if a.get("data-event") == "login"]
        assert logins, f"{path!r} has no Log in link"
        for attrs, text in logins:
            assert attrs["href"] == "/admin" and text == "Log in"
        assert not [a for a, t in page.links if a.get("href", "").startswith("/admin/")], "deep links into the dashboard"


def test_demo_links_point_at_the_demo_page(pages):
    for page in pages.values():
        for attrs, _ in page.links:
            if attrs.get("data-event") == "demo-cta":
                assert attrs["href"] in {"/demo/"} or attrs["href"].startswith("mailto:")


# ---- privacy and safety rules ---------------------------------------------

def test_no_scripts_inline_styles_or_event_handlers(pages):
    for path, page in pages.items():
        for tag, attrs in page.elements:
            assert tag not in {"script", "style", "iframe", "form", "object", "embed"}, (path, tag)
            assert "style" not in attrs, (path, tag, "inline style")
            assert not [k for k in attrs if k.startswith("on")], (path, tag, "event handler")


ALLOWED_URLS = ("https://ceremoni.tech", "http://www.w3.org/2000/svg", "http://www.sitemaps.org/schemas/sitemap/0.9")


def test_no_third_party_urls_in_any_file():
    for path in all_text_files(include_licence=False):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"https?://[^\s\"'<>)]+", text):
            assert match.group(0).startswith(ALLOWED_URLS), f"{path.relative_to(ROOT)}: {match.group(0)}"
        assert "//cdn" not in text and "@import" not in text, path.name


def test_only_the_site_owns_absolute_urls_in_html(pages):
    for path, page in pages.items():
        for attrs, _ in page.links:
            href = attrs.get("href", "")
            assert not href.startswith(("http:", "https:", "//")) or href.startswith(SITE), (path, href)


def test_no_em_dash_anywhere():
    for path in all_text_files():
        assert "\u2014" not in path.read_text(encoding="utf-8"), path.name  # written as an escape so this file has none itself


CLAIMS = re.compile(r"\b(accurate|accurately|guarantee[sd]?|perfect|perfectly|100%|ai-powered|revolutionary)\b", re.I)
COMPLIANCE = re.compile(r"\b(ferpa|gdpr|ccpa|soc ?2|hipaa|iso ?27001)\b", re.I)
INSTITUTIONS = re.compile(r"(texas tech|\bttu\b|lubbock|honors college|red raider)", re.I)


@pytest.mark.parametrize("path", ["", "demo/"])
def test_marketing_copy_makes_no_unverified_claims(pages, path):
    text = " ".join(pages[path].visible) + " " + (pages[path].meta("name", "description") or "")
    hit = CLAIMS.search(text)
    assert not hit, f"claim word on {path!r}: {hit.group(0)}"


def test_no_compliance_claims_and_no_institution_named(pages):
    for path, page in pages.items():
        text = " ".join(page.visible) + " " + (page.meta("name", "description") or "")
        assert not COMPLIANCE.search(text), (path, COMPLIANCE.search(text).group(0))
        # The Universities section is the one place an institution may be named.
        outside = " ".join(page.outside_partners) + " " + (page.meta("name", "description") or "")
        assert not INSTITUTIONS.search(outside), (path, INSTITUTIONS.search(outside).group(0))


# ---- links, images, assets --------------------------------------------------

def _resolve(path):
    path = path.split("#")[0].split("?")[0]
    target = PUBLIC / path.lstrip("/")
    return target / "index.html" if path.endswith("/") or target.is_dir() else target


def test_every_internal_link_and_asset_resolves(pages):
    for path, page in pages.items():
        refs = [a.get("href") for a in page.tags("a")] + [a.get("href") for a in page.tags("link") if a.get("rel") != "canonical"]
        refs += [a.get("src") for a in page.tags("img")]
        for ref in filter(None, refs):
            if ref.startswith(("mailto:", SITE, "https://ceremoni.tech")):
                continue
            if ref.startswith("#"):
                assert ref[1:] in page.ids(), (path, ref)
                continue
            assert ref.startswith("/"), (path, ref, "use root-relative links")
            if ref.split("#")[0] in APP_ROUTES:
                continue
            assert _resolve(ref).is_file(), (path, ref)
            if "#" in ref and ref.split("#")[0] in {"/", ""}:
                assert ref.split("#")[1] in pages[""].ids(), (path, ref)


def test_every_image_has_alt_size_and_a_matching_viewbox(pages):
    for path, page in pages.items():
        for img in page.tags("img"):
            assert img.get("alt", "").strip(), (path, img.get("src"), "alt text")
            assert img.get("width", "").isdigit() and img.get("height", "").isdigit(), (path, img.get("src"))
            file = _resolve(img["src"])
            if file.suffix == ".svg":
                root = ET.parse(file).getroot()
                assert root.get("viewBox") == f"0 0 {img['width']} {img['height']}", (file.name, root.get("viewBox"))
                assert any(c.tag.endswith("title") for c in root), (file.name, "needs a <title>")


def test_social_image_is_a_real_png_of_the_right_size():
    data = (PUBLIC / "assets/og-image.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (1200, 630)
    assert len(data) < 300_000


def test_favicon_and_svgs_are_clean_xml():
    for file in (PUBLIC / "assets").rglob("*.svg"):
        root = ET.parse(file).getroot()
        text = file.read_text(encoding="utf-8")
        assert root.tag.endswith("svg") and "<script" not in text and "<image" not in text, file.name
        assert len(text) < 12_000, f"{file.name} is {len(text)} bytes"


# ---- partners and samples ---------------------------------------------------

def test_a_partner_can_only_appear_with_permission(pages):
    home = pages[""]
    assert home.ids() >= {"problem", "how", "partners", "why", "request"}
    partner_items = [a for a in home.tags("li") if "partner" in a.get("class", "").split()]
    for item in partner_items:
        assert item.get("data-permission") == "confirmed", "a partner is listed without confirmed permission"
    assert any(a.get("class") == "partner-list" and a.get("aria-label") for a in home.tags("ul"))


def test_sample_audio_is_hidden_until_it_exists_and_always_has_a_transcript(pages):
    home = pages[""]
    hear = [a for t, a in home.elements if a.get("id") == "hear"]
    assert len(hear) == 1
    hidden = "hidden" in hear[0]
    audios = home.tags("audio")
    assert all("controls" in a for a in audios), "audio needs visible controls"
    transcripts = [a for a in home.tags("p") if "sample__transcript" in a.get("class", "").split()]
    assert len(transcripts) >= len(audios)
    if hidden:
        assert not [a for a, _ in home.links if a.get("href") == "/#hear" or a.get("href") == "#hear"], "nav link to a hidden section"
    else:
        for audio in audios:
            assert _resolve(audio["src"]).is_file(), audio["src"]
    listed = {Path(a["src"]).name for a in audios}
    on_disk = {p.name for p in (PUBLIC / "assets/samples").glob("*") if p.is_file() and p.name != ".gitkeep"}
    assert on_disk <= listed, f"unlisted files in samples/: {on_disk - listed}"


# ---- robots and sitemap -----------------------------------------------------

def test_robots_txt():
    lines = [l.strip() for l in read("robots.txt").splitlines() if l.strip()]
    assert "User-agent: *" in lines
    for private in ("/admin", "/audio", "/health"):
        assert f"Disallow: {private}" in lines
    assert f"Sitemap: {SITE}/sitemap.xml" in lines


def test_sitemap_lists_exactly_the_pages():
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [u.text for u in ET.parse(PUBLIC / "sitemap.xml").getroot().findall("s:url/s:loc", ns)]
    assert sorted(urls) == sorted(f"{SITE}/{p}" for p in PAGES)


# ---- the stylesheet -----------------------------------------------------------

def test_stylesheet_basics(css):
    assert len(css.encode()) < 14_336
    for needle in ("prefers-reduced-motion", ":focus-visible", "[hidden]", "712px", "font-display"):
        assert needle in css, needle
    assert "url(http" not in css and "@import" not in css


# Section hooks the pages carry for later use (selectors, analytics). They need
# no rules of their own, so a missing style on these is not a typo.
HOOK_CLASSES = {"problem", "partners"}


def test_every_class_the_pages_use_is_styled(pages, css):
    styled = set(re.findall(r"\.([A-Za-z_][\w-]*)", css)) | HOOK_CLASSES
    used = set().union(*(p.classes() for p in pages.values()))
    assert used <= styled, f"classes with no style: {sorted(used - styled)}"


# ---- before the site goes live (owner input needed) ----------------------------

@pytest.mark.integration
def test_no_placeholder_left_for_the_owner():
    for path in all_text_files():
        text = path.read_text(encoding="utf-8")
        for token in ("CONTACT_EMAIL", "RETENTION_PERIOD", "DATA_CONTROLLER"):
            assert token not in text, f"{path.relative_to(ROOT)} still has {token}"


def test_the_font_is_self_hosted_small_and_licensed(css):
    font = PUBLIC / "assets/fonts/inter-latin-var.woff"
    assert font.is_file() and font.stat().st_size < 100_000
    assert "SIL OPEN FONT LICENSE" in LICENCE.read_text(encoding="utf-8")
    assert "/assets/fonts/inter-latin-var.woff" in css, "@font-face must point at the shipped file"
    assert "fonts.googleapis" not in css


def test_the_institution_is_named_only_in_the_universities_section(pages):
    home = pages[""]
    logos = [a for t, a in home.elements if t == "img" and a.get("src", "").startswith("/assets/partners/")]
    assert [a["alt"] for a in logos] == ["Texas Tech University Honors College"]
    for path, page in pages.items():
        outside = " ".join(page.outside_partners)
        assert not INSTITUTIONS.search(outside), (path, INSTITUTIONS.search(outside).group(0))
    # and it appears as a confirmed partner entry, not just in a sentence
    assert [a for t, a in home.elements if t == "li" and "partner" in a.get("class", "").split()
            and a.get("data-permission") == "confirmed"]


def test_partner_logos_are_gray_until_hovered(css):
    assert re.search(r"\.partner img\s*\{[^}]*grayscale\(1\)", css)
    assert re.search(r"\.partner:hover img\s*\{[^}]*filter:\s*none", css)
    assert "@media (hover: hover)" in css, "hover colour only where there is a pointer"


def test_every_partner_tile_is_a_logo_with_alt_text_and_a_sane_file(pages):
    for path, page in pages.items():
        tiles = [a for t, a in page.elements if t == "li" and "partner" in a.get("class", "").split()]
        if not tiles:
            continue
        logos = [a for t, a in page.elements if t == "img" and a.get("src", "").startswith("/assets/partners/")]
        assert len(logos) == len(tiles), "each partner is shown by its logo, not by typed text"
        for img in logos:
            assert img.get("alt", "").strip()
            file = _resolve(img["src"])
            data = file.read_bytes()
            assert file.suffix in {".svg", ".png"} and len(data) < 150_000, (file.name, len(data))
            if file.suffix == ".png":
                assert data[:8] == b"\x89PNG\r\n\x1a\n"
                width, height = struct.unpack(">II", data[16:24])
                assert (str(width), str(height)) == (img["width"], img["height"]), "width and height attributes must match the file"


def test_every_page_links_the_stylesheet_with_its_current_content_code(pages):
    """A changed stylesheet must change its address, or a browser may keep an old copy."""
    code = hashlib.sha1((PUBLIC / "assets/site.css").read_bytes()).hexdigest()[:8]
    for path, page in pages.items():
        hrefs = [a["href"] for a in page.tags("link") if a.get("rel") == "stylesheet"]
        assert hrefs == [f"/assets/site.css?v={code}"], f"{path!r}: run python3 scripts/set_css_version.py"


# ---- the "Built for real ceremonies" section ---------------------------------------

def _build_why():
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_why", ROOT / "scripts" / "build_why.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _why_html():
    return re.search(r'<section id="why".*?</section>', read("index.html"), re.S).group(0)


def test_the_why_section_is_exactly_what_its_data_file_produces():
    assert _why_html() == _build_why().render(), "run: python3 scripts/build_why.py"


def test_the_why_section_has_six_cards_in_order_icon_title_text():
    section = Page(_why_html())
    assert [t for lvl, t in section.headings if lvl == 2] == ["Built for real ceremonies."]
    assert "Designed around how graduation ceremonies actually work." in " ".join(section.visible)
    cards = [t for t, a in section.elements if t == "article"]
    assert len(cards) == 6
    order = [t for t, a in section.elements if t in {"article", "span", "h3", "p"} and (t != "p" or a.get("class") == "card__text")]
    assert order == ["article", "span", "h3", "p"] * 6
    for tag, attrs in section.elements:
        if tag == "span" and attrs.get("class") == "card__icon":
            assert attrs.get("aria-hidden") == "true", "icons are decoration, the title names the card"
        if tag == "svg":
            assert (attrs["width"], attrs["height"], attrs["viewbox"]) == ("28", "28", "0 0 24 24")  # the parser lowercases names
            assert attrs["stroke"] == "currentColor" and attrs["fill"] == "none"


def test_the_why_section_sells_the_value_and_not_the_implementation():
    text = " ".join(Page(_why_html()).visible).lower()
    for word in ("double major", "reader", "batch", "phonetic", "ipa", "openai", "azure", "microsoft", "sql", "queue"):
        assert word not in text, f"implementation detail in the Why section: {word}"
    # recording is offered before the ceremony as well as at check-in, never only at check-in
    assert "before the ceremony or during check-in" in text
    # no absolute claim about accuracy
    assert not re.search(r"\b(accurate|accurately|perfect|guarantee)", text)


def test_the_why_data_uses_only_icons_it_has_and_the_licence_is_shipped():
    import json

    why = json.loads((ROOT / "content" / "why-ceremoni.json").read_text(encoding="utf-8"))
    icons = json.loads((ROOT / "content" / "icons.json").read_text(encoding="utf-8"))
    assert [c["icon"] for c in why["cards"]] == ["audio-lines", "clock", "smartphone", "sliders-horizontal", "qr-code", "shield-check"]
    assert {c["icon"] for c in why["cards"]} <= set(icons)
    licence = (PUBLIC / "assets/icons/LICENSE.txt").read_text(encoding="utf-8")
    assert "ISC License" in licence and "Lucide" in licence and "MIT License" in licence


def test_the_nav_still_says_why_ceremoni_and_reaches_the_section(pages):
    home = pages[""]
    nav = [(a, t) for a, t in home.links if a.get("href") == "/#why"]
    assert nav and all(t == "Why Ceremoni" for _, t in nav)
    assert [a for t, a in home.elements if a.get("id") == "why"] and len([1 for t, a in home.elements if a.get("id") == "why"]) == 1


def test_cards_look_informational_not_clickable(css):
    block = css[css.index(".card {"): css.index(".card {") + 400]
    assert "cursor" not in css[css.index(".card {"): css.index(".card__icon")]
    assert "pointer" not in block
    assert re.search(r"\.card__icon\s*\{[^}]*color:\s*var\(--accent\)", css)
    assert re.search(r"\.card:hover\s*\{[^}]*border-color", css)
