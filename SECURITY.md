# Security policy

## Supported versions

Security fixes go into the latest release and `main`. Please update to the
latest image (`ghcr.io/rgathub/panelglide:latest` or `:cuda`) before reporting.

## Reporting a vulnerability

Please don't report security problems in a public issue. Use GitHub's private
vulnerability reporting instead:
[report a vulnerability](https://github.com/rgathub/panelglide/security/advisories/new).

Include what you found, how to reproduce it, and what an attacker could do with
it. You'll get a reply as soon as possible, and we'll agree on a disclosure date
once a fix is ready.

## Scope

PanelGlide speaks plain HTTP and is meant for a home network, or behind a VPN or
a reverse proxy with HTTPS. Within that, these are in scope:

- signing in without the password, or keeping a session after it should end;
- a user seeing, reading or changing comics that their tags, libraries or age
  limit don't allow, or acting with rights their account doesn't have (editing,
  uploads, downloads, settings);
- reading or writing files outside the comics mount and `/data`, through a
  library folder, an upload or a crafted CBZ, CBR or EPUB (path traversal, zip bombs);
- making the server fetch private or local addresses when it fetches pictures
  or details from the internet;
- script injection through comic details, `ComicInfo.xml`, `metadata.opf` or the
  text of an EPUB book, or a book loading anything from the internet;
- the container running with more privileges than the README describes.

Bugs in dependencies (FastAPI, OpenCV, Pillow, ONNX Runtime, 7-Zip) should be
reported to those projects. Let us know too if PanelGlide needs an updated version.
The panel models Inkwell and Koharu are not part of this project.
