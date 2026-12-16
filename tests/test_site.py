"""Checks on the static site in public/.

Standard library only, plus pytest. Nothing here opens the network. The tests
are strict on purpose: the site is public, makes privacy promises, and must
not drift from them. Checks that need the owner's input (contact email,
retention period, sample audio) are marked `integration` and run before the
site goes live: python -m pytest -m integration
"""

import hashlib
import json
import re
import struct
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
SITE = "https://ceremoni.tech"
# The dashboard lives on its own address, on Render. The site only links to it
APP = "https://app.ceremoni.tech"

PAGES = {
    "": "index.html",
    "demo/": "demo/index.html",
    "privacy/": "privacy/index.html",
    "terms/": "terms/index.html",
}
# Served by the Ceremoni app, not by this folder, so they cannot resolve here.
APP_ROUTES = set()
VOID = {"img", "meta", "link", "br", "hr", "input", "source"}
# The only places an institution may be named.
NAMING_SECTIONS = {"partners", "case-study"}


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.elements = []  # (tag, attrs)
        self.headings = []  # (level, text)
        self.main_headings = []  # h1 and h2 text inside <main>
        self.links = []  # (attrs, text)
        self.main_sections = []  # attrs of the <section> children of <main>
        self.within = []  # (section id or class, tag, attrs) for everything inside a main section
        self.outside_named = []  # text outside the sections that may name an institution
        self.title = ""
        self.visible = []
        self._open = []
        self.feed(text)

    def _section(self):
        """The name of the open top-level section: its id, or "hero"."""
        for entry in self._open:
            if "name" in entry:
                return entry["name"]
        return None

    def handle_starttag(self, tag, attrs):
        attrs = {k: (v if v is not None else "") for k, v in attrs}
        self.elements.append((tag, attrs))
        entry = {"tag": tag, "attrs": attrs, "text": []}
        if tag == "section" and self._open and self._open[-1]["tag"] == "main":
            self.main_sections.append(attrs)
            entry["name"] = "hero" if "hero" in attrs.get("class", "").split() else attrs.get("id", "")
        elif self._section() is not None:
            self.within.append((self._section(), tag, attrs))
        if tag not in VOID:
            self._open.append(entry)

    def handle_endtag(self, tag):
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i]["tag"] == tag:
                entry = self._open.pop(i)
                text = " ".join("".join(entry["text"]).split())
                if tag == "title":
                    self.title = text
                elif re.fullmatch(r"h[1-6]", tag):
                    self.headings.append((int(tag[1]), text))
                    if tag in {"h1", "h2"} and any(e["tag"] == "main" for e in self._open):
                        self.main_headings.append(text)
                elif tag == "a":
                    self.links.append((entry["attrs"], text))
                return

    def handle_data(self, data):
        self.visible.append(data)
        if not any(e["tag"] == "section" and e["attrs"].get("id") in NAMING_SECTIONS for e in self._open):
            self.outside_named.append(data)
        for entry in self._open:
            entry["text"].append(data)

    def inside(self, section, tag=None):
        """Attributes of the elements inside one top-level section."""
        return [a for s, t, a in self.within if s == section and tag in (None, t)]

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


class Element:
    """One element with its children, for checks about what is inside what."""

    def __init__(self, tag, attrs):
        self.tag = tag
        self.own = attrs
        self.classes = attrs.get("class", "").split()
        self.children = []
        self.chunks = []  # text and child elements, in document order

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    def find(self, tag):
        return [e for e in self.walk() if e.tag == tag]

    @property
    def attrs(self):
        return [e.own for e in self.walk()]

    @property
    def text(self):
        found = []
        for chunk in self.chunks:
            found.extend(chunk.text if isinstance(chunk, Element) else [chunk])
        return found

    def words(self):
        return " ".join("".join(self.text).split())

    @staticmethod
    def tree(markup):
        root = Element("", {})
        stack = [root]

        class Builder(HTMLParser):
            def handle_starttag(self, tag, attrs):
                node = Element(tag, {k: v or "" for k, v in attrs})
                stack[-1].children.append(node)
                stack[-1].chunks.append(node)
                if tag not in VOID:
                    stack.append(node)

            def handle_startendtag(self, tag, attrs):
                self.handle_starttag(tag, attrs)
                if tag not in VOID:
                    self.handle_endtag(tag)

            def handle_endtag(self, tag):
                for i in range(len(stack) - 1, 0, -1):
                    if stack[i].tag == tag:
                        del stack[i:]
                        return

            def handle_data(self, data):
                stack[-1].chunks.append(data)

        Builder(convert_charrefs=True).feed(markup)
        return root

    @staticmethod
    def first(markup, class_name):
        return next((e for e in Element.tree(markup).walk() if class_name in e.classes), None)


def read(rel):
    return (PUBLIC / rel).read_text(encoding="utf-8")


def parse(rel):
    return Page(read(rel))


FONTS = PUBLIC / "assets" / "fonts"
LICENCES = {"instrument-sans-latin-var.woff2": FONTS / "OFL-instrument-sans.txt",
            "gelasio-latin-bold.woff2": FONTS / "OFL-gelasio.txt",
            "dejavu-mono-latin-regular.woff": FONTS / "LICENSE-dejavu.txt",
            "instrument-serif-latin-regular.woff": FONTS / "OFL-instrument-serif.txt",
            "instrument-serif-latin-italic.woff": FONTS / "OFL-instrument-serif.txt"}


# Code by someone else, used under a licence that asks for its notice to be kept
CODE_LICENCES = {"stepper.js": PUBLIC / "assets" / "stepper-licence.txt"}


def all_text_files(include_licence=True):
    files = [p for p in PUBLIC.rglob("*") if p.is_file() and p.suffix in {".html", ".css", ".js", ".svg", ".xml", ".txt"}]
    licences = set(LICENCES.values()) | set(CODE_LICENCES.values())
    return files if include_licence else [p for p in files if p not in licences]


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
            assert attrs["href"] == f"{APP}/admin" and text == "Log in"
        assert not [a for a, t in page.links if a.get("href", "").startswith(f"{APP}/admin/")], "deep links into the dashboard"


def test_demo_links_point_at_the_demo_page(pages):
    for page in pages.values():
        for attrs, _ in page.links:
            if attrs.get("data-event") == "demo-cta":
                assert attrs["href"] in {"/demo/"} or attrs["href"].startswith("mailto:")


def test_demo_buttons_and_login_links_keep_their_data_event(pages):
    for path, page in pages.items():
        for attrs, text in page.links:
            if attrs.get("href") == "/demo/" and "btn" in attrs.get("class", "").split():
                assert attrs.get("data-event") == "demo-cta", (path, text)
            if attrs.get("href") == f"{APP}/admin":
                assert attrs.get("data-event") == "login", (path, text)
    for path in ("", "demo/", "privacy/", "terms/"):
        assert [a for a, _ in pages[path].links if a.get("data-event") == "demo-cta"], f"{path!r} has no demo link"


# ---- privacy and safety rules ---------------------------------------------

def test_no_scripts_inline_styles_or_event_handlers(pages):
    for path, page in pages.items():
        for tag, attrs in page.elements:
            # The exception: the home page loads our own small scripts
            if tag == "script" and path == "":
                ours = ("/assets/player.js?v=", "/assets/printer.js?v=", "/assets/voice.js?v=", "/assets/stepper.js?v=")
                assert attrs.get("src", "").startswith(ours) and "defer" in attrs, attrs
                continue
            assert tag not in {"script", "style", "iframe", "form", "object", "embed"}, (path, tag)
            assert "style" not in attrs, (path, tag, "inline style")
            assert not [k for k in attrs if k.startswith("on")], (path, tag, "event handler")


def test_the_scripts_are_current_and_keep_to_themselves():
    """A changed script must change its address, and none may phone anywhere."""
    text = read("index.html")
    scripts = re.findall(r"<script\b([^>]*)>(.*?)</script>", text, re.S)
    assert len(scripts) == 4 and not any(body.strip() for _, body in scripts), "four scripts, nothing written in the page"
    for (attrs, _), name in zip(scripts, ("player.js", "printer.js", "voice.js", "stepper.js")):
        code = hashlib.sha1((PUBLIC / "assets" / name).read_bytes()).hexdigest()[:8]
        assert f'src="/assets/{name}?v={code}"' in attrs, "run python3 scripts/set_css_version.py"
        source = read(f"assets/{name}")
        for banned in ("fetch(", "XMLHttpRequest", "sendBeacon", "cookie", "localStorage", "sessionStorage", "http"):
            assert banned not in source, (name, banned)


def test_borrowed_code_keeps_its_notice():
    for script, licence in CODE_LICENCES.items():
        assert licence.name in read(f"assets/{script}"), script
        text = licence.read_text(encoding="utf-8")
        assert "MIT License" in text and "Andrii Boichuk" in text and "permission notice" in text, licence.name


def test_every_sample_has_its_waveform(pages):
    for audio in pages[""].tags("audio"):
        peaks = audio.get("data-peaks", "").split(",")
        assert len(peaks) == 48 and all(p.isdigit() and 0 < int(p) <= 100 for p in peaks), audio.get("src")
        # Shown before the browser has read the file
        assert float(audio.get("data-duration", "0")) > 0, audio.get("src")


ALLOWED_URLS = ("https://ceremoni.tech", "https://app.ceremoni.tech", "http://www.w3.org/2000/svg", "http://www.sitemaps.org/schemas/sitemap/0.9")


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
            assert not href.startswith(("http:", "https:", "//")) or href.startswith((SITE, APP)), (path, href)


def test_no_em_dash_anywhere():
    for path in all_text_files():
        assert "\u2014" not in path.read_text(encoding="utf-8"), path.name  # written as an escape so this file has none itself


CLAIMS = re.compile(r"\b(accurate|accurately|guarantee[sd]?|perfect|perfectly|100%|ai-powered|revolutionary)\b", re.I)
COMPLIANCE = re.compile(r"\b(ferpa|gdpr|ccpa|soc ?2|hipaa|iso ?27001)\b", re.I)
APPROVED_FERPA_SENTENCES = (
    "Ceremoni is committed to protecting student education records and supporting educational institutions in meeting their "
    "obligations under the Family Educational Rights and Privacy Act (FERPA), 20 U.S.C. \u00a7 1232g and 34 CFR Part 99.",
    "Ceremoni personnel responsible for handling student information receive FERPA training and are expected to maintain "
    "the confidentiality and security of student records.",
)
INSTITUTIONS = re.compile(r"(texas tech|\bttu\b|lubbock|honors college|red raider)", re.I)


@pytest.mark.parametrize("path", ["", "demo/"])
def test_marketing_copy_makes_no_unverified_claims(pages, path):
    text = " ".join(pages[path].visible) + " " + (pages[path].meta("name", "description") or "")
    hit = CLAIMS.search(text)
    assert not hit, f"claim word on {path!r}: {hit.group(0)}"


def test_no_compliance_claims_and_no_institution_named(pages):
    for path, page in pages.items():
        text = " ".join(page.visible) + " " + (page.meta("name", "description") or "")
        if path == "privacy/":
            # The privacy policy may name the student records law in these two sentences and nowhere else.
            # Any other mention, or a reworded sentence, fails until this list is changed on purpose.
            for sentence in APPROVED_FERPA_SENTENCES:
                assert sentence in text, "an approved FERPA sentence on the privacy page was changed"
                text = text.replace(sentence, "")
        assert not COMPLIANCE.search(text), (path, COMPLIANCE.search(text).group(0))
        # Only the partner band and the case study may name an institution.
        outside = " ".join(page.outside_named) + " " + (page.meta("name", "description") or "")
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
            if ref.startswith(("mailto:", SITE, APP)):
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
    transcripts = [a for a in home.tags("p") if any(c.endswith("__transcript") for c in a.get("class", "").split())]
    assert len(transcripts) >= len(audios)
    if not hidden:
        assert audios, "#hear is shown with nothing to play"
        for audio in home.inside("hear", "audio") + home.inside("hear", "source"):
            assert _is_sample(audio.get("src", "")), f"#hear is shown without {audio.get('src')!r} in samples/"
    listed = {Path(a["src"]).name for a in audios}
    on_disk = {p.name for p in (PUBLIC / "assets/samples").glob("*") if p.is_file() and p.name != ".DS_Store"}
    assert on_disk <= listed, f"unlisted files in samples/: {on_disk - listed}"


# ---- the home page layout ---------------------------------------------------

HIDDEN_SECTIONS = ("product", "case-study")


def _is_sample(src):
    return src.startswith("/assets/samples/") and (PUBLIC / "assets" / "samples" / Path(src).name).is_file()


def _section_attrs(page, name):
    found = [a for a in page.main_sections if a.get("id") == name]
    assert len(found) == 1, f"expected one <section id={name!r}> directly in <main>, found {len(found)}"
    return found[0]


def test_the_home_sections_are_in_order(pages):
    names = ["hero" if "hero" in a.get("class", "").split() else a.get("id") for a in pages[""].main_sections]
    assert names == ["hero", "partners", "problem", "how", "hear", "product", "why", "case-study", "request"]


def test_the_home_section_headings(pages):
    assert pages[""].main_headings == [
        "Every name deserves to be said right.",
        "Years of hard work. One name worth getting right.",
        "From check-in to the stage.",
        "Hear Ceremoni in action.",
        "Manage your ceremony.",
        "Built for real ceremonies.",
        "Ceremoni at Texas Tech.",
        "Bring Ceremoni to your next ceremony.",
    ]


def test_the_partner_band_is_labelled(pages):
    home = pages[""]
    assert _section_attrs(home, "partners").get("aria-labelledby") == "partners-label"
    assert [1 for a in home.inside("partners") if a.get("id") == "partners-label"], "the label is not in the band"


def test_the_hero_shows_a_name_card_for_the_founder():
    text = read("index.html")
    hero = re.search(r'<section\b[^>]*class="[^"]*\bhero\b[^"]*"[^>]*>.*?</section>', text, re.S)
    assert hero, "no hero section"
    card = Element.first(hero.group(0), "namecard")
    assert card is not None, "no element with class namecard in the hero"
    words = " ".join(card.text + [a.get(k, "") for a in card.attrs for k in ("alt", "aria-label")])
    assert "Lavneet Hora" in " ".join(words.split())


def test_how_it_works_is_a_three_stage_workflow(pages):
    inside = [(t, a) for s, t, a in pages[""].within if s == "how"]
    assert len([1 for t, a in inside if t == "ol" and "workflow" in a.get("class", "").split()]) == 1
    workflow = Element.first(read("index.html"), "workflow")
    assert workflow.tag == "ol"
    assert [(c.tag, "stage" in c.classes) for c in workflow.children] == [("li", True)] * 3
    titles = [[h.words() for h in stage.find("h3")] for stage in workflow.children]
    assert titles == [["Record"], ["Generate"], ["Announce"]]


@pytest.mark.parametrize("name", HIDDEN_SECTIONS)
def test_unfinished_sections_stay_hidden_and_unlinked(pages, name):
    home = pages[""]
    assert "hidden" in _section_attrs(home, name), f"#{name} must stay hidden until its assets are ready"
    for path, page in pages.items():
        linked = [a for a, _ in page.links if a.get("href") in {f"/#{name}", f"#{name}"}]
        assert not linked, (path, f"link to the hidden section #{name}")


@pytest.mark.parametrize("name", ["product", "case-study"])
def test_a_shown_section_has_its_pictures(pages, name):
    """If one of these is ever unhidden, it must have real files to show."""
    home = pages[""]
    if "hidden" in _section_attrs(home, name):
        return
    media = [a.get("src", "") for t in ("img", "source", "video") for a in home.inside(name, t)]
    assert media, f"#{name} is shown with no image or video"
    for src in media:
        assert src.startswith("/assets/") and _resolve(src).is_file(), (name, src)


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
    assert len(css.encode()) < 24_576
    for needle in ("prefers-reduced-motion", ":focus-visible", "[hidden]", "712px", "font-display"):
        assert needle in css, needle
    assert "url(http" not in css and "@import" not in css


# Section hooks the pages carry for later use (selectors, analytics). They need
# no rules of their own, so a missing style on these is not a typo.
HOOK_CLASSES = {"hero", "problem", "partners"}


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


# Licences that allow the font file to be committed and served
FREE_FONT_MARKS = ("SIL OPEN FONT LICENSE", "Bitstream Vera Fonts Copyright")

# Fontshare fonts may be self-hosted on the site but not redistributed, so their files are git-ignored
# and live only on the machine that deploys. A fresh clone falls back to the next font in the stack.
LOCAL_ONLY_FONTS = {"Array-Semibold.woff2", "Switzer-Variable.woff2"}


def test_the_fonts_are_self_hosted_small_and_licensed(css):
    shipped = {f.name for f in FONTS.glob("*.woff*")} - LOCAL_ONLY_FONTS
    assert shipped == set(LICENCES), "a font without a licence listed here"
    for name in LOCAL_ONLY_FONTS:
        assert f"/assets/fonts/{name}" in css, "@font-face must point at the local file"
        if (FONTS / name).exists():
            assert (FONTS / name).stat().st_size < 100_000, name
    for name, licence in LICENCES.items():
        assert (FONTS / name).stat().st_size < 100_000, name
        text = licence.read_text(encoding="utf-8")
        assert any(mark in text for mark in FREE_FONT_MARKS), name
        assert f"/assets/fonts/{name}" in css, "@font-face must point at the shipped file"
    assert "fonts.googleapis" not in css


def test_the_institution_is_named_only_in_the_partner_band_and_case_study(pages):
    home = pages[""]
    logos = [a for a in home.inside("partners", "img") if a.get("src", "").startswith("/assets/partners/")]
    assert [a["alt"] for a in logos] == ["Texas Tech University Honors College"]
    for path, page in pages.items():
        outside = " ".join(page.outside_named)
        assert not INSTITUTIONS.search(outside), (path, INSTITUTIONS.search(outside).group(0))
        # alt text and other attributes are read out too, not only the text
        allowed = [a for name in NAMING_SECTIONS for a in page.inside(name)]
        for tag, attrs in page.elements:
            if any(attrs is a for a in allowed):
                continue
            for key in ("alt", "title", "aria-label", "content"):
                assert not INSTITUTIONS.search(attrs.get(key, "")), (path, tag, key, attrs[key])
    # and it appears as a confirmed partner entry, not just in a sentence
    assert [a for a in home.inside("partners", "li") if "partner" in a.get("class", "").split()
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
        logos = [a for a in page.inside("partners", "img") if a.get("src", "").startswith("/assets/partners/")]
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


WHY_ITEMS = [
    ("Pronunciation, not guesswork", "Based on how graduates say their own names."),
    ("Flexible recording", "Before the ceremony or during check-in."),
    ("No app downloads", "Everything works directly from a phone."),
    ("Personalized announcements", "Names, majors and colleges."),
    ("A simpler stage experience", "Scan the card and play the announcement."),
    ("Every graduate accounted for", "A human fallback when recordings are unavailable."),
]


def _why_html():
    found = _build_why().SECTION.findall(read("index.html"))
    assert len(found) == 1, f"expected one <section id=\"why\">, found {len(found)}"
    return found[0]


def test_the_why_section_is_exactly_what_its_data_file_produces():
    assert _why_html() == _build_why().render(), "run: python3 scripts/build_why.py"


def test_the_why_data_holds_the_six_items_in_order():
    why = json.loads((ROOT / "content" / "why-ceremoni.json").read_text(encoding="utf-8"))
    assert why["heading"] == "Built for real ceremonies."
    assert why["intro"] == "Designed around how graduation ceremonies actually work."
    assert why["items"] == [{"title": title, "text": body} for title, body in WHY_ITEMS]


def test_the_why_section_is_a_numbered_index_of_six():
    section = Element.tree(_why_html()).children[0]
    assert (section.tag, section.own) == ("section", {"id": "why", "class": "why"})
    [grid] = section.children
    assert (grid.tag, grid.classes) == ("div", ["wrap", "why__grid"])
    intro, index = grid.children
    assert (intro.tag, intro.classes) == ("div", ["why__intro"])
    assert [(c.tag, c.classes, c.words()) for c in intro.children] == [
        ("h2", ["h-section"], "Built for real ceremonies."),
        ("p", ["why__lede"], "Designed around how graduation ceremonies actually work."),
    ]
    assert (index.tag, index.classes) == ("ol", ["index"])
    assert len(index.children) == 6
    for number, (item, (title, body)) in enumerate(zip(index.children, WHY_ITEMS), start=1):
        assert (item.tag, item.classes) == ("li", ["index__item"])
        assert [(c.tag, c.classes, c.words()) for c in item.children] == [
            ("span", ["index__num"], f"{number:02d}"),
            ("h3", ["index__title"], title),
            ("p", ["index__text"], body),
        ]
        assert item.children[0].own.get("aria-hidden") == "true", "the list already carries the order"
    assert not section.find("svg") and not section.find("img") and not section.find("a")


def test_the_why_section_sells_the_value_and_not_the_implementation():
    text = " ".join(Page(_why_html()).visible).lower()
    for word in ("double major", "reader", "batch", "phonetic", "ipa", "openai", "azure", "microsoft", "sql", "queue"):
        assert word not in text, f"implementation detail in the Why section: {word}"
    # recording is offered before the ceremony as well as at check-in, never only at check-in
    assert "before the ceremony or during check-in" in text
    # no absolute claim about accuracy
    assert not re.search(r"\b(accurate|accurately|perfect|guarantee)", text)


def test_the_nav_still_says_why_ceremoni_and_reaches_the_section(pages):
    home = pages[""]
    nav = [(a, t) for a, t in home.links if a.get("href") == "/#why"]
    assert nav and all(t == "Why Ceremoni" for _, t in nav)
    assert len([1 for t, a in home.elements if a.get("id") == "why"]) == 1
