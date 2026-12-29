"""Reads XML from files that nobody vouches for."""
import xml.etree.ElementTree as ET
from xml.parsers import expat

MAX_NAMESPACE = 100
DEEPEST = 200       # elements in each other. What reads them calls itself for each


def legal(text):
    """This text without the letters that XML cannot have."""
    return "".join(c for c in text if c in "\t\n\r" or c >= " " and not 0xd800 <= ord(c) <= 0xdfff and ord(c) not in (0xfffe, 0xffff))


def parsed(data, doctype=False):
    """The root of this XML. ValueError if it is broken, or has a DOCTYPE
    or a long namespace: with these a small file can use up the memory.

    With `doctype` it can have one, as those in an EPUB do, but it can define no entities and no defaults: they are what does the harm."""
    def refuse(*_):
        raise ValueError("a DOCTYPE is not read")
    def attribute(_element, _name, _type, default, _required):
        if default:     # every element would get a copy of it
            raise ValueError("a DOCTYPE with defaults is not read")
    def namespace(_, uri):
        if len(uri or "") > MAX_NAMESPACE:       # repeated in the name of every element
            raise ValueError("a namespace is too long")
    depth = 0
    def enter(*_):
        nonlocal depth
        depth += 1
        if depth > DEEPEST:
            raise ValueError("too many elements in each other")
    def leave(_):
        nonlocal depth
        depth -= 1
    check = expat.ParserCreate(namespace_separator="}")        # looking for the text is not enough: the file can be in UTF-16
    if doctype:
        check.EntityDeclHandler = refuse
        check.AttlistDeclHandler = attribute
    else:
        check.StartDoctypeDeclHandler = refuse
    check.StartNamespaceDeclHandler = namespace
    check.StartElementHandler, check.EndElementHandler = enter, leave
    try:
        check.Parse(data, True)
        return ET.fromstring(data)
    except (ET.ParseError, expat.ExpatError, LookupError) as e:
        raise ValueError(str(e)) from e
