"""Makes EPUB files for the tests."""

import io
import zipfile

from PIL import Image

CONTAINER = '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>' \
            '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'
TYPES = {"xhtml": "application/xhtml+xml", "ncx": "application/x-dtbncx+xml", "jpg": "image/jpeg", "css": "text/css"}


def jpeg(color="red", size=(200, 300)):
    out = io.BytesIO()
    Image.effect_noise(size, 90).convert("RGB").save(out, "JPEG", quality=95) if color == "noise" else Image.new("RGB", size, color).save(out, "JPEG")
    return out.getvalue()


def page(body, title=""):
    return f'<?xml version="1.0"?><!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml" xmlns:xlink="http://www.w3.org/1999/xlink"><head><title>{title}</title></head><body>{body}</body></html>'


def epub(path, documents, files=None, metadata="<dc:title>A title</dc:title>", rtl=False, spine=None, extra=None, manifest=""):
    """`documents` are name: body in the order of the spine, `files` others in OEBPS, `extra` ones at the root."""
    files = files or {}
    names = [*documents, *files]
    items = "".join(f'<item id="i{n}" href="{name}" media-type="{TYPES[name.rsplit(".", 1)[1]]}"/>' for n, name in enumerate(names)) + manifest
    order = "".join(f'<itemref idref="i{names.index(name)}"/>' for name in spine or documents)
    toc = next((f' toc="i{n}"' for n, name in enumerate(names) if name.endswith(".ncx")), "")
    turned = ' page-progression-direction="rtl"' if rtl else ""
    opf = '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">' \
          f"{metadata}</metadata><manifest>{items}</manifest><spine{toc}{turned}>{order}</spine></package>"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("OEBPS/content.opf", opf)
        for name, body in documents.items():
            z.writestr(f"OEBPS/{name}", body if body.startswith("<?xml") else page(body))
        for name, data in files.items():
            z.writestr(f"OEBPS/{name}", data)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return path


def comic(path, pages=10, **more):
    """A page per picture. The names of the pictures are in another order than the pages."""
    files = {f"p{pages - n:02}.jpg": jpeg("noise") for n in range(pages)}
    return epub(path, {f"d{n}.xhtml": f'<img src="{name}" alt=""/>' for n, name in enumerate(files)}, files, **more)


def book(path, chapters=3, **more):
    return epub(path, {f"c{n}.xhtml": f"<h1>Chapter {n + 1}</h1>" + "".join(f"<p>Paragraph {m} of it, with some words.</p>" for m in range(40))
                       for n in range(chapters)}, **more)


NCX = """<?xml version="1.0"?><!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap><navPoint><navLabel><text>Part one</text></navLabel><content src="c0.xhtml"/>
<navPoint><navLabel><text>A  chapter</text></navLabel><content src="c1.xhtml#x"/></navPoint></navPoint>
<navPoint><navLabel><text>Gone</text></navLabel><content src="none.xhtml"/></navPoint></navMap></ncx>"""


def protection(algorithm, name="OEBPS/c0.xhtml"):
    return {"META-INF/encryption.xml": '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" xmlns:enc="http://www.w3.org/2001/04/xmlenc#">'
            f'<enc:EncryptedData><enc:EncryptionMethod Algorithm="{algorithm}"/><enc:CipherData><enc:CipherReference URI="{name}"/></enc:CipherData>'
            '</enc:EncryptedData></encryption>'}
