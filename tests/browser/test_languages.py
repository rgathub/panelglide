"""The app in other languages, and adding one."""
import json
import re

import pytest
from screen import expect, row, sign_in, soon

from panelglide.web import STATIC

pytestmark = pytest.mark.browser
ENGLISH = json.loads((STATIC.parents[2] / "web/src/tongues/en.json").read_text("utf-8"))
FILE = {"name": "panelglide-nl.json", "mimeType": "application/json"}


def long_texts():
    """Every text marked, and every word as much longer as in some languages."""
    return {key: "[" + re.sub(r"(?<![{/<\w])[A-Za-z]+(?![}>\w])", lambda m: m[0] + "~" * (1 + len(m[0]) // 4), text) + "]" for key, text in ENGLISH.items()}


def put(page, server, code, texts):
    assert page.request.put(f"{server.url}/api/tongues/{code}", data=texts, headers={"Origin": server.url}).ok


def speak(page, server, code):
    """The app in this language, chosen on the Reading page."""
    page.goto(server.url + "/#/settings/reading")
    page.reload()
    with page.expect_event("load"):      # it loads again, and would stop a page that is opened meanwhile
        page.get_by_label(re.compile("Language of the app")).select_option(code)
    expect(page.locator("html")).to_have_attribute("lang", code or "en")


def test_a_language_is_added_in_settings_and_goes_with_the_account(page, server, browser):
    page.goto(server.url + "/#/settings/reading")
    page.get_by_role("link", name="Add a language").click()
    page.get_by_role("combobox", name="Language", exact=True).select_option("nl")
    with page.expect_download() as got:
        page.get_by_role("button", name="Download the texts").click()
    assert got.value.suggested_filename == "panelglide-nl.json"
    texts = json.loads(open(got.value.path(), encoding="utf-8").read())
    assert texts["Home"] == "" and "{{count}} comics_one" in texts
    texts |= {"Home": "Thuis", "Library": "Bibliotheek", "{{count}} comics_one": "{{count}} strip", "{{count}} comics_other": "{{count}} strips",
              "Delete {{name}}": "Verwijder"}
    file = page.get_by_label("File with the translation")
    file.set_input_files({**FILE, "buffer": json.dumps(texts).encode()})
    expect(page.get_by_text("4 texts are translated.")).to_be_visible()
    expect(page.locator(".problem")).to_contain_text("Delete {{name}}")
    file.set_input_files({**FILE, "buffer": b"no texts"})
    expect(page.get_by_role("alert")).to_contain_text("This is not a language file")

    page.goto(server.url + "/#/settings/reading")
    page.get_by_label("Language of the app").select_option("nl")
    expect(page.locator("html")).to_have_attribute("lang", "nl")
    expect(page.get_by_role("link", name="Thuis").first).to_be_visible()
    page.goto(server.url + "/#/library")
    expect(page.get_by_role("heading", name="5 strips")).to_be_visible()

    # A change to the language that is shown loads the app again, and what was wrong with the file is still there to read
    page.goto(server.url + "/#/settings/languages")
    page.get_by_role("combobox").last.select_option("nl")
    page.locator("input[type=file]").set_input_files({**FILE, "buffer": json.dumps(texts | {"Home": "Huis"}).encode()})
    expect(page.get_by_role("link", name="Huis").first).to_be_visible()
    page.wait_for_timeout(500)
    expect(page.get_by_text("4 texts are translated.")).to_be_visible()
    expect(page.locator(".problem")).to_contain_text("Delete {{name}}")
    page.goto(server.url + "/#/settings/reading")
    expect(page.locator("input[type=file]")).to_have_count(0)       # left that page, and not only on the way
    page.goto(server.url + "/#/settings/languages")
    expect(page.locator(".problem")).to_have_count(0)
    page.locator("input[type=file]").wait_for(state="attached")
    put(page, server, "nl", {key: texts[key] for key in ("Home", "Library", "{{count}} comics_one", "{{count}} comics_other")})
    page.reload()

    # Another device gets it when the person signs in there
    other = browser.new_context().new_page()
    other.goto(server.url)
    sign_in(other)
    expect(other.get_by_role("link", name="Thuis").first).to_be_visible()
    other.context.close()

    page.goto(server.url + "/#/settings/languages")
    page.get_by_role("button", name="Remove Nederlands").click()
    page.get_by_role("button", name="Remove this language").click()
    expect(page.get_by_role("link", name="Home").first).to_be_visible()
    expect(page.locator("html")).to_have_attribute("lang", "en")


def test_a_change_to_a_language_of_the_app_keeps_only_what_is_different(page, server):
    """Else better translations of a later version would never be seen."""
    german = json.loads((STATIC.parents[2] / "web/src/tongues/de.json").read_text("utf-8"))
    page.goto(server.url + "/#/settings/languages")
    page.get_by_role("combobox", name="Language", exact=True).select_option("de")
    file = page.get_by_label("File with the translation")
    file.set_input_files({**FILE, "buffer": json.dumps(german | {"Home": "Zuhause"}).encode()})
    expect(page.get_by_role("heading", name="Added here")).to_be_visible()
    assert page.request.get(server.url + "/api/tongues/de").json() == {"Home": "Zuhause"}
    file.set_input_files({**FILE, "buffer": json.dumps(german).encode()})
    expect(page.get_by_role("heading", name="Added here")).to_have_count(0)
    expect(page.get_by_text("texts are translated.")).to_be_visible()


def test_the_browsers_language_is_used_until_one_is_chosen(browser, page, server):
    put(page, server, "nl", {"Home": "Thuis"})
    context = browser.new_context(locale="nl-BE")
    dutch = context.new_page()
    dutch.goto(server.url)
    sign_in(dutch)
    expect(dutch.get_by_role("link", name="Thuis").first).to_be_visible()
    context.close()


# What a page shows that did not go through the translation. `data` are the names in the library
LEFT = """(data) => {
  const dates = [...Array(12).keys()].flatMap((i) => ['long', 'short'].flatMap((month) => [new Date(2024, i, 1 + i).toLocaleDateString('nl', { month }), new Date(2024, 0, 1 + i).toLocaleDateString('nl', { weekday: month })]));
  const words = [...data, ...dates].sort((a, b) => b.length - a.length), seen = new Set();
  const ours = (text) => {
    let s = text ?? '';
    for (let was; was !== s;) { was = s; s = s.replace(/\\[[^\\[\\]]*\\]/g, ' '); }
    for (const word of words) s = s.replaceAll(word, ' ');
    return /[a-z]{2}/i.test(s.replace(/\\b([KMG]B|v?[0-9.]+\\w*)\\b/g, ' ')) && s.replace(/\\s+/g, ' ').trim().slice(0, 90);
  };
  const add = (left) => { if (left) seen.add(left); }, blocks = new Set(), walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = walker.nextNode());) {
    let e = n.parentElement;
    if (!n.data.trim() || !e || e.closest('script,style,[lang]:not(html)') || !e.checkVisibility()) continue;
    while (e.parentElement && getComputedStyle(e).display === 'inline') e = e.parentElement;
    blocks.add(e);
  }
  // Without the text of blocks inside, which are looked at by themselves
  for (const e of blocks) { const text = (n) => n.nodeType === 3 ? n.data : n.nodeType !== 1 || blocks.has(n) || n.matches('[lang],script,style') ? ' ' : [...n.childNodes].map(text).join(''); add(ours([...e.childNodes].map(text).join(''))); }
  for (const e of document.querySelectorAll('[aria-label],[title],[placeholder],[alt]')) for (const a of ['aria-label', 'title', 'placeholder', 'alt'])
    if (e.checkVisibility() && ours(e.getAttribute(a))) seen.add(a + ': ' + ours(e.getAttribute(a)));
  return [...seen];
}"""
WIDE = """() => { const w = document.documentElement.clientWidth;
  return document.documentElement.scrollWidth <= w + 1 ? [] : [...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > w + 1 && e.checkVisibility()).slice(-4).map((e) => e.tagName + '.' + e.className + ' ' + e.textContent.slice(0, 40)); }"""
DATA = ["West", "East", "Plain", "Waiting", "Far", "Kravić", "Press", "Manga", "Comics", "comics", "manga", "uploads", "Uploads", "admin", "PanelGlide", "Author",
        "Chrome", "Windows", "Linux", "Google Books", "Comic Vine", "Metron", "Wikipedia", "Open Library", "KOReader", "OPDS", "http", "PANELGLIDE_", "story.", "Zoë"]


def screens(server):
    one = row(server, "West 1")["id"]
    return ["", "library", "series", "collections", "authors", "authors/" + "Zoë Kravić", "bookmarks", "stats", "stats/history", "stats/year", "more", f"comic/{one}", f"edit/{one}", "upload",
            *(f"settings/{s}" for s in ("", "reading", "account", "libraries", "panels", "match", "lookup", "users", "tags", "languages", "names", "checkup", "trash"))]


@pytest.mark.parametrize("size", [(1440, 860), (390, 800)], ids=["computer", "phone"])
def test_every_screen_is_translated_and_has_room(page, server, size):
    put(page, server, "nl", long_texts())
    speak(page, server, "nl")
    page.set_viewport_size({"width": size[0], "height": size[1]})
    left, wide = {}, {}
    for screen in screens(server):
        page.goto(f"{server.url}/#/{screen}")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(150)
        if found := page.evaluate(LEFT, DATA):
            left[screen] = found
        if found := page.evaluate(WIDE):
            wide[screen] = found
    page.goto(f"{server.url}/#/read/{row(server, 'West 1')['id']}")
    expect(page.locator(".reader")).to_be_focused()
    if found := page.evaluate(LEFT, DATA):
        left["reader"] = found
    assert not left and not wide, json.dumps([left, wide], ensure_ascii=False, indent=1)


def test_every_language_to_choose_has_a_name(page, server):
    """Chrome has none for some of them, and would show only the code."""
    page.goto(server.url + "/#/settings/languages")
    choice = page.get_by_role("combobox", name="Language", exact=True)
    expect(choice.get_by_role("option", name="Tibetan")).to_have_count(1)
    assert soon(lambda: choice.evaluate("box => [...box.options].filter(o => o.value === o.text).map(o => o.value)") == [])

    put(page, server, "bo", {"Home": "Khyim"})
    page.reload()
    expect(page.get_by_role("button", name="Remove Tibetan")).to_be_visible()
