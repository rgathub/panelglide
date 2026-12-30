"""What the browser tests do on the screen, and the comics they do it with."""
import hashlib
import io
import json
import re
import time
import zipfile

from epubs import NCX, epub, jpeg
from PIL import Image, ImageDraw

from panelglide.detect import Detection
from panelglide.order import Box

try:
    from playwright import sync_api
    expect = sync_api.expect
except ImportError:         # conftest.py leaves the browser tests out then
    sync_api = expect = None


def novel(path):
    text = {
        "c0.xhtml": "<h1>The start</h1>" + "".join(f"<p>First {n}: " + "some words to read here " * 12 + "</p>" for n in range(30)),
        "c1.xhtml": "<h1 id='x'>The middle</h1><p>Look at the note<a href='c2.xhtml#n1'><sup>1</sup></a>.</p><p><img src='p.jpg' alt='A house'/></p>"
                    + "".join(f"<p>Second {n}: " + "other words to read here " * 12 + "</p>" for n in range(20)),
        "c2.xhtml": "<h1>Notes</h1>" + "".join(f"<p>Filler {n} " + "for the notes " * 20 + "</p>" for n in range(15)) + "<p id='n1'>This is the note.</p>"}
    return epub(path, text, {"toc.ncx": NCX, "p.jpg": jpeg("green", (600, 400))}, metadata="<dc:title>A novel</dc:title><dc:creator>Some One</dc:creator>")


def opened(page, books, address=""):
    page.goto(f"{books.url}/#/read/{books.key}{address}")
    expect(page.locator(".text h1")).to_be_visible()


def seen(page):
    """The paragraphs that begin on the screen."""
    return page.evaluate("""() => { const s = document.querySelector('.sheet').getBoundingClientRect();
      return [...document.querySelectorAll('.text [data-p]')].filter((e) => { const r = e.getClientRects()[0]; return r && r.left >= s.left - 2 && r.left < s.right && r.top >= s.top - 2 && r.top < s.bottom; }).map((e) => e.textContent.slice(0, 12)); }""")


def place(books):
    row = next(r for r in books.store.library(ADMIN) if r["id"] == books.key)
    return None if row["page"] is None else (row["page"], row["panel"])


def quiet(page, status):
    """Once all covers were asked for: those of what is no comic, or has no file, cannot come."""
    page.wait_for_load_state("networkidle")
    page.goto("about:blank")
    page.problems[:] = [p for p in page.problems if status not in p]


SELECT = """(words) => { const all = document.createTreeWalker(document.querySelector('.text'), NodeFilter.SHOW_TEXT);
  for (let n = all.nextNode(); n; n = all.nextNode()) { const i = n.data.indexOf(words); if (i < 0) continue;
    const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + words.length); getSelection().removeAllRanges(); getSelection().addRange(r); return; } }"""


def shelf(page, name="Recently added"):
    return page.get_by_role("region", name=name)


def cover(where, title):
    return where.locator(".holder").filter(has=where.page.get_by_role("link", name=title)).first


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def menu(page):
    return page.get_by_role("dialog", name="More for")


def point(on):
    """Points at a cover once it stands still. When it moves away from under the pointer, its buttons go too."""
    boxes = []

    def still():
        boxes.append(on.bounding_box())
        return boxes[-1] and len(boxes) > 3 and all(b == boxes[-1] for b in boxes[-4:])
    wait_until(still)
    on.hover()


def more(page, title, where=None):
    point(cover(where or shelf(page), title))
    button(page, f"More for {title}").first.click()
    expect(menu(page)).to_be_visible()


SAVE = re.compile(r"^(Save and close|Save \d+ comics?)$")      # and leave


def details(server, title):
    return server.store.details(row(server, title)["id"])[0]


def box(page, name):
    return page.locator(f'input[aria-label="{name}"]')


def open_form(page, server, title):
    key = row(server, title)["id"]
    page.goto(f"{server.url}/#/comic/{key}")
    page.get_by_role("link", name="Edit details").click()
    expect(box(page, "Title")).to_be_visible()      # its details are there
    return key


def window(page):
    return page.get_by_role("dialog", name="Edit details")


def read_first(page, server, title="West 1"):
    comic = row(server, title)["id"]
    page.goto(f"{server.url}/#/read/{comic}")
    expect(page.get_by_role("region", name=title).get_by_text("Page 1 of 3, panel 1 of 4").first).to_be_attached()
    listening(page)
    return comic


def keep(page, server, title="West 1"):
    comic = row(server, title)["id"]
    page.goto(f"{server.url}/#/comic/{comic}")
    page.get_by_role("button", name="Keep on this device").click()
    expect(page.get_by_role("button", name="Remove from this device")).to_be_visible(timeout=20_000)
    return comic


W, H = 900, 1200
QUARTERS = [(0, 0), (.5, 0), (0, .5), (.5, .5)]
COLOURS = [(200, 40, 40), (40, 160, 40), (40, 80, 200), (200, 180, 40)]   # top left, top right, bottom left, bottom right
RED, GREEN, BLUE, YELLOW = COLOURS
OPF = """<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>{title}</dc:title><dc:creator>Zoë Kravić</dc:creator><dc:subject>{tag}</dc:subject><dc:publisher>Press</dc:publisher>
<dc:description>&lt;p&gt;A &lt;img src=x onerror=alert(1)&gt; story.&lt;/p&gt;</dc:description>
<meta name="calibre:series" content="{series}"/><meta name="calibre:series_index" content="{number}"/></metadata></package>"""
ADMIN = {"id": "admin"}
BESIDE = {"x": 20, "y": 110}      # on a cover, but not on its button to read


def add_comic(root, title, pages=3, series=None, number=1, tag="Comics"):
    folder = root / "Author" / title
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / f"{title}.cbz", "w") as z:
        for i in range(pages):
            im = Image.new("RGB", (W, H), "white")
            draw = ImageDraw.Draw(im)
            for (x, y), colour in zip(QUARTERS, COLOURS):
                draw.rectangle((x * W + 20, y * H + 20, (x + .5) * W - 20, (y + .5) * H - 20), fill=colour)
            draw.rectangle((0, 0, 8, 8), fill=(i, len(title), 0))     # so that no two files are alike
            out = io.BytesIO()
            im.save(out, "PNG")
            z.writestr(f"{i}.png", out.getvalue())
    if series:
        (folder / "metadata.opf").write_text(OPF.format(title=title, series=series, number=number, tag=tag), "utf-8")
        Image.new("RGB", (400, 600), COLOURS[number % 4]).save(folder / "cover.jpg")


class Detector:
    name = "pair-1"
    device = "cpu"

    def detect(self, rgb):
        return Detection([Box(x, y, .5, .5) for x, y in QUARTERS], .9, "panels")


def sums(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def let_in(context, server):
    """Signs the admin in without the form. Once for each server, as signing in changes it."""
    if server.cookies:
        context.add_cookies(server.cookies)
        return
    changed = server.app.changed
    assert context.request.post(server.url + "/api/login", data={"name": "admin", "password": "secret"}).ok
    server.cookies, server.app.changed = context.cookies(), changed
    now = server.state()[0]        # only these are new: the session, which a test can end, and that somebody signed in
    server.before[0].update({table: now[table] for table in ("sessions", "activity", "sqlite_sequence") if table in now})


def sign_in(page, password="secret", name="admin"):
    form = page.get_by_role("dialog", name="Sign in")
    form.get_by_label("Name").fill(name)
    form.get_by_label("Password").fill(password)
    form.get_by_role("button", name="Sign in").click()


def row(server, title):
    with server.store.db() as db:
        return db.execute("SELECT c.id, c.direction, p.* FROM comics c LEFT JOIN progress p ON p.comic_id=c.id "
                          "WHERE title=?", (title,)).fetchone()


def wait_until(check, seconds=5):
    end = time.time() + seconds
    while not check():
        assert time.time() < end, "timed out"
        time.sleep(.05)


def soon(check, seconds=5):
    """Whether this becomes true. What an action changes may show a moment later: never look at it only once."""
    end = time.time() + seconds
    while True:
        try:
            if check():
                return True
            wrong = None
        except (IndexError, TypeError, sync_api.Error) as e:        # what it looks at is not there yet
            wrong = e
        if time.time() > end:
            if wrong:
                raise wrong
            return False
        time.sleep(.05)


def answered(page, seconds=10):
    """Waits until the app has all it asked for, before a test changes something behind its back. An answer from before that,
    still on its way, would do for the next screen too."""
    end, still = time.time() + seconds, 0
    while still < 3:
        page.wait_for_timeout(20)       # which also hears of what was asked and answered
        still = 0 if page.asked else still + 1
        assert time.time() < end, f"no answer: {[r.url for r in page.asked]}"


def read(page, server, title):
    page.goto(f"{server.url}/#/read/{row(server, title)['id']}")
    expect(page.get_by_label("Page", exact=True)).to_be_attached()
    expect(page.locator(".message")).to_have_count(0)
    listening(page)


def again_with(page, **settings):
    """Loads the app again with these settings on the device, and without those that are None. They get there as it loads: what the app saves before
    that, such as once it has heard who is signed in, would write over them."""
    page.evaluate("(s) => sessionStorage.setItem('again-with', JSON.stringify(s))", settings)
    page.add_init_script("""if (location.origin !== 'null' && sessionStorage['again-with']) {
        const all = { ...JSON.parse(localStorage.panelglide ?? '{}'), ...JSON.parse(sessionStorage['again-with']) };
        for (const name in all) if (all[name] === null) delete all[name];
        localStorage.panelglide = JSON.stringify(all);
        sessionStorage.removeItem('again-with'); }""")
    page.reload()


def listening(page):
    """The reader takes the focus when it opens. A key that is pressed before that is lost."""
    expect(page.locator(".reader")).to_be_focused()


def middle(page):
    """The colour in the middle of the screen: which panel is in view."""
    size = page.viewport_size
    shot = page.screenshot(clip={"x": size["width"] / 2 - 2, "y": size["height"] / 2 - 2, "width": 4, "height": 4})
    found = Image.open(io.BytesIO(shot)).convert("RGB").getpixel((2, 2))
    return min(COLOURS, key=lambda c: sum((a - b) ** 2 for a, b in zip(c, found)))


def where(page):
    return page.locator(".where").text_content()


def further(page, name):
    """A button in the ⋮ menu of the reader."""
    more, found = page.get_by_role("button", name="More", exact=True), page.get_by_role("button", name=name, exact=True)
    if more.get_attribute("aria-expanded") != "true":
        more.click()
    return found


def fixer(page, name="Fix panels"):
    """The button at the top right of the reader."""
    return page.locator(".controls.upper").get_by_role("button", name=name, exact=True)


def tap(page, across):
    page.mouse.click(page.viewport_size["width"] * across, page.viewport_size["height"] / 2)


def finish_reading(page):
    for _ in range(12):
        page.keyboard.press("ArrowRight")


def show(page, value):
    """Chooses in the menu of the library, as "label:Manga" for a tag of the files, or nothing for everything."""
    page.get_by_role("button", name=re.compile("^Show: ")).click()
    if value:
        kind = value.split(":")[0]
        row_of(page, f"own {json.loads(value[4:])[0]}" if kind == "own" else {"label": "tag"}.get(kind, kind)).click()
    row_of(page, value).click()


def row_of(page, key):
    """A row of the menu that is open."""
    return page.locator(f".drop-panel [data-key={json.dumps(key)}]")


def sort(page, by):
    page.get_by_role("button", name=re.compile("^Sort by: ")).click()
    row_of(page, by).click()


def chips(page):
    return page.get_by_role("list", name="Filters")


def edit(server, title, **values):
    assert server.store.edit(server.store.user("admin"), [row(server, title)["id"]], lambda i, now: values)


NEW = "a longer one"


def make_kid(server, *titles, **more):
    tag = server.store.save_tag("Kid")
    server.store.tag(tag, [row(server, t)["id"] for t in titles], True)
    return server.store.save_user(name="Kid", password=NEW, tags=[tag], **more)


def sign_out(page, server):
    page.goto(server.url + "/#/settings/account")
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("dialog", name="Sign in")).to_be_visible()


def cards(page):
    expect(page.locator("main .card > small").first).to_be_visible()      # covers on Home have no titles
    return page.locator("main .card > small:first-of-type").all_text_contents()


def once_free(change):
    """Moves or deletes a file. Windows refuses that while the server reads it, such as for a cover, so it tries for a while."""
    end = time.time() + 10
    while True:
        try:
            return change()
        except PermissionError:
            if time.time() > end:
                raise
            time.sleep(.05)


def shows(page, titles):
    """The list has just these, in this order, or will in a moment: it is drawn anew shortly after a click."""
    expect(page.locator("main .card > small:first-of-type")).to_have_text(titles)


def fact(page, name):
    """What a comic's page says beside this name."""
    return page.locator("dl dt", has_text=name).locator("xpath=following-sibling::dd[1]")
