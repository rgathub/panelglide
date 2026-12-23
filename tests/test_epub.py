import zipfile

import pytest
from epubs import book, comic, epub, jpeg

from panelglide.archive import ArchiveError, list_pages, read_page
from panelglide.epub import look

FONT = "http://www.idpf.org/2008/embedding"


def protection(algorithm, name="OEBPS/c0.xhtml"):
    return {"META-INF/encryption.xml": '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" xmlns:enc="http://www.w3.org/2001/04/xmlenc#">'
            f'<enc:EncryptedData><enc:EncryptionMethod Algorithm="{algorithm}"/><enc:CipherData><enc:CipherReference URI="{name}"/></enc:CipherData>'
            '</enc:EncryptedData></encryption>'}


def test_the_pages_of_a_comic_follow_the_book_not_the_names(tmp_path):
    path = comic(tmp_path / "a.epub", 3)
    assert list_pages(path) == ["OEBPS/p03.jpg", "OEBPS/p02.jpg", "OEBPS/p01.jpg"]
    assert read_page(path, "OEBPS/p03.jpg").startswith(b"\xff\xd8")


def test_one_document_can_have_many_pages_each_once(tmp_path):
    path = epub(tmp_path / "a.epub", {"text/all.xhtml": '<img src="../b.jpg"/><svg><image xlink:href="../a%20c.jpg"/></svg><img src="../b.jpg"/><img src="http://x.test/no.jpg"/>'
                                      '<img src="../../../out.jpg"/><img src="../gone.jpg"/>'}, {"b.jpg": jpeg(), "a c.jpg": jpeg()})
    assert list_pages(path) == ["OEBPS/b.jpg", "OEBPS/a c.jpg"]


def test_pictures_no_document_shows_are_pages_when_there_are_no_others(tmp_path):
    path = epub(tmp_path / "a.epub", {"c.xhtml": "<p>Nothing</p>"}, {"p10.jpg": jpeg(), "p2.jpg": jpeg()})
    assert list_pages(path) == ["OEBPS/p2.jpg", "OEBPS/p10.jpg"]


def test_a_comic_and_a_book_are_told_apart(tmp_path):
    assert look(comic(tmp_path / "comic.epub"))["kind"] == "comic"
    assert look(book(tmp_path / "book.epub"))["kind"] == "book"


def test_few_pictures_are_a_book(tmp_path):
    assert look(comic(tmp_path / "a.epub", 7))["kind"] == "book"
    assert look(comic(tmp_path / "b.epub", 8))["kind"] == "comic"


def test_large_pictures_with_text_beside_them_are_a_book(tmp_path):
    pictures = {f"p{n}.jpg": jpeg("noise") for n in range(10)}
    art = lambda letters: {f"d{n}.xhtml": f'<img src="p{n}.jpg"/><p>{"x" * letters}</p>' for n in range(10)}
    assert look(epub(tmp_path / "art.epub", art(200), pictures))["kind"] == "book"
    assert look(epub(tmp_path / "comic.epub", art(20), pictures))["kind"] == "comic"


def test_text_that_is_not_shown_does_not_count(tmp_path):
    pictures = {f"p{n}.jpg": jpeg("noise") for n in range(10)}
    hidden = {f"d{n}.xhtml": f'<style>{"a" * 300}</style><script>{"b" * 300}</script><img src="p{n}.jpg"/>' for n in range(10)}
    assert look(epub(tmp_path / "a.epub", hidden, pictures))["kind"] == "comic"


def test_a_protected_one_says_so_but_not_for_its_fonts(tmp_path):
    assert look(book(tmp_path / "a.epub", extra=protection("http://www.w3.org/2001/04/xmlenc#aes128-cbc")))["kind"] == "locked"
    assert look(book(tmp_path / "b.epub", extra=protection(FONT, "OEBPS/a.ttf")))["kind"] == "book"


def test_right_to_left_is_noticed(tmp_path):
    assert look(comic(tmp_path / "a.epub", rtl=True))["direction"] == "rtl"
    assert look(comic(tmp_path / "b.epub"))["direction"] == "ltr"


@pytest.mark.parametrize("break_it", ["container", "opf", "bomb", "cut"])
def test_a_broken_one_is_an_error_not_a_crash(tmp_path, break_it):
    path = book(tmp_path / "a.epub")
    if break_it == "cut":
        path.write_bytes(path.read_bytes()[:400])
    else:
        with zipfile.ZipFile(path) as z:
            files = {n: z.read(n) for n in z.namelist()}
        if break_it == "container":
            files["META-INF/container.xml"] = b"<container"
        elif break_it == "opf":
            del files["OEBPS/content.opf"]
        else:
            files["OEBPS/content.opf"] = b'<!DOCTYPE p [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><package xmlns="http://www.idpf.org/2007/opf">&b;</package>'
        with zipfile.ZipFile(path, "w") as z:
            for name, data in files.items():
                z.writestr(name, data)
    with pytest.raises(ArchiveError):
        look(path)
