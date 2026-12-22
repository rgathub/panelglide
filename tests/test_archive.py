import io
import struct
import tracemalloc
import zipfile
import zlib

import pytest
from PIL import Image

from panelglide.archive import ArchiveError, decode, list_pages, read_comicinfo, read_page


def image_bytes(im, fmt):
    out = io.BytesIO()
    im.save(out, fmt)
    return out.getvalue()


@pytest.fixture
def comic(tmp_path):
    path = tmp_path / "book.cbr"  # wrong extension on purpose
    with zipfile.ZipFile(path, "w") as z:
        for name in ["p10.jpg", "p2.jpg", "-p1 [x] é.png", "notes.txt", "__MACOSX/._p2.jpg"]:
            z.writestr(name, name)
    return path


def test_lists_pages_in_natural_order_by_signature(comic):
    assert list_pages(comic) == ["-p1 [x] é.png", "p2.jpg", "p10.jpg"]


def test_reads_awkward_names(comic):
    assert read_page(comic, "-p1 [x] é.png") == "-p1 [x] é.png".encode()


def stored_rar(path, files):
    """A minimal uncompressed RAR4 archive."""
    def block(kind, flags, body, data=b""):
        head = struct.pack("<BHH", kind, flags, 7 + len(body)) + body
        return struct.pack("<H", zlib.crc32(head) & 0xFFFF) + head + data

    out = b"Rar!\x1a\x07\x00" + block(0x73, 0, bytes(6))
    for name, data in files.items():
        raw = name.encode("ascii")
        out += block(0x74, 0x8000, struct.pack("<IIBIIBBHI", len(data), len(data), 3, zlib.crc32(data), 0x5A000000,
                                               20, 0x30, len(raw), 0o100644) + raw, data)
    path.write_bytes(out + block(0x7B, 0x4000, b""))


def test_reads_rar_by_signature(tmp_path):
    path = tmp_path / "book.cbz"  # wrong extension on purpose
    stored_rar(path, {"p10.jpg": b"ten", "p2 [x].jpg": b"two", "notes.txt": b"no"})
    assert list_pages(path) == ["p2 [x].jpg", "p10.jpg"]
    assert read_page(path, "p2 [x].jpg") == b"two"


def test_missing_page_and_non_archive_raise(comic, tmp_path):
    with pytest.raises(ArchiveError):
        read_page(comic, "nope.jpg")
    junk = tmp_path / "junk.cbz"
    junk.write_bytes(b"hello world")
    with pytest.raises(ArchiveError):
        list_pages(junk)


def test_decodes_palette_gif_and_transparency():
    gif = Image.new("RGB", (4, 4), (255, 0, 0)).convert("P")
    assert tuple(decode(image_bytes(gif, "GIF"))[0, 0]) == (255, 0, 0)
    clear = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
    assert tuple(decode(image_bytes(clear, "PNG"))[0, 0]) == (255, 255, 255)


def test_damaged_page_raises():
    with pytest.raises(ArchiveError):
        decode(b"\xff\xd8 not really a jpeg")


@pytest.mark.parametrize("method", [zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_a_damaged_member_raises_the_usual_error(tmp_path, method):
    path = tmp_path / "damaged.cbz"
    with zipfile.ZipFile(path, "w", method) as z:
        z.writestr("1.png", bytes(range(256)) * 40)
    data = bytearray(path.read_bytes())
    data[45:75] = b"\xff" * 30       # after the local header and the name
    path.write_bytes(data)
    with pytest.raises(ArchiveError):
        read_page(path, "1.png")


def test_a_very_long_number_in_a_name_is_sorted(tmp_path):
    path = tmp_path / "long.cbz"
    names = ["2.png", "010.png", "9" * 5000 + ".png"]
    with zipfile.ZipFile(path, "w") as z:
        for name in reversed(names):
            z.writestr(name, b"x")
    assert list_pages(path) == names


def test_a_page_cannot_ask_for_a_huge_lzma_dictionary(tmp_path):
    path = tmp_path / "greedy.cbz"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_LZMA) as z:
        z.writestr("1.png", b"page")
        z.writestr("ComicInfo.xml", b"<ComicInfo/>")
    assert read_page(path, "1.png") == b"page"
    data = path.read_bytes()
    for name in (b"1.png", b"ComicInfo.xml"):
        at = data.index(name) + len(name) + 5        # after the version, the size and the first property
        data = data[:at] + struct.pack("<I", 2 ** 32 - 1) + data[at + 4:]
    path.write_bytes(data)
    with pytest.raises(ArchiveError, match="memory"):
        read_page(path, "1.png")
    with pytest.raises(ArchiveError, match="memory"):
        read_comicinfo(path)


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_a_page_that_unpacks_to_more_than_it_says_takes_little_memory(tmp_path, method):
    path = tmp_path / "bomb.cbz"
    size, block = 256 * 1024 ** 2, bytes(1024 ** 2)
    with zipfile.ZipFile(path, "w", method) as z, z.open("1.png", "w") as f:
        for _ in range(size // len(block)):
            f.write(block)
    path.write_bytes(path.read_bytes().replace(struct.pack("<I", size), struct.pack("<I", 1000)))
    tracemalloc.start()
    try:
        with pytest.raises(ArchiveError):       # its checksum is that of all of it
            read_page(path, "1.png")
        assert tracemalloc.get_traced_memory()[1] < 150 * 1024 ** 2
    finally:
        tracemalloc.stop()


@pytest.mark.parametrize("method", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_reads_every_kind_of_compression(tmp_path, method):
    path = tmp_path / "kinds.cbz"
    files = {"1.png": bytes(range(256)) * 9000, "2.png": b"", "3.png": b"a"}
    with zipfile.ZipFile(path, "w", method) as z:
        for name, data in files.items():
            z.writestr(name, data)
        z.writestr("ComicInfo.xml", b"<ComicInfo/>")
    assert {name: read_page(path, name) for name in list_pages(path)} == files
    assert read_comicinfo(path) == b"<ComicInfo/>"
