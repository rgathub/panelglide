## What this changes

<!-- What does this pull request do, and why? Link the issue it fixes, e.g. "Fixes #12". -->

## How it was tested

<!-- The commands you ran, and the browser or device if the reader changed. -->

- [ ] `python -m ruff check .` and `python tools/test.py server` pass
- [ ] In `web/`: `npx tsc --noEmit`, `npm test` and `npm run build` pass
- [ ] `python tools/test.py browser` passes, if the web app changed
- [ ] New behaviour has a test, where practical; new endpoints test that users without rights are refused
- [ ] README and CHANGELOG updated if settings or behaviour changed

## Notes for reviewers

<!-- Anything you're unsure about, or that needs a closer look. -->
