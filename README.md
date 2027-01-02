# PanelGlide

[![CI](https://github.com/rgathub/panelglide/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rgathub/panelglide/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/rgathub/panelglide/badge)](https://scorecard.dev/viewer/?uri=github.com/rgathub/panelglide)
[![OpenSSF Baseline](https://www.bestpractices.dev/projects/19012/baseline)](https://www.bestpractices.dev/en/projects/19012/baseline-1)
[![Open Source Helpers](https://codetriage.com/rgathub/panelglide/badges/users.svg)](https://codetriage.com/rgathub/panelglide)

A self-hosted comic reader that moves panel to panel. A background worker finds the panels in each CBZ, CBR or EPUB comic and saves them as JSON, beside its own database. It never writes into a comic file. Files move or go only when the admin deletes them: a title stays in a trash for 30 days first, a supporting file goes at once. Mount your comics read-only and the app cannot touch them at all: see [What happens to your files](#what-happens-to-your-files).

> **Testers wanted:** especially with different GPUs, phones and kinds of comics. See [issue #22](https://github.com/rgathub/panelglide/issues/22) for what to test and how to report.

- Home with shelves: continue reading at the panel where you stopped, the next volume of a series, new volumes of series you follow, recently added. Hide what you have dropped
- Library with search, filters you can save and put on Home, sorting, series with how far you are, and authors
- Collections that fill themselves, such as with all romance novels or all comics of a publisher
- Your own collections as reading lists: read on from one title to the next, share them with the other users, and bring lists from other apps (`.cbl`)
- Several users, each with their own places, collections and reading time, who see only the comics you allow by tag and age rating
- Several libraries
- Magazines: page width for all of them and, if you want it, a guide down each column in its order, and from panel to panel on their comic pages
- Books too: EPUBs with text open in a reader of their own, with search, highlights and a choice of fonts
- More like this, on each title's page: others by the same authors, or with the same characters or rarer genres
- A trash for titles you delete, and a check-up that finds copies, missing files and missing details
- Your highlights and notes as a text file, a list of your library for a spreadsheet, and the details of your titles as files for other apps
- Look up missing details for many titles at once, and change the name of an author, a series or a publisher in all of them
- Star ratings of your own, which start with those from Calibre or `ComicInfo.xml`
- Stats: reading time, days in a row, and what the library holds
- Your reading history: on each title's page, and day by day from Stats
- Panel view with zoom, full-page view, left-to-right and right-to-left reading, on a computer or a phone
- Titles, series, authors and covers from the `ComicInfo.xml` inside a CBZ or CBR, and from Calibre's `metadata.opf` and `cover.jpg`, when they are there

Panel finding is not perfect. Pages where the panels are unsure are shown whole, and you can correct any page in the reader.

## Reading

| | |
|---|---|
| Next or previous panel | Tap or click the sides of the screen, arrow keys, Space, Page Down and Page Up |
| Start or pause auto-read | ▶ at the top of the controls, or P. A tap or the mouse wheel pauses it too |
| Show or hide the controls | Tap the middle, or press M |
| Full screen | The button at the top right of the controls, on a narrow screen under ⋮, or F. Not on an iPhone, whose browser cannot do it |
| Zoom | Pinch or mouse wheel, then drag; the next step ends it. Not in Scroll. In Page width, hold Ctrl with the wheel, and the zoom stays |
| Close | Escape |

In the controls, View chooses between panels, full pages, two pages and scroll, and page width and columns for magazines. Settings, Reading sets how comics and magazines open. For a series that needs another view, press ⋮ in the reader, then "Always this view for this series"; the menu of the series can undo it.

- **Scroll** has the pages below each other, for comic strips and long, narrow pages. Double-tap a page to see it panel to panel, and double-tap the middle of the screen to go back. Comics that are mostly wide strips open this way by themselves, except on an upright phone, which shows their panels. They have only these two views; Strips, in Settings, Reading, changes that. Scrolling past the last page finishes the comic.
- **Page width**, for [magazines](#magazines), makes the page as wide as the screen, up to a width that is good to read. Each step goes down by nearly a screen, then to the top of the next page; the mouse wheel and the up and down arrows move the page too. On an upright phone, zoom in by hand on a column: the zoom stays from step to step and page to page.
- **Columns**, for magazines whose [columns were found](#columns-in-magazines), goes down one column after the other in the order they are read, and around the pictures between them. Comic pages go from panel to panel. A page that the finder is not sure of is in page width. Magazines with columns open this way instead of in page width; Settings, Reading can turn that off.
- **Two pages** are side by side, as in the printed comic, and right to left in manga. The cover and wide pictures stand alone. If the pairs are off by one, press ⋮, then "Shift pages by one"; this device remembers it for that comic. An upright phone or a narrow window shows one page. Until a comic's panels are found, the shapes of its pages are only known as they load, so a pair may rearrange once.
- **Closing a comic near its end** counts it as finished: in the last tenth, with 5 pages or fewer left. The comic's page then says so, and "Keep my place" undoes it. Only leaving the reader does this, not locking the phone or switching apps, and not without a connection. Each user can switch it off under Settings, Reading.
- **To see each page whole** after its last panel, switch that on in the same place. Both are kept for each user, on every device.

- **Auto-read** goes on by itself, from panel to panel or page to page. Large panels stay longer than small ones, and a whole page stays about as long as its panels together. It does not know how much text there is, so set Auto-read speed, under ⋮, to what suits you, from half to three times as fast. It waits for a page that is still loading, and pauses when you tap, zoom, open the controls or leave the app. The arrow keys go on without pausing it. While it runs the screen stays on, if the browser allows it: most do so only when PanelGlide is opened over HTTPS. Not in Scroll.
- **How dark it is around a panel** is under ⋮ too, from 0 to 100%. At 100% you see nothing of the panels to come. At low values the rest of the page shows, and a line marks the panel. Both are kept on the device.
- **Under ⋮** are also Brightness, "Trim white margins" for whole pages, and "Do not save this time", which lets you look around without moving your place.
- **After 30 days** away from a comic or a book, the app asks whether to go on or start over. Settings, Reading can switch that off.
- **Home and End** go to the first and last page, and ? lists the keys.

− and + in the library set the size of covers, on this device.

**The look** is in Settings, Reading: Slate, Wood, Daylight, Midnight or Newsprint, or one look while your device is in light mode and another in dark mode. "Make your own" starts from the look you have and lets you choose four colors. It does not save colors that are hard to read, and offers the nearest that can be read. "Copy as text" gives you a line that someone else can paste under "Add from text". Each user has their own, up to 20. Around the pages of a comic it is always dark.

**On all your devices**, the look, how comics open, and the font, paper, spacing, margins and layout of books are the same. The size of covers and of a book's text is set on each device. For a device that needs other settings, such as an e-reader, switch on "Use other settings on this device" in Settings, Reading.

### Books

An EPUB can be a comic or a book. A comic opens panel by panel like any other. A book opens as text, one chapter at a time, as pages to turn or as a scroll. Tap the sides or use the arrow keys to turn, and tap the middle for the controls:

- **Contents** lists the chapters. A footnote opens where it is, and "Back to where you were" leads back.
- **Search**, or the / key, finds words anywhere in the book. Capitals and accents do not matter. Choose a place to go there, and "Back to where you were" leads back.
- **Highlights**: select text and pick one of four colors. Tap a highlight to change its color, add a note or remove it. They are yours alone, and are listed on the book's page and in Bookmarks. In Firefox they need version 140 or later.
- **Aa** sets the text size, layout, paper (light, sepia or dark), font, line spacing, margins and justified text, for each device. Besides your device's own serif font, there are Literata, Lora, Atkinson Hyperlegible (for poor sight) and OpenDyslexic (for dyslexia).
- **Meaning**: select one word in an English book, then Meaning, for what it means. The dictionary, [Open English WordNet](https://en-word.net), is part of the app, so no word leaves your server. A link leads to Wiktionary for the rest.
- Your place is kept to the paragraph, and so are bookmarks. They stay right when you change the text size or go on on another device.

The app shows a book's text, pictures and tables in its own style. Scripts, the book's own fonts and anything from the internet are left out. Copy-protected books cannot be opened. How the app tells a comic from a book is under [EPUB files](#epub-files).

Some books have no contents table, or one with only an entry or two. **Find chapters**, on the book's page or under Contents in the reader, then makes one from the headings, or from lines such as "Chapter 3". The admin can do that for all such books of a library in Settings, Libraries. The table is kept in the app and your file stays as it is. It is a guess, so it can be wrong: "Remove this list" takes it away, and a book with fewer than three such lines gets none. Finding chapters takes the right to edit details.

### Bookmarks

Press Bookmark, or the B key, to mark the panel you are at, and add a note if you like. Press it again to remove the mark. Bookmarks are ticks on the page slider and a list on the comic's page, and Bookmarks in the menu has them all. Opening one leaves your place alone until you read on from there. Nobody else sees them.

### Taking highlights and notes along

**Export**, beside Highlights on a book's page, saves its highlights and your notes as a text file (Markdown), chapter by chapter with the dates. Export in Bookmarks does it for all titles in the library, with the bookmarks that have a note, also those in comics. The files hold only your own.

### Collections

Each collection has titles of one library. The Collections page shows those of the library that is chosen. **New collection** asks which kind it should be:

- **It fills itself:** choose filters, such as a genre, a publisher or Unread, and the order. What fits is in it, also titles that come later. At its end, the Collections page offers some that you do not have yet, for the largest genres and publishers of the library, each made with one click. With a filter on in the library, **Save as collection** makes one of what is shown there. **Change rules** on its page changes the filters, the order and the name. It can be a shelf on Home. Each user has their own, up to 50, and they cannot be shared or seen in other apps.
- **I choose the titles:** a reading list, in your own order.

### Reading lists

**Continue** on the page of a collection opens the first title you have not finished, and at the end of a title that you opened from there, the next one in the list comes, also from another series.

- **Share** lets the other users see one whose titles you chose under Collections, with your name. They see only the titles in it that they may see, are not told that there are more, and read with their own places. They cannot change it. The admin says in a profile who may share.
- **Import a list** on the Collections page reads a `.cbl` file, as ComicRack, Kavita and others make them. It shows which titles were found, which are unsure and which you do not have, and you can choose another title for each. It looks in the library that is chosen. Nothing is saved before you press Save the list.
- What is not in the library stays in the list as a gap. Only you see it, and it fills itself when the title is added.
- **Export** saves the collection as a `.cbl` file.

### Downloading a comic

Download, on the page of a comic or a book, saves the original file, unchanged, or a copy with the details in it, see [Details of a comic](#details-of-a-comic). The admin can always do this. Others can once the admin allows it in their profile, for the comics they can see.

### Reading without a connection

**Keep on this device**, on the page of a comic or a book, downloads its pages and panels, or its text and pictures. Without a connection, the app then opens to what you kept, and you can search and highlight in a book too. Your place, reading time, bookmarks and highlights are sent once the server is back.

- Browsers allow this only when PanelGlide is opened at an `https` address, for example through a reverse proxy or Tailscale. At a plain `http` address the button is not offered.
- Settings, Reading lists what is kept and its size. Signing out, or someone else signing in, removes it.
- For a lost device, open Account on another one and sign it out there, or change your password, which signs out every other device. What is kept on it is removed when it next connects to PanelGlide, not before. If it was not used for 90 days, its sign-in has ended by itself, and it only asks for the password.
- Whoever holds the device can open the kept comics without a password while there is no connection. A comic that you hide from a user stays on their device until it is online again.
- Safari on an iPhone or iPad can remove kept comics after about a week in which you did not open PanelGlide.

## Other apps

E-readers and comic apps that know OPDS, such as KOReader, can open your library. In Settings, Account, under Other apps, are the address and the button **New key**. Give the app the address (`http://your-server:8080/opds`), your name, and the key as the password.

- The app sees what you see, and nothing it does changes the library or your settings. It has your libraries by series, title and author, what you are reading, what is new, your collections, and a search.
- With the right to download, it gets the original files. Without it, it can read comics page by page, and there are no books.
- **KOReader** also keeps your place: in a book or comic, open Progress sync, set `http://your-server:8080/koreader` as the custom sync server, and log in with your name and a key. You go on in PanelGlide where you stopped in KOReader, and the other way round, also with files that you copied there yourself, as long as they are the same files. Registering there does not work, as you already have a user.
- A key is shown once, and works until you remove it, until the end you choose, or until your password changes.
- Over plain `http`, others on the network can read the key, as with your password. Away from home, use `https` or a VPN.
- For your own scripts and other services, there is a REST [API](API.md), with an [OpenAPI (Swagger) file](openapi.json).
- For a script or an AI agent that should look after the library, an admin can make an **admin key**: choose Manage the library when you make the key. It works only for the [API](API.md#managing-the-library), and ends after 90 days unless you choose otherwise. It cannot empty the trash, delete users, or change admins, passwords and keys. Give it only to what you trust.

## Fixing panels

Open the page in the reader, show the controls and press Fix panels, at the top right. The panel finder must be done with the comic first. Until then, the place of the button says how far it is.

The admin can let other users do this too: in Settings, Users, tick "May find a comic’s panels again, fix them, and set the reading direction, for everyone". They can then also press Find panels and Find panels again on the page of a comic they can see. What they change is changed for everyone.

- A page can be shown whole because the finder was not sure of its panels. Fix panels then starts from the ones it found: correct them and press Save. For a comic that was done before version 1.4, first press Find panels again on its page.
- Drag on the page to draw a panel that was missed. Where another panel covers it, press Add panel first. A new panel comes last in the reading order; Renumber changes that.
- Drag a panel to move it, or its handles to resize it.
- Renumber: tap the panels in reading order.
- Show page whole: removes all panels of this page.
- Use the panels found: drops your correction.
- With a keyboard: Tab to a panel, arrow keys to move it, Shift and arrow keys to resize it, Delete to remove it, Ctrl+Z to undo.

Corrections are kept apart from the panels found, in `/data/corrections`, so finding the panels again does not lose them. If the page itself changes in the file, its correction is no longer used.

### Panels from another PanelGlide

If two PanelGlides have the same comics, only one of them needs to find the panels, and what was corrected by hand can go along.

1. On the first, an admin presses **Export panels**: for a whole library in Settings, Libraries, or for one comic in Edit details, Files.
2. On the other, an admin presses **Import panels** in the same place and chooses that file. It shows which comics are ready, which are to be checked and which are not there. Nothing is saved before you press Import.

- Comics are recognized by their pages, so the files can have other names, or be packed in another way. A comic that has the same name but other pages, as from another scan, is only imported if you tick it.
- What you corrected yourself always stays.
- If a comic is read in another direction on the other PanelGlide, the list says so, and a tick box takes that direction over. It is ticked, unless the comic already has another direction here than its own files say, as when someone chose it.
- If only some pages of a comic match, the panel finder does the others. In a library where finding panels is off, they are shown whole.
- On a rescan, a PanelGlide finds the panels again of comics that another finder did, except for corrections. So choose the same panel finder on both, or turn finding panels off in that library.
- The files have no pictures, no paths, and nothing about users. They have the title, authors and series of each comic, which can come from the names of its file and folders. [PANELS.md](PANELS.md) describes them for other programs.

## Editing details

Edit details on a comic's page corrects its title, authors, series and number, publisher, year, genres, tags, description and cover. The cover can be any page of the comic, a picture of your own, or one you make: "Make a cover" takes a page or one of its panels, a style and a colour from the picture, and puts the title, number and author on it. On a series page, or after selecting comics, it changes several comics at once: only the fields you switch on, all comics or none.

Corrections are kept in the database, never in your files, and a scan does not undo them. Each corrected field shows what the scan found, with a button to use that again. The admin can let other users edit, for everyone, in their profile. They can only edit comics they can see.

## Images

| Image (64-bit Intel or AMD) | For |
|---|---|
| `ghcr.io/rgathub/panelglide:cuda` | NVIDIA GPU |
| `ghcr.io/rgathub/panelglide:latest` | Intel GPU or CPU |
| `ghcr.io/rgathub/panelglide:cuda-slim` | NVIDIA GPU, without a panel model |
| `ghcr.io/rgathub/panelglide:slim` | Intel GPU or CPU, without a panel model |

The first two come with PanelGlide's own panel model and find panels at once. The slim ones are the same without it, for those who choose and download the [panel models](#panel-models) themselves.

These are the newest release. A release such as `v2.3.0` also has `2.3.0` and `2.3`, with `-cuda`, `-slim` or `-cuda-slim` after it for the other images. The slim images are there from 2.0.0 on.

To build them yourself:

```sh
docker build --build-arg GPU=nvidia -t panelglide:cuda .
docker build -t panelglide .
```

With `--build-arg MODEL=none` they are the slim ones.

Releases from 1.0.0 on have signed build provenance, which shows that this repository's release workflow built the image. To check one with the [GitHub CLI](https://cli.github.com/), put in the version you use, with `-cuda`, `-slim` or `-cuda-slim` after it in the first line for the other images:

```sh
image=ghcr.io/rgathub/panelglide:2.3.0
gh attestation verify "oci://$image" --repo rgathub/panelglide --source-ref refs/tags/v2.3.0
```

Docker and Unraid do not check this themselves.

## Run

On an NVIDIA GPU, with the NVIDIA driver and the NVIDIA Container Toolkit on the host:

```sh
docker run -d --name panelglide --gpus all -p 8080:8080 \
  --read-only --tmpfs /tmp:size=256m --cap-drop ALL --security-opt no-new-privileges \
  -v /path/to/comics:/comics:ro -v panelglide-data:/data \
  ghcr.io/rgathub/panelglide:cuda
```

- Intel GPU: use the `latest` image, and replace `--gpus all` with `--device /dev/dri/renderD128 --group-add <its group id>`. `stat -c %g /dev/dri/renderD128` tells the id.
- CPU only: use the `latest` image, and leave out `--gpus all`.
- The second line locks the container down: its own system is read-only, and it has no system rights. It keeps things only in `/data`, and in the comics folder if that is not `:ro`. A container from before can get the same options; its data stays in `/data`.
- `/tmp` is for temporary files, for example while the database sorts a long list. It is in memory and takes only what is in it, at most 256 MB. That is plenty: 22,000 comics needed 5 MB. When it is full, lists fail with an error. For another limit, change `size=256m`; with Docker Compose, set `PANELGLIDE_TMP_SIZE`, such as `PANELGLIDE_TMP_SIZE=512m` in a file named `.env` next to the compose file.
- With [panel models](#panel-models) that you downloaded: add `-v /path/to/models:/data/models:ro`. With `:ro`, the app cannot download the model for magazines into it.

Or with Docker Compose. Both files are in the top folder of this repository, and one of them is all you need: download it and put your folders in.

- NVIDIA GPU: [`docker-compose.nvidia.yml`](docker-compose.nvidia.yml), then `docker compose -f docker-compose.nvidia.yml up -d`
- Intel GPU, or the CPU only: [`docker-compose.yml`](docker-compose.yml), then `docker compose up -d`. For an Intel GPU, put its group id under `group_add:`. Without one, remove the `devices:` and `group_add:` entries

Then open `http://<your server>:8080`:

1. Sign in as `admin`. The first password is in the log: `docker logs panelglide`, or `docker compose logs panelglide`. You must choose a new one before anything else opens. To choose the first one yourself, set `PANELGLIDE_PASSWORD` before the first start.
2. Add your libraries under Settings, Libraries. Each folder directly in the comics folder can be one, see [Libraries](#libraries).
3. Switch on finding panels for each, in Settings, under Panel finder. The panel model comes with the image; at the top of that page you can choose [other ones](#panel-models). While it is off, comics are read as full pages. For a single comic, press Find panels on its page instead. Once a comic is done, Find panels again on its page does it over, whether this is on or off. The panels you corrected by hand are kept.

   How sure the finder must be, under the same switch, decides which pages go panel to panel. Lower splits more pages, higher shows more pages whole. With PanelGlide's own model it is 60% at first, and can be set from 50 to 90%. With Inkwell and Koharu it is 85% at first, and can be set from 70 to 90%; pages with art outside the panels always need at least 85% there. Each has its own setting, and a comic follows that of the finder that did it. It is the finder's own estimate, not the share of pages that come out right. Changes take effect at once, for new comics and for those already done by the chosen finder. Comics that were done before version 1.4 follow it after one Rescan, which finds their panels again while the finder is on.

Good to know:

- Unraid: see [below](#unraid).
- If `/data` is a host folder, it must be writable by the container user; set one with `--user`. Locked down as above, `root` too needs folders that it may write to: use `--user` with their owner instead.
- New and changed files, and changed details in `metadata.opf` or `ComicInfo.xml`, are found by a scan, when the app starts and once a day. In Settings, under Libraries, choose another time, from every hour to never, or press Rescan to have them now. Where the panel finder is on, Rescan also finds the panels again of comics that another finder did, or one from before version 1.4. Rescan without panels, next to it, takes in only files and details: the panels of the new and changed comics wait until you press Rescan, or Find panels on the page of one. Until then they open as whole pages. On a server whose disks sleep, a scan can wake them. Why it scans at every start, and longer after an update, is [below](#when-it-scans).
- Pages of more than 100 megapixels are not read, to spare the memory of the server. For large books that were scanned at a high resolution, the admin can allow more in Settings, under Libraries, Very large pages, up to 10,000. Opening a page takes 7 to 12 MB of memory for each megapixel, so up to 12 GB for a gigapixel, and the panel finder needs as much at the same time. With too little memory the container can stop. Then press Find panels again, or Find columns again for a magazine, on the page of each title that had pages it could not read.
- `/data` must be on a local disk, because it holds a SQLite database.

### Unraid

1. In Apps (Community Applications), search for **PanelGlide**, press Install and choose CPU only, Intel GPU or NVIDIA GPU. NVIDIA needs the Nvidia Driver plugin. The choices whose name ends in `slim` come without a panel model.
2. Set *Comics folder* to your share, such as `/mnt/user/media/comics`, with your comics in folders in it. To upload comics from the browser, set its access mode to Read/Write.
3. Press Apply. To use [panel models](#panel-models) that you download yourself, put them in a folder named `models` in the data folder, which is `/mnt/user/appdata/panelglide` unless you changed it.
4. Open the WebUI and sign in as `admin`. The first password is in the container's log: click its icon, then Logs. Add your libraries under Settings, Libraries, and switch on the panel finder for each.

The template is in [rgathub/aesthete-unraid-template](https://github.com/rgathub/aesthete-unraid-template). To add the container by hand instead, set *Extra Parameters* to `--user 99:100 --read-only --tmpfs /tmp:size=256m --cap-drop=ALL --security-opt=no-new-privileges`. For an Intel GPU, also add `--device=/dev/dri --group-add=18` there. For NVIDIA, use the `cuda` image, add `--runtime=nvidia` there, and add a variable `NVIDIA_VISIBLE_DEVICES` with the value `all`.

### Panel models

PanelGlide can find panels in two ways. The admin chooses one in Settings, under Panel finder:

- **PanelGlide's own model.** It comes with the `latest` and `cuda` images, so there is nothing to download. In our tests it got more pages right than the other two together. In manga it also showed far fewer wrong panels, in American comics a few more. It only finds where the panels are; it does not create or change any images.
- **Inkwell and Koharu**, the two that PanelGlide used before version 2.0. You download both yourself.

| | American comics, 459 pages | Manga, 2,877 pages |
|---|---|---|
| Own model: right / wrong panels / shown whole | 376 / 40 / 43 | 2,241 / 220 / 416 |
| Inkwell and Koharu: right / wrong panels / shown whole | 357 / 30 / 72 | 1,926 / 523 / 428 |

That is how it comes, before you change how sure the finder must be. A page is right only if every panel is.

For a slim image, or to choose Inkwell and Koharu, save the files under these names in the models folder, which is `models` in the data folder. PanelGlide writes there only when you download the [model for magazines](#columns-in-magazines). A restart is not needed.

| Save as | Download | License |
|---|---|---|
| `panelglide.onnx` | `panelglide.onnx` from [nirmoh/panelglide](https://huggingface.co/nirmoh/panelglide) | Apache-2.0 |
| `inkwell.onnx` | `best.onnx` from [cedarrapidsboy/inkwell-panel-models](https://huggingface.co/cedarrapidsboy/inkwell-panel-models) | AGPL-3.0 |
| `koharu.onnx` | `rfdetr-seg-2xlarge.onnx` from [DevilishDaoSaint/koharu-layout-rfdetr](https://huggingface.co/DevilishDaoSaint/koharu-layout-rfdetr) | Non-commercial use only |
| `magazine-layout.onnx` | [`inference.onnx`](https://huggingface.co/PaddlePaddle/PP-DocLayoutV4_onnx/resolve/beb3488e0d7f3a3610d5dc9c2277de8fbdf40d1c/inference.onnx) from [PaddlePaddle/PP-DocLayoutV4_onnx](https://huggingface.co/PaddlePaddle/PP-DocLayoutV4_onnx), for the columns in magazines | Apache-2.0 |

A `panelglide.onnx` in the models folder is used instead of the one in the image. Inkwell and Koharu are in no image, so do not publish one that contains them.

Another choice counts for comics that are done from then on. Those that are done keep their panels until you press Rescan, and what you corrected by hand is always kept. After an update from a version before 2.0, Inkwell and Koharu stay chosen if you used them and their files are there. Without any model you can still read full pages.

### Settings

Set these as environment variables of the container:

| Setting | Default | Meaning |
|---|---|---|
| `PANELGLIDE_PASSWORD` or `PANELGLIDE_PASSWORD_FILE` | made up, and in the log | The admin's first password. Not used again once the admin has one |
| `PANELGLIDE_DEVICE` | `auto` | `auto`, `nvidia`, `intel` or `cpu` |
| `PANELGLIDE_THREADS` | `4` | CPU threads for detection, and how many pages are made ready ahead of it, up to 4. Fewer take less memory. With `0` it uses all cores, and makes 4 pages ready |
| `PANELGLIDE_CACHE_GB` | `5` | Limit for resized pages in `/data/cache` |
| `PANELGLIDE_COMICVINE_KEY` | none | Your Comic Vine API key, for Match |
| `PANELGLIDE_METRON_USER` and `PANELGLIDE_METRON_PASSWORD` | none | Your Metron account, for Match |
| `PANELGLIDE_GOOGLE_KEY` | none | Your Google Books API key, for Match |
| `PANELGLIDE_MODELS` | `/data/models` | The folder of the panel models, and of the model for magazines |
| `PANELGLIDE_PORT` | `8080` | The port the app listens on. In Docker, change the published port instead: the image checks its health on 8080 |
| `PANELGLIDE_HOST` | `0.0.0.0` | The address it listens on, such as `127.0.0.1` for this computer only when it runs without Docker |
| `PANELGLIDE_PROXY` | `127.0.0.1` | The address of your reverse proxy, or several with commas, as the app sees it. Networks such as `172.18.0.0/16` work too. Name only proxies you trust: they say who is asking |
| `PANELGLIDE_UPDATE_CHECK` | `on` | `off` stops asking GitHub for newer releases |
| `PANELGLIDE_LOG_LEVEL` | `info` | What the container's log says: `debug`, `info`, `warning` or `error`. `warning` leaves out what went well, such as each comic that is done |
| `TZ` | UTC | Time zone, such as `Europe/Paris`. Decides which day reading time is counted on, and the times in the log |

The app speaks plain HTTP. To reach it from outside your home network, put it behind a VPN or a reverse proxy with HTTPS. Behind a reverse proxy, set `PANELGLIDE_PROXY` to its address. Otherwise everyone seems to come from the same place, and someone who guesses passwords can keep all others from signing in.

## Languages

The app is in English, German, French, Spanish and Hindi. It opens in the language of the browser, until you choose one in Settings, Reading. That choice goes with your account. A machine made the translations, and corrections are very welcome.

Yours is not there, or something is wrong in it? The admin can add or change a language in Settings, Languages:

1. Choose the language and press **Download the texts**. The file has every English text, with what is translated already after it.
2. Write the translations into it with any text editor. What you leave empty stays English. Values such as `{{name}}` and marks such as `<a>…</a>` stay as they are.
3. Press **Add the file**. It works at once for everyone on your server, and stays when you update.

To give it to everyone, [send that file to PanelGlide](CONTRIBUTING.md#languages). The titles and descriptions of your comics are not translated, nor is the dictionary for books, which is English.

## Users and tags

The admin adds people under Settings, Users. A profile decides which comics someone sees:

| | |
|---|---|
| Only these tags | Comics with at least one of the chosen tags. Anything else stays hidden, also new comics. Best for a child |
| All except these tags | Everything but comics with one of the chosen tags. A new comic is shown until you tag it |
| All comics | Everything in their libraries |

- Put tags on a comic's page, on a series' page for all its volumes, or on the comics you select. Only the admin sees them.
- The tags that a file has, from Calibre or `ComicInfo.xml`, show beside them for everyone, to find related comics, and are filters in the library. They never decide what someone sees; only the admin's own tags do.
- Genres that differ only in capitals, such as Manga and manga, count as one, and so do tags. Lists show the name as most titles have it, and a title's own page as its file does.
- The admin can rename, merge or remove a genre or a tag of the files in Settings, under Tags. That holds for every library and for comics added later, and can be undone there. Your files are not changed.
- An age limit on a profile hides comics rated older, and comics without a rating unless you allow them. It comes on top of the tags and libraries.
- Rate comics where you tag them: Everyone, 10+, Teen 13+, Mature 17+ or Adults 18+. Until you do, the AgeRating in a comic's `ComicInfo.xml` counts, if there is one. So a file can show itself to someone with a limit, within their tags and libraries.
- In the library, "No rating" under Show lists what is left to rate.
- A new volume of a tagged series has no tag yet, so someone on Only these tags does not see it until you add one.
- Hidden comics do not show up anywhere: not in search, stats or as the next volume, nor by their address.
- Panels and reading directions are the same for everyone. A profile says whether that person may find a comic's panels again, fix them, and change its direction.
- A profile also says who may download comics, as files, and who may share collections. For everyone but the admin both are off until you allow them.
- **Is an admin too** makes someone an admin like you: they see all titles and can change settings, delete titles and manage users. Only the main admin, `admin`, can make, change or remove another admin, and nobody can change the main one. What this page says of "the admin" goes for all of them.
- It can also let someone see how scans and the panel finder go, under Settings, Scan progress. They see only the libraries and titles that they may see, and can start or change nothing. This too is off until you allow it.

Everyone sees the devices they are signed in on under Account, and can sign out one, or all the others at once. A device from before this list is an "Unknown device" until it is used again.

Forgot the admin's password? This prints a new one, to be replaced at the next sign-in:

```sh
docker exec panelglide python -m panelglide reset-admin
```

With Docker Compose, in the folder of its file: `docker compose exec panelglide python -m panelglide reset-admin`, with `-f docker-compose.nvidia.yml` after `compose` if you use that one.

## Libraries

Each folder directly in `/comics` is a library, with every comic in it and in its subfolders:

```
/comics
├── Comics/     a library
├── Manga/      another one
└── loose.cbz   in no library: files beside the folders are left out
```

Under Settings, Libraries, you choose a folder that is not a library yet, or make a new folder there (the comics folder must then be writable), and give the library a name; a new install has no library until then. With more than one, the top bar has a switch. Removing a library only hides it; adding it again brings back what was read. Who may see it, or another library its comics moved to, you choose again under Users. A comic you move to another library keeps its tags and places there. If you move all files out of a library, its folder looks like one that is not mounted: remove that library, and the files keep them too.

### Magazines

A CBZ or CBR can be a magazine instead of a comic. No panels are looked for in it, and it opens in page width, or in [columns](#columns-in-magazines) once these were found. Press "This is a magazine" in its Edit details, or for many at once: Select, then Kind. New files are comics until the admin says otherwise. The library has a filter for magazines. Your place, bookmarks and ratings stay, and panels that were found before are used again if you make it a comic again. An EPUB is a comic or a book, never a magazine.

#### Columns in magazines

PanelGlide can find the columns of a magazine, so that the reader goes down each of them in the right order. This needs a model of its own, which is in no image, as it is large and only magazines need it. The admin gets it in Settings, under Panel finder, Columns in magazines:

1. Press Download. The server fetches the model, 137 MB, from huggingface.co. That site sees your server's internet address, nothing else. Or [put the file there yourself](#panel-models).
2. Switch on the libraries whose magazines should have columns. For a single magazine, press Find columns on its page instead.

Magazines wait until no comic does. Without a graphics card, a page takes about a second on four processor cores. They can be read meanwhile, and get their columns once all their pages are done.

On 200 pages from many magazines, mostly old ones, 182 were right, 15 stayed in page width because the finder was not sure, and 3 had a wrong order or a wrong piece. Comic pages inside a magazine are found with PanelGlide's own panel model. If that one is not there, such a page is in page width.

Remove the model takes the file away again. The columns that were found stay.

### EPUB files

Every EPUB in a library's folder is in the library. A scan looks inside each one. One that is nearly all pictures, with hardly any text, is a comic, and gets its panels found. The rest are books, and open as text. A library with both has a filter for comics or books. Wrong about one? Press "This is a comic" or "This is a book" in its Edit details. That choice stays through scans.

EPUBs that are copy-protected or cannot be read are left out, and so is an EPUB of a comic that is there as CBZ or CBR too. Settings, Libraries counts and lists them, with the reason. Forget takes a file, or all, off that list until it changes. The files stay as they are. Delete moves a file to the [trash](#deleting), or all at once that cannot be read.

The same comic is one with the same name in the same folder. It appears once, as the CBZ or CBR. A book of that name is something else, and appears too. The first scan of thousands of EPUBs takes some minutes; after that only new and changed files are looked at.

## Uploads

Comics and books can be added from the browser, also from a phone, to any library whose folder the app may write to. Press Upload, at the top right or on a phone in the library, then choose or drop files or whole folders. Each gets a card with its title, authors, series and number, to check or change before you press Upload. The card of a book is filled from the EPUB itself, and asks for its author, not for artists.

- **Where it goes:** to the library chosen at the top, in a new folder `Author/Series/Title`.
- **Cover and details:** a `cover.jpg` (or the only picture) and a `metadata.opf`, as Calibre writes them, go with the comic in the same folder. If a folder holds several comics they are not used, as nobody can tell whose they are.
- **What counts:** what you type wins, then the `ComicInfo.xml` in the file, then `metadata.opf`, then what the names tell.
- **Look up:** fills a card from a provider that is turned on under Settings, Match, for whoever may edit details. Books are looked up only in Google Books, as the others know comics.

Mounted with `:ro`, as above, a folder can only be read, and the Upload page says so. To upload to it, mount it without `:ro` (Read/Write on Unraid), writable by the user the container runs as: 1000 unless you set one with `--user`, who must then be able to write to `/data` too. From then on the app's own rules protect your files, not Docker:

- An upload only adds files. It never replaces, renames or changes one that is there. If a folder is taken, the new one becomes "Title (2)".
- The admin can move a title to the trash, see [Deleting](#deleting).
- In Edit details, the Files tab lists what is in the comic's folder, with small versions of the pictures. There the admin can delete supporting files for good, such as pictures, `metadata.opf` or notes, also those you put there. Never a comic, a book such as an EPUB or PDF, or a kind of file the app does not know. A comic keeps the details from a deleted `metadata.opf`, as corrections. Where comics share a folder, only files with the comic's own name are listed.
- It keeps a small file `.panelglide` in a folder that took an upload, to tell an empty folder from one that is not mounted, and a folder `.panelglide-incoming` while files are arriving.

The app writes nowhere outside `/comics` and `/data`, apart from temporary files in `/tmp`.

- CBZ, CBR and EPUB files up to 4 GB each. At least 1 GB always stays free.
- An upload shows up once it is complete and opens as a comic or a book. One you already have is not added again.
- A profile says who may upload, to the libraries that person has. Someone on Only these tags does not see what they added until you tag it, and someone with an age limit until it has a rating.
- If you empty a folder yourself, put any file in it. An empty folder looks like one that is not mounted, and then nothing can be uploaded.

A picture of your own, or a cover you make, can be the cover of any comic, under Edit details. It is kept in `/data/covers`.

## What happens to your files

| | Folder mounted with `:ro` | Folder the app may write to |
|---|---|---|
| Scanning, reading, finding panels, editing details, covers, ratings | Files are only read | Files are only read |
| Uploads and new library folders | Not possible | Files and folders are added. None that is there is replaced |
| The admin deletes a title, or an EPUB that was left out | Not possible | Its files move to the trash, folders that are empty then are removed, and the files are **deleted for good after 30 days**, or when the admin empties the trash |
| The admin deletes a supporting file in Edit details, Files | Not possible | It is **deleted at once**, without the trash |

- The app never writes into a comic or a book, and never renames one where it is. Corrections to details and panels are kept in `/data`.
- Only the admin can delete, and the app never deletes a file that the admin did not. It does empty the trash by itself.
- **To rule out any change, keep `:ro`.** The app needs to write only for uploads and deleting. In a folder that it may write to, only the rules above protect your files, so keep a backup of what you cannot replace.
- If another program, such as Calibre, manages the same folder, it is not told when a title is deleted here.

## Deleting

The admin can delete any title: with Delete on its page, or several with Select in the library. It goes to the trash with the files that are its own, such as its cover and `metadata.opf`. The app lists them first. Where titles share a folder, what may belong to another one stays.

- **Undo** is there right after. Settings, Trash lists what was deleted, and puts it back where it was, with places, bookmarks, tags and corrections.
- **After 30 days** a title is deleted for good, by itself. Empty the trash does that at once. Until then the files take as much room as before.
- The trash is a folder `.panelglide-trash` in the library's own folder, so files are only moved there. Nothing is put back in the place of another file.
- The app must be able to write to the folder. Mounted with `:ro`, nothing can be deleted.

### Activity

Settings, Activity shows admins who changed what and when, for the last 90 days: titles that were deleted, put back, uploaded or edited, changes to users, keys, libraries and settings, signing in, and wrong passwords with the address they came from. What an app or a script did has the name of its key. What people read is not in it.

### Check-up

Settings, Check-up shows the admin what could be put in order, in all libraries or one: titles that are there twice or more, files that are gone or cannot be read, pages that could not be read, magazines whose columns could not be found, and titles without a cover file, an author, a year, a genre or tag, a publisher or a description. Compare shows the copies of a title side by side, to choose which go to the trash. One always stays, and Keep all takes the group off the list. It also shows names that differ only in capitals, accents or punctuation, such as two spellings of a publisher, to make them one. The check-up changes nothing by itself. It is as new as the last scan, and does not open each file to look for damage: pages that could not be read are those the panel finder came across, so a title that it did not do yet is not among them.

## New releases

The version is at the bottom of the menu at the left, on a phone under More, and on a phone on its side in Settings. When a newer release is out, the admin sees **Update** there, which opens that release on GitHub. PanelGlide does not update itself. With Docker Compose, run `docker compose pull`, then `docker compose up -d`, both with `-f` and the file's name for NVIDIA. With `docker run`, pull the image, remove the container and run it again as before: everything is kept in `/data`. On Unraid, update it on the Docker page.

For this, the server asks GitHub for the latest release when it starts and twice a day. GitHub sees your server's internet address and its PanelGlide version, nothing else. `PANELGLIDE_UPDATE_CHECK=off` stops it.

What to know before an update is in the [release notes](https://github.com/rgathub/panelglide/releases) of each version since yours. An update that changes the database first saves a copy of it in `/data`, such as `panelglide-before-v32.db`. To go back to the version before, stop the container, put that copy in the place of `panelglide.db`, remove `panelglide.db-wal` and `panelglide.db-shm` if they are there, and start the older image. What was read or changed since the update is then lost. Everyone has to sign in again. Passwords, keys and users are as they were at the update: change again what you changed since, such as the password of a user you turned off.

## Match

On a comic's Edit details, Match looks the comic up online and fills in what you tick. Nothing is saved until you press Save, and what you take stays a correction, as if you had typed it. Match then says where the details were looked up the last time, and when, until you use everything the file says again.

- **Google Books** needs a free API key, in `PANELGLIDE_GOOGLE_KEY`: in the [Google Cloud console](https://console.cloud.google.com/apis/library/books.googleapis.com), turn on the Books API for a project, then make an API key under Credentials. It knows collected editions and graphic novels best.
- **Comic Vine** needs a free API key from [comicvine.gamespot.com/api](https://comicvine.gamespot.com/api), in `PANELGLIDE_COMICVINE_KEY`. It knows single issues and series.
- **Metron** needs a free account at [metron.cloud](https://metron.cloud), in `PANELGLIDE_METRON_USER` and `PANELGLIDE_METRON_PASSWORD`. It knows single issues, with what each creator did.

Each can also be given as a file, with `_FILE` at the end of the name, as the password can. The keys stay in the container's settings: PanelGlide keeps them only in memory, never in its database, and never shows them. Every provider starts off; the admin turns them on under Settings, Match. A search sends the comic's title, series and number to that provider.

### Many titles at once

Select titles in the library and press **Look up**, or look up what a whole library lacks from Settings, Check-up. You choose which details to look for. Only titles that lack some are looked up, in the background, with the providers that are on. Books are only looked up in Google Books. A search sends the title, authors, series, number and ISBN.

- Settings, Look-up shows what was found beside what is there now. **Accept** or **Refuse** each, choose another result, or accept all sure ones at once. Nothing is saved before that.
- A match is sure when the ISBN is the same, or an author together with the title, or with the series and number, and the results do not contradict each other. All others are marked unsure.
- The providers allow only so many requests, in an hour or a day. When one had enough, the look-up waits and goes on by itself, also after a restart. A large library can take days. Stop ends it.

### Authors

An author's page can have a photo, the years of their life and a short text. Whoever may edit details writes them, uploads a photo or takes one from a link: press Edit on the page. They are kept in `/data`, and shown only to users who can see one of that author's titles.

The admin can also let the app look authors up, under Settings, Match. It starts off. Only the author's name is sent, never your titles, to Wikipedia first and then to Open Library.

- **One author:** Edit, then Look up, lists the people with that name. It says when an article names one of your titles. Nothing is saved until you press Save.
- **All authors,** of all libraries: a button in the same settings starts it in the background. It saves only sure matches: one person with exactly this name, whose article names one of your titles or series. The unsure ones are listed for you to check. What someone wrote or chose by hand is never replaced. Wikipedia allows about ten requests a minute, so thousands of authors take a day or more. You can stop it and go on later.

Texts from Wikipedia are under [CC BY-SA](https://creativecommons.org/licenses/by-sa/4.0/). Photos come only from Wikimedia Commons, with the photographer and license beside them.

## Details of a comic

Each detail, such as the title, series, number, authors, publisher, year, description, genres or tags, comes from the first of these that has it:

1. What you typed in Edit details. It stays through scans, until you go back to what was found.
2. The `ComicInfo.xml` inside the file. Its creators (writer, penciller, inker, colorist, letterer, cover artist, editor) are the authors, and the comic's page says what each did. Its Genre gives the genres and its Tags the tags, and a page with the type FrontCover the cover.
3. Calibre's `metadata.opf` beside the file. Its tags are tags.
4. What an EPUB says about itself. Its subjects are tags.
5. The file and folder names, such as `Author/Series v03.cbz`.

To leave out a folder inside a library, such as one with extras, put a file named `.ignore` in it. Scans then skip it with all that is in it. Comics that were already found there show as missing until you take the file away.

Comics whose files are gone stay in the library, marked as missing. Choose Status, Missing in the library's filter, then Clear missing comics, to take them off the lists. Places, reading time and tags stay in the database, and come back with the same file.

**Characters, teams, story arcs, language and ISBN** come from the same places, and from Match. Each is a filter in the library, and a link on the comic's page. The full publication date sorts the titles of one year, and authors can go by last name.

**Your own columns of Calibre** are filters too: those with yes or no, text, lists or numbers. Only admins see them, until you choose Everyone in Settings, Libraries. Choose Nobody there for a column you have no use for, and it is no filter for anyone. A column such as Read can also mark its titles as finished there, for the admin who asks alone and only when you press it. These titles do not count in your figures, as nobody knows when they were read.

**One name for all:** Settings, Names changes the name of an author, a series or a publisher in all titles, of one library or all. Give two spellings the same name and they become one. The change also holds for titles that are added later. Undo takes it back. The files stay as they are.

**Keeping filters:** with a filter on, press Save as collection in the library. See [Collections](#collections).

**Details to take along:** Download, then With details, on a title's page, gives you a copy of the file with the details as they are in PanelGlide: in the `ComicInfo.xml` of a CBZ, or inside an EPUB. A CBR cannot be written, so it comes in a ZIP with a `metadata.opf` beside it. For a whole library, or what a filter shows, the admin presses ⤓, then Details for other apps: a ZIP with a `metadata.opf` for each title, in the folders of the library, and the covers you chose. Calibre and others read these. Nothing is written into the library.

**A list for a spreadsheet:** ⤓ in the library, on a computer, saves what is shown there, with the filters and in the same order, as a CSV file. It has the details, and your own stars and progress. The admin's also has their own tags and where each file is.

**Star ratings** are each user's own, from 1 to 5: on a title's page, when you finish it, or for several with Select. Press the same star again to take it back. Until you rate a title, it has the rating of its file: Calibre's, or else the CommunityRating in `ComicInfo.xml`. The library can be sorted and filtered by it. Your ratings are never written to the files.

### When it scans

PanelGlide does not watch the folders, as many network shares do not report changes. It scans all libraries instead:

- **At every start.** It cannot know what was added, changed or deleted while it was off. This is a quick check: it compares the names, sizes and dates of the files with what it knows, and does not open those that are the same. It also happens if you chose never in Settings, Libraries.
- **Once a day,** or as often as you chose there, counted from the last start.
- **After an update,** as part of the first start. This scan takes longer, once: it reads the details of every title again, with every `metadata.opf`, so that what a new version understands also counts for the titles you have. After some updates it also opens the files again for their `ComicInfo.xml`, or for what an EPUB says about itself.

None of these finds the panels again of comics that are done and did not change. A scan only reads the comic files. In between, a file is opened only when it is new or changed, and a `metadata.opf` is read again when its size or date changes.

## Reading direction

Comics with "YesAndRightToLeft" as Manga in their `ComicInfo.xml`, or a "Manga" subject in Calibre, start as right-to-left, and so do EPUB comics that say they read that way. The rest start as left-to-right. The tag is often wrong, so check a new manga series. Change it for one comic on its page or in the reader, or for a whole series on the series page. This re-sorts the saved panels without finding them again, also on pages you corrected. A page where you chose an order of your own keeps it.

## Develop

The server is Python (`src/panelglide`), the web app is TypeScript and Preact (`web`). [ARCHITECTURE.md](ARCHITECTURE.md) shows how it fits together, and [CONTRIBUTING.md](CONTRIBUTING.md) how to take part.

This needs Python 3.11 or newer and Node, and 7-Zip for CBR files.

```sh
pip install -e ".[dev]"
cd web && npm ci && npm run build && cd ..    # the server serves the result
PANELGLIDE_LIBRARY=/path/to/comics PANELGLIDE_DATA=/path/to/data PYTHONPATH=src python -m panelglide
cd web && npm run dev                         # in a second terminal, while that runs: live reload of the web app
```

## Test

```sh
python -m ruff check .               # unused code, mistakes and the order of imports
python tools/test.py                 # server and browser tests at once, on several cores
python -m pytest                     # server
npm test                             # web app, in web/
playwright install chromium && python -m pytest -m browser   # both, in a real browser
python tools/smoke.py http://127.0.0.1:8080 /path/to/password "Some Title"   # against a running container
sh tools/check_image.sh panelglide:cuda CUDAExecutionProvider                # does a built image start? For a slim one, add: none
```

GitHub Actions runs the tests on every change, and publishes the images only for a new version, from its tag such as `v2.3.0`. The published images are exactly the ones that were checked.

## License

MIT, see [LICENSE](LICENSE). It covers the code in this repository, not the [panel models](#panel-models), which have their own licenses. PanelGlide's own model is under the Apache License 2.0. What the web app and the images contain from others is listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The NVIDIA image includes NVIDIA's CUDA libraries, which are not open source.
