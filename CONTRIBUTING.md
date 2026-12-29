# Contributing to PanelGlide

Thanks for helping. Bug reports, fixes and small improvements are all welcome.
Everyone taking part is expected to follow the [code of conduct](CODE_OF_CONDUCT.md).

## Triaging issues

You can help without writing code: reproduce bug reports, or ask for missing details such as the
version or the steps.

## Reporting a bug

Open an issue with the bug report form. The most useful things to include are:

- the version, which is at the bottom of the menu, the image tag (`latest`, `cuda` or a version), and how you run it (`docker run`, Compose, Unraid);
- the GPU in use, or CPU;
- the browser and device, if the problem is in the reader;
- the log lines around the problem (`docker logs panelglide`, or `docker compose logs`, with
  `-f docker-compose.nvidia.yml` after `compose` for that file).

Please don't attach comics. A description of the file (CBZ, CBR or EPUB, page count,
whether it has `ComicInfo.xml`) is enough. For wrong panels, a screenshot of one
page is fine if you're happy for it to be public.

Security problems go through [SECURITY.md](SECURITY.md), not public issues.

## Setting up

You need Python 3.11 or later, Node.js 24 or later and, for RAR files, 7-Zip.

```sh
pip install -e ".[dev]"
cd web && npm ci && npm run build && cd ..
python tools/dictionary.py          # optional: the dictionary for books, a download of 9.4 MB
```

[ARCHITECTURE.md](ARCHITECTURE.md) shows how the parts fit together.

Finding panels needs the models described in the README under *Panel models*.
The tests don't.

## Making a change

1. Fork the repository and create a branch from `main`.
2. Write a test that fails without your change, where that's practical.
3. Run the same checks as CI:

   ```sh
   python -m ruff check .
   python tools/test.py server
   cd web && npx tsc --noEmit && npm test && npm run build && cd ..
   playwright install chromium && python tools/test.py browser
   ```

4. If your change affects the Docker image, build it and check that it starts:

   ```sh
   docker build -t panelglide:check .
   sh tools/check_image.sh panelglide:check OpenVINOExecutionProvider
   ```

5. For new or changed texts, see [Languages](#languages).
6. Update `README.md` when you add or change a setting, and add a line to
   `CHANGELOG.md`.
7. Open a pull request against `main`. CI must pass before it can be merged.

## Languages

You don't need to write code to add your language or to correct one.

1. In your PanelGlide, open Settings, Languages, choose the language and press **Download the texts**. Without a PanelGlide of your own, take
   [`en.json`](web/src/tongues/en.json) and replace the English after each colon.
2. Translate what you can. A part is fine too: what is empty stays English. Add the file on the same page to see it in the app.
3. Send it as a pull request, as `web/src/tongues/<code>.json` (such as `nl.json` or `pt-BR.json`), or attach it to an issue.

Some rules, which CI checks for you: values such as `{{name}}` and marks such as `<a>…</a>` stay in the text. Texts that end in `_one`,
`_other` and so on are for numbers. Each language has its own set, and the downloaded file has the right ones.

When you write code: a text on the screen is `t("Delete {{name}}", { name })`, or `<Say>` when there is a link in it, always as one whole sentence.
Afterwards run `python tools/texts.py` if the server says something new, then `npm run texts` in `web/`. This updates `en.json` and says what each language lacks.

## Guidelines

- **People's files:** PanelGlide never writes into, replaces or renames an
  existing comic file, and deletes one only when the admin asks. Corrections and details go in `/data`, never into the
  file. The only writes to the comics mount are new uploads, new library folders,
  the app's own `.panelglide` files, moving a title to the trash and back when the
  admin asks, emptying that trash (by the admin, or 30 days after a title was
  deleted), and the admin deleting a supporting file, never a comic or a book,
  in Edit details.
- **Access:** every new endpoint must check the user's rights and tags, the same
  way the existing ones do, and have a test that a user without them is refused.
- **Models:** never add a panel model to the repository. Only PanelGlide's own may be
  in an image, where the build downloads it; the licenses of the others don't allow it.
- **Dependencies:** keep them few, and pin GitHub Actions to commits. A new Python package goes
  in `pyproject.toml` and the `.in` files in `requirements/`; then run
  `sh requirements/lock.sh`, which needs [uv](https://docs.astral.sh/uv/). Record what the web
  app or the images ship in `THIRD_PARTY_NOTICES.md`.
- **Parsers:** code that reads comics or their details must survive damaged files. The fuzz
  targets in `fuzz/` check that on pull requests.

By contributing, you agree that your contributions are licensed under the
[MIT License](LICENSE).
