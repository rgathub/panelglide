"""Reads XML from files that nobody vouches for."""
import xml.etree.ElementTree as ET
from xml.parsers import expat

MAX_NAMESPACE = 100
MAX_DOCTYPE, MOST_ATTRIBUTES = 10_000, 100      # bytes of what a DOCTYPE defines, and how many attributes: each element is compared with all of them
MOST_PARTS = 300_000       # elements and attributes, each of which takes far more memory than the file has for it
DEEPEST = 200       # elements in each other. What reads them calls itself for each


class TooMuch(ValueError):
    """Sound, but with more in it than is read."""


def legal(text):
    """This text without the letters that XML cannot have."""
    return "".join(c for c in text if c in "\t\n\r" or c >= " " and not 0xd800 <= ord(c) <= 0xdfff and ord(c) not in (0xfffe, 0xffff))


def parsed(data, doctype=False, most=MOST_PARTS):
    """The root of this XML. ValueError if it is broken, or has a DOCTYPE, a long namespace
    or more than `most` elements and attributes: with these a small file can use up the memory.

    With `doctype` it can have one, as those in an EPUB do, but it can define no entities and no defaults: they are what does the harm."""
    def refuse(*_):
        raise ValueError("a DOCTYPE is not read")
    attributes = began = 0
    def attribute(_element, _name, _type, default, _required):
        nonlocal attributes
        attributes += 1
        if default is not None:     # every element would get a copy of it, also of an empty one
            raise ValueError("a DOCTYPE with defaults is not read")
        if attributes > MOST_ATTRIBUTES:
            raise ValueError("a DOCTYPE is not read")
    def begin(*_):
        nonlocal began
        began = check.CurrentByteIndex
    def end():
        if check.CurrentByteIndex - began > MAX_DOCTYPE:
            raise ValueError("a DOCTYPE is not read")
    def namespace(_, uri):
        if len(uri or "") > MAX_NAMESPACE:       # repeated in the name of every element
            raise ValueError("a namespace is too long")
    depth = parts = 0
    def enter(_, given):
        nonlocal depth, parts
        depth += 1
        parts += 1 + len(given)
        if parts > most:
            raise TooMuch("too many elements")
        if depth > DEEPEST:
            raise ValueError("too many elements in each other")
    def leave(_):
        nonlocal depth
        depth -= 1
    check = expat.ParserCreate(namespace_separator="}")        # looking for the text is not enough: the file can be in UTF-16
    if doctype:
        check.EntityDeclHandler = refuse
        check.AttlistDeclHandler = attribute
        check.StartDoctypeDeclHandler, check.EndDoctypeDeclHandler = begin, end
    else:
        check.StartDoctypeDeclHandler = refuse
    check.StartNamespaceDeclHandler = namespace
    check.StartElementHandler, check.EndElementHandler = enter, leave
    try:
        check.Parse(data, True)
        return ET.fromstring(data)
    except (ET.ParseError, expat.ExpatError, LookupError) as e:
        raise ValueError(str(e)) from e
