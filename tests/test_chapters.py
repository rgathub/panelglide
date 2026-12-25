import re
import time

import pytest
from epubs import book, epub, jpeg

from panelglide.archive import ArchiveError
from panelglide.chapters import _Nav, chapter, contents, picture, sheet
from panelglide.epub import text_of
from panelglide.xmls import parsed


def cleaned(tmp_path, body, files=None, **more):
    return chapter(epub(tmp_path / "a.epub", {"c0.xhtml": body, "sub/c1.xhtml": "<p id='x'>Two</p>"}, files, **more), 0, "/p?name=")


def bare(html):
    return re.sub(r' data-p="\d+"', "", html)


def test_what_stays(tmp_path):
    html = cleaned(tmp_path, "<h1>One</h1><p>A <em>word</em> &amp; <b>more</b><br/>x</p><ul><li>a</li></ul><table><tr><td colspan='2'>t</td></tr></table>")
    assert bare(html) == '<h1>One</h1><p>A <em>word</em> &amp; <b>more</b><br>x</p><ul><li>a</li></ul><table><tr><td colspan="2">t</td></tr></table>'


@pytest.mark.parametrize("body", [
    "<script>alert(1)</script>", "<script src='x'/>", "<p onclick='alert(1)'>x</p>", "<img src='x' onerror='alert(1)'/>", "<a href='javascript:alert(1)'>x</a>",
    "<a href='JAVA&#10;SCRIPT:alert(1)'>x</a>", "<a href='//evil.test/'>x</a>", "<a href='https://evil.test/'>x</a>", "<img src='https://evil.test/a.jpg'/>",
    "<img src='//evil.test/a.jpg'/>", "<img src='data:image/svg+xml,alert'/>", "<iframe src='https://evil.test'>alert</iframe>", "<object data='x'>alert</object>",
    "<svg onload='alert(1)'><script>alert(1)</script></svg>", "<style>p{background:url(https://evil.test)}</style>", "<p style='background:url(https://evil.test)'>x</p>",
    "<form action='https://evil.test'><input name='alert'/></form>", "<math><mtext><style><img src=x onerror=alert(1)></style></mtext></math>",
    "<noscript><p title='</noscript><img src=x onerror=alert(1)>'></p></noscript>", "<link rel='stylesheet' href='https://evil.test'/>", "<base href='https://evil.test'/>",
    "<meta http-equiv='refresh' content='0;url=https://evil.test'/>", "<!--><img src=x onerror=alert(1)>-->", "<a href='#' target='_blank' ping='https://evil.test'>x</a>",
    "<p id='\"><img src=x onerror=alert(1)>'>x</p>", "<template><img src=x onerror=alert(1)></template>", "<textarea><img src=x onerror=alert(1)></textarea>"])
def test_nothing_harmful_gets_through(tmp_path, body):
    html = cleaned(tmp_path, body)
    tags = []
    for piece in html.split("<")[1:]:       # nothing but plain elements with quoted attributes
        inside, closed, _ = piece.partition(">")
        name, _, attributes = inside.removeprefix("/").partition(" ")
        assert closed and name.isalnum() and re.fullmatch(r'(?:[a-z-]+="[^"]*"(?: |$))*', attributes), piece
        tags.append((name, attributes))
    names = {name for _, attributes in tags for name in re.findall(r'([a-z-]+)="', attributes)}
    assert names <= {"id", "class", "data-p", "href", "data-chapter", "data-to", "src", "alt"}
    assert not {name for name, _ in tags} & {"script", "style", "iframe", "object", "svg", "math", "form", "input", "link", "base", "meta", "template", "noscript", "textarea"}
    values = " ".join(v for _, attributes in tags for name, v in re.findall(r'([a-z-]+)="([^"]*)"', attributes) if name not in ("id",))
    assert "evil" not in values and "alert" not in values and "script" not in values.lower()


def test_what_was_not_closed_is(tmp_path):
    assert bare(cleaned(tmp_path, "<div><p>One <i>two</div></i>")) == "<div><p>One <i>two</i></p></div>"
    assert cleaned(tmp_path, "<div>" * 5000 + "deep").count("<div") == 100


def test_blocks_are_numbered_in_order(tmp_path):
    html = cleaned(tmp_path, "<div><p>a</p><p>b <span>c</span></p></div><h2>d</h2>")
    assert re.findall(r'<(\w+) data-p="(\d+)"', html) == [("div", "0"), ("p", "1"), ("p", "2"), ("h2", "3")]


def test_pictures_and_links_inside_the_book(tmp_path):
    html = cleaned(tmp_path, '<p><img src="a%20b.jpg" alt="A &quot;b&quot;"/><img src="gone.jpg"/></p><svg><image xlink:href="a b.jpg"/></svg>'
                             '<a href="sub/c1.xhtml#x">note</a><a href="#here">here</a><a id="here"/><a href="nothing.xhtml">none</a>', {"a b.jpg": jpeg()})
    assert html.count('src="/p?name=OEBPS%2Fa%20b.jpg"') == 2 and 'alt="A &quot;b&quot;"' in html and "gone" not in html
    assert '<a href="#" data-chapter="1" data-to="x">note</a>' in html and '<a href="#" data-chapter="0" data-to="here">here</a>' in html
    assert '<a id="b-here"></a>' in html and "<a>none</a>" in html


def test_the_look_that_is_in_the_style_sheet(tmp_path):
    css = "/* .no {font-style: italic} */ .calibre5 { font-style: italic; color: red }\np.mid, .x > p { text-align: center } @media print { .strong { font-weight: 700 } }"
    html = cleaned(tmp_path, '<p class="mid">m <span class="calibre5 other">i</span> <span class="strong">s</span> <span class="no" style="font-weight: bold">b</span></p>', {"s.css": css})
    assert bare(html) == '<p class="b-c">m <span class="b-i">i</span> <span class="b-b">s</span> <span class="b-b">b</span></p>'


def test_other_encodings(tmp_path):
    path = book(tmp_path / "a.epub", 1)
    import zipfile
    from epubs import page
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    text = page("<p>Café “x”</p>").replace('version="1.0"', 'version="1.0" encoding="windows-1252"', 1)
    for data in (text.encode("cp1252"), page("<p>Café “x”</p>").encode("utf-16"), page("<p>Café “x”</p>").encode("utf-8-sig")):
        files["OEBPS/c0.xhtml"] = data
        with zipfile.ZipFile(path, "w") as z:
            for name, content in files.items():
                z.writestr(name, content)
        assert "Café “x”" in chapter(path, 0, "")


NCX = """<?xml version="1.0"?><!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap><navPoint><navLabel><text>Part one</text></navLabel><content src="c0.xhtml"/>
<navPoint><navLabel><text>A  chapter</text></navLabel><content src="c1.xhtml#x"/></navPoint></navPoint>
<navPoint><navLabel><text>Gone</text></navLabel><content src="none.xhtml"/></navPoint></navMap></ncx>"""


def test_the_contents(tmp_path):
    text = {"c0.xhtml": "<p>a</p>", "c1.xhtml": "<p>b</p>"}
    found = contents(epub(tmp_path / "a.epub", text, {"toc.ncx": NCX}))
    assert found["contents"] == [{"title": "Part one", "chapter": 0, "to": "", "depth": 0}, {"title": "A chapter", "chapter": 1, "to": "x", "depth": 1}]
    assert len(found["sizes"]) == 2
    nav = '<nav epub:type="toc"><ol><li><a href="c0.xhtml">First <i>one</i></a><ol><li><a href="c1.xhtml#y">Under</a></li></ol></li></ol></nav><nav epub:type="landmarks"><ol><li><a href="c0.xhtml">No</a></li></ol></nav>'
    found = contents(epub(tmp_path / "b.epub", text, {"nav.xhtml": nav}, manifest='<item id="n" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>'))
    assert [(e["title"], e["chapter"], e["to"], e["depth"]) for e in found["contents"]] == [("First one", 0, "", 0), ("Under", 1, "y", 1)]
    assert [e["title"] for e in contents(book(tmp_path / "c.epub", 2))["contents"]] == ["Part 1", "Part 2"]


def test_only_pictures_can_be_asked_for(tmp_path):
    path = epub(tmp_path / "a.epub", {"c.xhtml": "<p>a</p>"}, {"a.jpg": jpeg()})
    assert picture(path, "OEBPS/a.jpg")[1] == "image/jpeg"
    for name in ("OEBPS/c.xhtml", "OEBPS/content.opf", "../a.jpg", "gone.jpg"):
        with pytest.raises(IndexError):
            picture(path, name)
    with pytest.raises(IndexError):
        chapter(path, 1, "")


@pytest.mark.parametrize("css", ["x" * 1_000_000, "/*" * 500_000, "{" * 1_000_000, ".a{" + "text-decoration:" * 60_000 + "}", ".a{font-style" + " " * 900_000 + "}"])
def test_a_hostile_stylesheet_does_not_hold_the_server_up(css):
    started = time.perf_counter()
    sheet(css)
    assert time.perf_counter() - started < 2


def test_the_simple_rules_of_a_stylesheet():
    assert sheet("/* .no{font-style:italic} */ .a, p.b { FONT-STYLE: italic; color: red } @media all { .c{font-weight:700} } .d em{font-style:italic} .e{text-decoration: overline underline}") \
        == {"a": {"i"}, "b": {"i"}, "c": {"b"}, "e": {"u"}}


@pytest.mark.parametrize("piece", ["<", "<a ", "<!--", "</", "<![CDATA[", "<!x ", "<?", '<p a="', "<p a=", "</p <p ", "<form></p>", "<div>", "<p a='>"])
@pytest.mark.parametrize("end", ["", ">", "-->"])
def test_hostile_markup_does_not_hold_the_server_up(tmp_path, piece, end):
    path = epub(tmp_path / "a.epub", {"a.xhtml": '<?xml version="1.0"?><p>Text</p>' + piece * (100_000 // len(piece)) + end})
    started = time.perf_counter()
    assert "Text" in chapter(path, 0, "/")
    assert time.perf_counter() - started < 2


def test_a_stray_bracket_is_text_and_comments_are_gone(tmp_path):
    path = epub(tmp_path / "a.epub", {"a.xhtml": "<p>1 < 2 <b>and</b> <!-- <i>no</i> -->3</p>"})
    assert chapter(path, 0, "/").strip() == '<p data-p="0">1 &lt; 2 <b>and</b> 3</p>'


def test_defaults_in_a_doctype_are_refused():
    """Every element gets its own copy of them, so a small file fills the memory."""
    bomb = b'<!DOCTYPE a [<!ELEMENT a ANY><!ATTLIST e x CDATA "' + b"y" * 1000 + b'">]><a><e/><e/></a>'
    with pytest.raises(ValueError):
        parsed(bomb, doctype=True)
    assert parsed(b'<!DOCTYPE a PUBLIC "x" "y"><a/>', doctype=True).tag == "a"


def test_many_pictures_with_a_long_name_stay_small(tmp_path):
    folder = "d" * 30_000
    path = epub(tmp_path / "a.epub", {f"{folder}/a.xhtml": "Text" + '<img src="a.jpg"/>' * 2000}, {f"{folder}/a.jpg": jpeg()})
    with pytest.raises((ArchiveError, IndexError)):
        chapter(path, 0, "/")
    path = epub(tmp_path / "b.epub", {"a.xhtml": "Text" + '<img src="a.jpg"/>' * 30_000}, {"a.jpg": jpeg()})
    assert chapter(path, 0, "/").count("<img") == 10_000


@pytest.mark.parametrize("name", ["punycode", "unicode_escape", "idna", "utf-7", "nothing"])
def test_only_encodings_of_text_are_used(name):
    started = time.perf_counter()
    assert text_of(f'<?xml version="1.0" encoding="{name}"?>'.encode() + b"-a" * 200_000).endswith("-a")
    assert time.perf_counter() - started < 1
    assert text_of('<?xml version="1.0" encoding="windows-1251"?>да'.encode("cp1251")).endswith("да")
    assert text_of('<?xml version="1.0" encoding="Shift_JIS"?>猫'.encode("shift_jis")).endswith("猫")


@pytest.mark.parametrize("piece", ['<a b=">"', "<a b='>'", '<a b=">" ', "<a '"])
def test_a_quoted_bracket_closes_nothing(tmp_path, piece):
    path = epub(tmp_path / "a.epub", {"a.xhtml": '<?xml version="1.0"?><p title="a > b">Text</p>' + piece * 20_000})
    started = time.perf_counter()
    assert "<p" in chapter(path, 0, "/")
    assert time.perf_counter() - started < 2


def test_a_place_on_what_is_left_out_stays(tmp_path):
    whole = '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>x</title></head><body id="ch1"><p>a</p></body></html>'
    html = cleaned(tmp_path, f'<?xml version="1.0"?>{whole}')
    assert bare(html).replace("\n", "") == '<span id="b-ch1"></span><p>a</p>'
    html = cleaned(tmp_path, whole.replace("<p>a</p>", '<p><a href="https://example.org"><svg id="s"></svg>Go</a></p>'))
    assert html.count("<a") == 1 and 'id="b-s"' in html      # a link in a link would end the outer one


def test_a_hostile_list_of_contents_does_not_hold_the_server_up():
    nav = _Nav()
    nav.feed("<nav><ol><li><a href='a.xhtml'>")
    started = time.perf_counter()
    for _ in range(40_000):     # as with a tag after each few letters
        nav.handle_data("x" * 100)
    nav.feed("</a></li></ol></nav>")
    assert len(nav.found[0][1]) == 4_000_000 and time.perf_counter() - started < 2
