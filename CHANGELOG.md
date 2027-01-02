# Changelog

## [Unreleased]

Added:

- More on a cover has Go to its page, which leads to the page of the title, also from Continue reading, where the cover opens the reader.

Changed:

- The Collections page always offers more collections at its end, made with one click, and not only until there is one. What you have already is left out, and the next largest genre or publisher comes in its place.

## [2.3.0] - 2027-01-02

The first start changes the database, and keeps a copy of it as it was: `panelglide-before-v46.db` in `/data`.

Added:

- Collections that fill themselves with what fits their filters, such as all romance novels or all comics of a publisher, also with titles that come later. Make one on the Collections page, where some are offered with one click, or with Save as collection in the library. Reading goes on from one title to the next in them.
- The buttons on covers (Read, Edit details, More and the tick to select) are in every view now: also on series, authors and collections, on the series of an author, in the library with Group series, and in More like this. On a cover that stands for several titles they are for all of them, and Read goes on with the next one.
- Check-up lists pages that could not be read, by title and with their names, and magazines whose columns could not be found. Those of titles that were done before are collected after the first scan.

Changed:

- Saved filters are collections now, with their names, and are changed and deleted on their own pages. Old addresses lead there.
- Each collection has titles of one library, and the Collections page shows those of the library that is chosen. A collection with titles of several libraries becomes one for each, in the same order. The one with the most titles keeps its name, and the others get the name of their library behind it. Importing a `.cbl` list looks in the chosen library only. In the [API](API.md), a collection has the field `library`, and putting in a comic of another library is refused with 409.

Fixed:

- A filter that was saved with a genre still finds its titles after an admin gives that genre another name.

## [2.2.2] - 2027-01-01

Added:

- A button for full screen in the reader of comics and the one of books, and the F key for it. It stays for the next title, and ends with the reader.

Changed:

- Finding columns in magazines is about twice as fast with a GPU, and finding panels gains too: the next pages are unpacked while the model looks at one. It takes more memory meanwhile: about 200 MB with ordinary pages, and up to about 1 GB with very large ones. `PANELGLIDE_THREADS` also says how many pages, up to 4, so a lower number takes less.

## [2.2.1] - 2027-01-01

Fixed:

- While panels or columns are found, the page of a title shows how far that is right under the buttons, with a bar. It was far down, and did not say how far when panels were found again.
- A comic that is opened, or added, while columns are found in a magazine no longer waits for the whole magazine. That one goes on afterwards.
- Covers of very large pages that the server was too busy to make come by themselves, a little later. So do the small pictures in the search, bookmarks, the history, your year and Continue reading, and the covers in Save as picture.

## [2.2.0] - 2027-01-01

The first start changes the database, and keeps a copy of it as it was: `panelglide-before-v44.db` in `/data`.

Added:

- Columns, a view for magazines: it goes down one column after the other, in the order they are read, and from panel to panel on comic pages. A page that the finder is not sure of is in page width. Magazines whose columns were found open this way. Settings, Reading can turn that off, and "Always this view for this series" works with it too.
- Finding columns needs a model that is in no image, by PaddlePaddle under the Apache License 2.0. The admin downloads it, 137 MB, in Settings, under Panel finder, and switches on finding for each library. Or for one magazine, with Find columns on its page. Nothing is downloaded or looked for until then. If you mounted a models folder of your own with `:ro`, the app cannot download into it.
- The admin can choose how large a page may be, in Settings, Libraries, Very large pages: 100 megapixels as before, or any number up to 10,000. This is for large books that were scanned at a high resolution, whose pages could not be read. Opening a page takes 7 to 12 MB of memory for each megapixel, so those above 100 are opened one at a time. Afterwards, press "Find panels again" on the page of such a title, or "Find columns again" for a magazine.

Changed:

- The page of a title says how many of its pages could not be read. They were counted among those shown whole.

## [2.1.5] - 2027-01-01

Fixed:

- Reading time that waited on the device since before version 2.0 could be counted twice when two tabs opened at the same time.
- Some of that time could be lost, when newer time for the same title and day waited too.
- Bookmarks, places and other changes that waited there since then could be sent as another user, if the last comic was removed from the device and that user then kept one.

## [2.1.4] - 2027-01-01

The first start changes the database, and keeps a copy of it as it was: `panelglide-before-v43.db` in `/data`. The first scan after the update reads every title once, so it takes longer in a large library.

Added:

- A CBZ or CBR can be a magazine. No panels are looked for in it, and it opens in a view of its own, Page width: the page is as wide as the screen, up to a width that is good to read, and each step goes down by nearly a screen. A zoom by hand stays from page to page there, which helps on a phone. The admin says so in Edit details, or for many at once with Select, then Kind. Settings, Reading has "Open magazines in".
- The library has a filter for magazines, and the stats and the list as CSV tell them apart.
- In the API: `magazine` on each title and as a filter, and `"kind": "magazine"` for `PUT /api/v1/comics/{comic_id}/kind`. The `kind` of a magazine stays `comic`.

## [2.1.3] - 2026-12-31

Added:

- Importing panels can take over the reading direction as well. The preview shows each comic that is read in another direction on the other PanelGlide, with a tick box. It is ticked, unless the comic has another direction here than its own files say, as when somebody chose it. In the API: `direction` and `chosen` in the preview, and `directions` when importing.
- The container can run locked down: with a read-only system, no system rights and no way to get more. The compose files and the commands in the README do so now. To do the same with a container that you have, add the options in the README under Run and create it again. Its data stays. If it runs as `root`, set `--user` to the owner of its data and comics folders, because `root` no longer gets past their permissions.

Fixed:

- When the reading direction of a comic is changed, pages that were corrected by hand follow it too. Those with an order of their own keep it.
- The preview of an import no longer counts pages as your own correction that an earlier import brought.
- A title from the trash keeps its tags and its age rating if its file was uploaded to another library meanwhile.

Security:

- Names, descriptions and EPUB files that are made to keep the server busy or to use up its memory are cut or refused. Titles, series, publishers and names from files have at most 500 letters, as in Edit details. The next scan does this for new and changed files.
- One user, or one file, can no longer keep the server busy for everyone. There is a limit on how many books, pages, pictures from the internet and searches are worked on at the same time. The others wait a moment, and are then told that the server is busy (429 in the API).
- ZIP and EPUB files with very long lists of files, and XML with very many elements, are refused before they take up memory.
- Comics and pages that cannot be read are tried again after up to ten minutes, not each time that someone looks. A comic whose pages take too long to be read is given up, so that those after it get their panels. One whose damaged pages take more than a minute is left out of an import of panels, which the container's log says. A damaged file is asked for its details again after six hours or a restart, not by each scan.
- One place that tries many wrong passwords no longer stops others from signing in with that name. Each other place still has two tries, up to 1000 wrong passwords for the name in an hour.
- Who is signed out, or loses a right, while an upload, a picture or a look-up still goes on can no longer finish it.
- Who sees only some titles learns less of the others: not from KOReader, from a copy of a file with its details, from an age rating that an upload took over, or from the progress of looking up details. Who may upload can no longer change what is known about an author by sending a title with that name. For an uploaded file such as `Name (2).cbz`, KOReader finds the place of such a user by the name it is downloaded with, `Name.cbz`.
- Settings, Activity keeps what others did when one user, or one place that tries passwords, does very much.
- Connections that never finish what they ask for are closed after 30 seconds, and what is sent must go on at least once a minute.
- Transparent pages, files with panels, reading lists and books with very many entries take less memory and time. Texts from Google Books, Comic Vine and Metron have at most 500 letters for a title or a name.
- Pictures and details from the internet are no longer fetched over IPv6 where the container cannot tell whether an address is at home. IPv4 is used instead.

## [2.1.2] - 2026-12-30

Added:

- Panels can go from one PanelGlide to another, with what was corrected by hand: export those of a comic in Edit details, Files, or of a library in Settings, Libraries, and import them on the other one. Comics are recognized by their pages, whatever the files are called, and you see what is imported before anything is saved. The [format](PANELS.md) is described for other programs, and the [API](API.md#managing-the-library) can do it too.

## [2.1.1] - 2026-12-30

Added:

- For scripts and AI agents with an admin key, the [API](API.md#managing-the-library) can say that an EPUB is a comic or a book, when it was taken for the other.

Changed:

- The name of a new user cannot have spaces. Who has one in their name keeps it, and signs in as before.
- A user name with an accent counts as the same name however it is typed: for signing in, for wrong passwords, and when a name is taken.
- Names of tags, collections, libraries, saved filters and keys have one space between words, and cannot be empty or invisible.

Fixed:

- A book with many tiny pictures, such as lines and dots in its text, was taken for a comic. This helps with files added or changed from now on; for one that is there already, press "This is a book" in Edit details.

## [2.1.0] - 2026-12-30

The first start changes the database, and keeps a copy of it as it was: `panelglide-before-v42.db` in `/data`. The first scan after the update reads every title once, so it takes longer in a large library.

Added:

- A column of Calibre that you have no use for can be ignored: in Settings, Libraries, choose Nobody for who sees it, and it is no longer a filter.
- Auto-read, for comics: press ▶ in the controls, or P, and the panels or pages go on by themselves, large ones slower than small ones. Its speed is under ⋮. A tap pauses it.
- How dark it is around the panel can be set under ⋮ in the reader, from 0 to 100%.
- For scripts and AI agents with an admin key, the [API](API.md#managing-the-library) can say how sure the panel finder must be to split a page in a library, and that names which differ only a little are meant to differ.
- PanelGlide remembers where the details of a title were looked up, and when: Edit details, Match says it, and so does the API. It is not known for titles that were matched before this version.
- Settings, Activity shows admins who changed what in the last 90 days: titles, users, keys, libraries and settings, also what an app did with a key, and wrong passwords. What people read is not in it.
- `PANELGLIDE_LOG_LEVEL` chooses how much the container's log says, from `debug` to `error`.

Changed:

- The container's log has a time and a level on every line, says more about errors nobody expected, and shows wrong passwords with the address they came from.
- The Docker images are smaller, those for an NVIDIA GPU by about 230 MB to download: parts that PanelGlide never uses are left out.
- The API refuses a name after the `?` that it does not know when it comes with an admin key, such as `search` for `q`. Before, it was ignored, and the answer had the whole library. With other keys it is still ignored, and a header says so.

## [2.0.2] - 2026-12-29

There is no 2.0.1: a test stopped it before it was published.

Fixed:

- In Settings, under Panel finder, Rescan says that a library is waiting, being scanned or having its panels found, until that is done. Before, it could be pressed again as soon as the files were looked through, as if nothing had been asked.
- A key pressed the moment the reader shows counts, also when it shows a question such as "Start over?".
- "Do not save this time" also counts for a key pressed the moment the next comic shows.
- The sign-in form no longer comes back right after signing in, when an answer from before that arrives late. Comics kept on the device stay then too.
- Each release on GitHub links to its Docker images.

## [2.0.0] - 2026-12-29

PanelGlide now comes with its own panel model, so there is nothing to download to find panels. It is version 2 because of that. Your comics, places, panels and settings are kept, and nobody has to sign in again.

Before you update:

- If you use Inkwell and Koharu, they stay chosen, and nothing changes until you choose PanelGlide's own model in Settings, under Panel finder. Then press Rescan there, with Find panels in new comics switched on, to do your comics again with it. For an image without a model, take `slim` or `cuda-slim`.
- If you never had the models, switch on Find panels in new comics for your libraries, in Settings, under Panel finder. The versions before switched it off when the models were not there.
- The database is upgraded, and a copy of it from before is kept. To go back to an older version, put that copy back.
- The first scan after this update reads the details of every title once more, and then counts the pages of comics without panels. In a library of 20,000 titles that can take half an hour. You can read meanwhile.

Added:

- PanelGlide has its own panel model, which comes with the image, so there is nothing to download any more. In our tests it got more pages right than the two models before, in American comics and in manga.
- The admin chooses in Settings, under Panel finder, whether that model finds the panels, or Inkwell and Koharu as before. If you used those and their files are in the models folder, they stay chosen after the update. Another choice counts for new comics; Rescan does the others again. Panels that you corrected stay.
- Other users can be admins too: tick "Is an admin too" in their profile. They can do all that the main admin can, but make, change or remove an admin.
- EPUBs that were left out because they cannot be read, are copy-protected or are there twice can be deleted in Settings, Libraries. They go to the trash for 30 days.
- The [API](API.md) has more of what a user keeps: bookmarks, highlights, ratings, collections, reading time, statistics and history. An app that was offline can say when a page was read, so that it does not replace a newer place.
- Admin keys: a script or an AI agent can manage the library through the [API](API.md#managing-the-library), such as scan, upload, correct details and panels, find duplicates, move titles to the trash and say what users may see. Make one in Settings, Account, Other apps. It cannot empty the trash, delete users, or touch admins, passwords and keys.
- The [API](API.md#showing-a-library) has what an app for a phone needs: panels, the text of books, series, authors, the shelves of Home, and what changed since the last time. An app can sign in with a name and password and gets a key of its own, or scan a new key as a QR code.
- Images without a panel model, `slim` and `cuda-slim`, for those who download the models themselves.

Changed:

- How sure the finder must be is kept for each finder. For our own model it is 60% at first and can be set from 50 to 90%.
- A new install makes up the admin's first password and prints it in the log, instead of one that everyone knows. `reset-admin` prints a new one too. What you have now stays as it is.
- Who had a library that is removed no longer gets the library its comics moved to. Choose under Settings, Users who may see it.
- Of a file that gets uploaded with the name of another title, also one with another ending, the name gets a number.
- Pages can be JPEG, PNG, GIF, WebP, AVIF, BMP, TIFF or JPEG 2000. Other kinds of files with the name of a picture are not opened.
- After you add a removed library again, choose under Settings, Users who may see it.
- There are limits to what one user can keep: 10,000 pages in a comic, 500 collections and 2,000 bookmarks in one title for each user, and 50 signed-in devices. The one used longest ago is then signed out.
- Many wrong passwords for one name, from wherever they come, stop sign-ins for that name for up to an hour, except from where its password was right before.
- The copy of the database from before an update signs nobody in, so everyone signs in again after going back to one.
- Big libraries load faster when several people open them at the same time, and the app itself is a third of the size to load.
- After a scan the pages of comics without panels are counted, so apps that use the API or OPDS don't wait for that the first time.

Fixed:

- Check-up opens much faster in a large library, as screens that need the same list now load it once.
- Age ratings and tags stay with a file that is put back from the trash after it was added again, that replaces another one, or that is an EPUB you say is a book.
- An upload that ends during a scan no longer takes over the tags and rating of a title whose file is gone.
- Two different files with the same beginning, end and size no longer share pages, and both can be uploaded.
- Signing out works while another tab waits for a sign-in, and stops downloads in other tabs. Notes and places that were not sent yet go only to the account of who made them.
- Lists sorted by last name work with an author called "constructor".
- Who sees only some titles learns less of the others: from the names of files, renamed authors, author pages, or chapters that were found for a copy of the same book.
- Other apps on the same server cannot change anything in PanelGlide through your browser, and signing out clears what the browser kept of your covers, pages, filter and library.
- A cover or photo that arrives after someone lost the right to change it is not saved.
- Damaged or crafted files, and odd texts from Wikipedia and Open Library, can no longer keep the server busy for minutes or use up its memory. One bad `metadata.opf` no longer stops the export of all details.

## [1.10.6] - 2026-12-29

Lets you add a panel that was missed where another one covers it. Your data is kept, and nobody has to sign in again. The first scan after this update reads the details of every title once more.

Fixed:

- Fix panels has a button Add panel, to draw a panel that was missed also where another one covers it. A drag there only moved the other one. On a page that the finder was not sure of, it now says that panels can be added.

## [1.10.5] - 2026-12-27

Lets others than the admin see how scans go, and says more clearly what is being done. Your data is kept, and nobody has to sign in again. The database is upgraded, and a copy of it from before is kept. The first scan after this update reads the details of every title once more.

Added:

- A user can be allowed to see scan progress, under Settings, Users. They get a page Scan progress, also on a phone, with how looking for files and finding panels go in the libraries they see. They can start or change nothing there. It is off until the admin allows it.

Fixed:

- Settings, Panel finder no longer says "Waiting" for a library while its panels are being found. That was about looking for new files, which now has its own line.
- It no longer says "No comics yet" of a library whose files are still being looked for.
- The arrow of the library box at the top has the same space beside it as the icon, also on phones, where it was at the edge.
- Looking up all authors no longer looks unfinished when it ends just as the page asks how far it is.

## [1.10.4] - 2026-12-27

Makes large libraries quicker. Your data is kept, and nobody has to sign in again. The first scan after this update reads the details of every title once more. After that, most scans read only what is new or changed.

Changed:

- A scan no longer reads the details of every title again, only of those where something they come from changed, such as the file, its name, its
  `metadata.opf` or its `cover.jpg`. After an update of the app, or when an author, a series, a publisher or a genre gets another name, it reads all of them once.
- A scan saves many titles at a time.
- Home reads only a little about each title, and everything only about the titles that it shows.

## [1.10.3] - 2026-12-27

Fixes ways in which your place, a bookmark's note, or titles kept on a device could be lost. Your data is kept, and nobody has to sign in again.

Fixed:

- Titles kept on a device, with the places, bookmarks and highlights that were not sent yet, were removed when a reverse proxy, such as Traefik, answered "not
  found" while PanelGlide was stopped. That now counts as no connection, and only PanelGlide itself can say that a title is gone.
- On a connection that hangs, the place of a title that is not kept on the device was no longer saved, and nothing said so. It is now sent again after 15
  seconds, and the reader says that the place is not saved yet. Marking a title as finished or unread no longer waits without end either.
- An upload started again from the beginning, or stopped for good, when a reverse proxy answered "not found" for a moment. It now goes on where it was.
- The note of a new bookmark, or a change of a highlight, could get lost when the server was busy: the change before it could arrive last and win.
- An error in the browser when a cover was held and its page left at once, on a slow device.

## [1.10.2] - 2026-12-27

Genres and tags whose names differ only in capitals now count as one. Your data is kept, and nobody has to sign in again.

Changed: Manga and manga are one genre, or one tag, in the library's filters, in the stats, in Settings, Tags, in More like this and in the OPDS catalog. The
lists show the name as most titles have it, and choosing it finds them all, also from a filter that was saved. Your files, and a title's own page, keep their
own spelling. A genre and a tag with the same name stay two things.

## [1.10.1] - 2026-12-27

Menus for the filters and the order in the library, and tags of your files that are kept as tags. Your data is kept, and nobody has to sign in again. The
update changes the database, and saves a copy of it first. With many titles, the first scan after it takes a few minutes longer.

New: menus in the library for what is shown and in which order. The filters are in groups, such as Genre, Author and Year, and each opens its choices
beside it, or in its place on a phone. A long list has a box to type in, and the menu says what is on. Choose a filter again to take it off, and an order
again to turn it round.

Changed: genres and tags are kept as the files have them. Tags of Calibre and of EPUB files, and the Tags in a `ComicInfo.xml`, were shown as genres; now they
are tags, with their own place in the library's filters, in Edit details, on a comic's page, in the stats, the spreadsheet and the API. The first scan after the
update sorts them out by itself. They still never decide what someone sees: only the tags you give in PanelGlide do. In the spreadsheet those are now in "My tags".

Changed: while libraries are scanned one after another, one whose turn has not come says Waiting, and one that is done no longer says Scanning.

## [1.10.0] - 2026-12-25

Update a library without finding panels, and many fixes from a review of the whole app. Your data is kept, and nobody has to sign in again.

New: Rescan without panels, in Settings, Libraries. It takes in new, changed and moved files and their details, and leaves finding the panels of those
comics until you press Rescan, or Find panels on the page of one. The daily scan leaves them too.

While the panels of a comic are being found, or wait for that, the reader says so where Fix panels will be.

Fixes from a review of the whole app.

- A file or folder whose name is in an old encoding no longer stops the scan of its library. It is skipped, and the log names it.
- Editing several titles, and changing a user, starts from what is saved now. Before, it could write back what had been changed on another device.
- Editing very many titles shows 100 rows at a time.
- A request that is too large is refused while it comes in, and a crafted comic no longer fills the memory when it is downloaded with its details.
- A comic kept on a device stays there, and can be read, while its file is missing on the server. Highlights made meanwhile arrive.
- What a cut-off "Keep on this device" left behind is removed, and an update of the app waits for one that is going on.
- The Tab key works in the sign-in form when a menu was open.
- New setting `PANELGLIDE_PROXY`: the address of your reverse proxy. With it, someone who guesses passwords no longer keeps all others from signing in.
- The message about a copy-protected EPUB is translated.
- 51 languages, such as Tibetan, have a name in the lists of languages. Chrome knows none for them, so only their code was there.
- Smaller downloads: the Intel image leaves out a second copy of OpenVINO, and the web app the old format of its fonts.

## [1.9.1] - 2026-12-25

The app speaks more languages. Your data is kept, and nobody has to sign in again. There is no 1.9.0 to install: one of its own tests stopped its
release, and this is the same app.

- PanelGlide is in German, French, Spanish and Hindi. It opens in the language of the browser. Settings, Reading has the choice, which goes with your account.
  A machine made these translations: corrections are welcome.
- The admin can add any other language, or change a translation, with one file in Settings, Languages. It works at once, and the same file can go to
  PanelGlide so that everyone gets it.
- Dates, numbers and the names of languages follow the language too.

## [1.8.0] - 2026-12-25

Put a large library in order, and use collections as reading lists. Coming from 1.7, your data is kept, nobody has to sign in again, and a copy of the
old database is saved in `/data` first, as `panelglide-before-v31.db`.

- The admin can delete any title, not only uploaded ones. It goes to a trash with its files, can be put back, and is deleted for good after 30 days.
  What the app deleted before was gone at once. The folder must be mounted so that the app can write to it.
- Settings, Check-up: titles that are there twice or more, files that are gone or broken, and missing covers and details.
- More like this, on a title's page.
- Export saves your highlights and notes as a text file, and ⤓ in the library saves the list that is shown for a spreadsheet.
- Collections are reading lists: the end of a title leads to the next one in the collection, and Continue opens the first that is not finished.
  They can be shared with the other users, who see only the titles they may see. A profile says who may share.
- Collections can be made from the `.cbl` files of other apps, and saved as one. What is not in the library stays as a gap, and fills itself when it is added.
- Settings, Names changes the name of an author, a series or a publisher in all titles, also those added later. Check-up shows names that are spelled in different ways.
- Look up missing details for many titles at once, with Select in the library or from Check-up. Nothing is saved until you accept it in Settings, Look-up.
- Download, then With details, gives a copy of a title that has the details in it. The admin can save those of a whole library as `metadata.opf` files.

## [1.7.0] - 2026-12-25

Look up a word in a book, give authors a photo and a short text, and read with more comfort. Coming from 1.6, your data is kept, nobody has to sign in
again, and a copy of the old database is saved in `/data` first, as `panelglide-before-v29.db`.

- An author's page can have a photo, the years of their life and a short text, and the list of authors shows the photo. Whoever may edit details can
  write them, or look the author up in Wikipedia and Open Library. The admin turns that on in Settings, Match, and can look up all authors at once.
  Only the author's name is sent.
- Select a word in an English book for its meaning. The dictionary is part of the app, so no word leaves your server. The image is about 20 MB larger.
- When you come back to a comic or a book after 30 days, the app asks whether to go on or start over. Settings, Reading can switch that off.
- "Do not save this time", under ⋮ in the reader, lets you look around without moving your place.
- Under ⋮ in the reader: Brightness, and "Trim white margins" for whole pages of a comic.
- Home and End go to the first and last page, and ? lists the keys.
- Without Docker, stopping the app also ends the process that finds panels. It kept running before.
- A setting that must be a number, such as `PANELGLIDE_THREADS`, is named when it is not one, instead of an error of Python.

## [1.6.0] - 2026-12-24

Find comics by more of what is known about them, look back at what you read, and choose or make the look of the app, the same on all your devices.
Coming from 1.5, your data is kept, nobody has to sign in again, and a copy of the old database is saved in `/data` first, as
`panelglide-before-v28.db`.

- Comics have characters, teams, story arcs, a language and an ISBN, read from `ComicInfo.xml`, Calibre and EPUB files. Match finds them too, and
  Edit details can change them. On a comic's page each leads to the others that share it.
- More filters: those above, from one year to another, when you last read it, and your own columns of Calibre. Only the admin sees those
  columns, until they are opened to everyone in Settings, Libraries.
- Filters can be saved under a name, and be a shelf on Home. They follow you to every device.
- A yes or no column of Calibre, such as Read, can mark its titles as finished for the admin, in Settings, Libraries.
- Reading history: a title's page shows when you started and finished it, each time, and how long you read on which days. Reading history in Stats
  lists what you read day by day. Each user sees only their own, and what was read before the update is there too.
- Authors can be sorted by last name, and titles of one year by their full date.
- A comic's page links to Goodreads and to the web page that its file names.
- Match looks for the ISBN first in Google Books.
- Three more looks: Daylight, Midnight and Newsprint. The app can also follow the light and dark mode of your device, with a look for each.
- You can make a look of your own from four colors, and pass it on as a line of text. Colors that are hard to read cannot be saved.
- The look, how comics open, and how books look now go with your account, so they are the same on every device. After the update, the first device
  with choices of its own gives them to your account. One that was set up another way keeps its own, until you switch off "Use other settings
  on this device" in Settings, Reading.
- "Always this view for this series", under ⋮ in the reader, keeps a view for one series, or for one comic without a series.
- The first scan after the update reads the details of every file again, so it takes longer than usual.

## [1.5.0] - 2026-12-24

Your library in other apps, with KOReader keeping your place, a Scroll view for comic strips, and more pages split into panels. Coming
from 1.4, your data is kept, nobody has to sign in again, and a copy of the old database is saved in `/data` first, as
`panelglide-before-v26.db`.

- Scroll, a new choice under View in the reader, has the pages of a comic below each other. Comics that are mostly wide strips, like those in
  a newspaper, open this way by themselves, except on an upright phone. They
  have only Panels and Scroll to choose from, and Settings, Reading has a choice of its own for them, Strips.
- In Scroll, a double tap on a panel opens the page panel to panel, starting there. A double tap in the middle of the screen goes back.
- On an upright phone, Back and Next in the reader of comics are arrows, so that the controls still fit in two rows.
- Fix panels has its own button at the top right of the reader, for the page you are on, instead of being in the ⋮ menu.
- Users whom the admin lets fix panels can now also find the panels of a single comic, or find them again, on its page. This comes with the
  right they already have. Whole libraries stay with the admin.
- The panel finder splits more pages by itself: where neither of its two models is sure of the whole page, it joins the panels that each is
  sure of. Newspaper strips with a title across the top gain most. For comics that are already done, press Find panels again.
- The Split more pages switch is gone. The slider, How sure the finder must be, now always decides which pages go panel to panel, in new comics
  and in those already done. It starts at 85%, so a library where the switch was off can split some more pages now: set it to 90% for the fewest.
- Rescan also finds the panels again of comics from before version 1.4, once, so that they follow the slider. It replaces the button for that.
- Other apps can open your library: e-readers and comic apps that know OPDS, such as KOReader, can browse and search it, download files, and read
  comics page by page. Each uses a key, which you make in Settings, Account, Other apps, instead of your password.
- KOReader can keep your place in PanelGlide, in books and in comics, so that you go on where you stopped, here and there.
- A REST API for your own scripts and other services, described in [API.md](https://github.com/rgathub/panelglide/blob/main/API.md) and as an OpenAPI (Swagger) file.
- Messages about a comic that cannot be read no longer name folders of the server.

## [1.4.0] - 2026-12-24

More say over the panel finder: for a single comic, for pages it is not sure of, and a better start when you fix panels by hand. Coming
from 1.3, your data is kept, nobody has to sign in again, and a copy of the old database is saved in `/data` first, as
`panelglide-before-v25.db`.

- Find panels, on the page of a comic, finds the panels of just that comic, also while the panel finder is off for its library. For the admin.
- Fix panels starts from the panels that were found when a page is shown whole because the finder was not sure of them, instead of an
  empty page. For a comic that is already done, press the new Find panels again on its page first.
- Find panels again, on the page of every comic that is done, finds its panels anew, whether the panel finder is on or off for its library.
  The panels from before are used until the new ones are ready, and stay if that fails. The ones you corrected by hand are kept. For the admin.
- Split more pages, for each library in Settings, Panel finder, also goes panel to panel on pages where the finder is not quite sure. It is off
  at first, and a slider sets how sure the finder must be, from 70 to 90%. Comics that are already done need their panels found again once,
  which a button there does for the whole library.

## [1.3.0] - 2026-12-23

Star ratings, and much more for books: search, highlights, found chapters and reading without a connection. Coming from 1.2,
your data is kept, nobody has to sign in again, and a copy of the old database is saved in `/data` first, as `panelglide-before-v24.db`.

- Find chapters, for books without a contents table or with a poor one: on the book's page, under Contents in the reader, or for a whole
  library in Settings, Libraries. The table is kept in the app, your files stay as they are, and it can be removed.
- Search in a book, with the button or the / key.
- Highlights in books, in four colors, with notes. Each user has their own, listed on the book's page and in Bookmarks.
- Keep on this device works for books too, with search and highlights while there is no connection.
- Star ratings: rate comics and books from 1 to 5, on their page, at the end of reading, or several at once with Select. Each user has their
  own. Until you rate one, the rating from Calibre or `ComicInfo.xml` shows. Sort and filter the library by rating, and see your highest of the
  year in Stats. The first scan after the update reads the ratings in your files, which takes a few minutes with thousands of books.
- Books: justified text, and four more fonts: Literata, Lora, Atkinson Hyperlegible and OpenDyslexic.
- Each library in Settings, Libraries has a Rescan button, for new files and for changed details. Choose there how often all are scanned: from every hour to never.
- Edit details, Files shows small versions of the pictures in the folder, such as the cover.
- EPUBs that were left out of a library, such as damaged ones, can be forgotten, one or all, so that they are no longer listed.
- Large libraries: Home and the lists show that they are loading, the filter finds authors, genres and publishers by typing, and Authors can be
  sorted and opened at a letter.
- Edit details asks before it closes over a made cover or ticked matches that are not applied, and says when it has saved.
- The reader's controls no longer cover text or a whole page, and pictures in books keep their shape.
- Stats counts books, and names the months and weekdays of the past year.
- The progress of a book is the reader's own everywhere, by the length of its text, and its page and bookmarks name the chapter as Contents does,
  also for chapters that were found. Before, the files in the EPUB were counted.
- Fixed: the panel finder stopped at file names in some scripts, chapters had the name of another one, and grouped series had wide gaps.

## [1.2.0] - 2026-12-23

EPUB comics and books, and two pages side by side. Coming from 1.1, your data is kept, nobody has to sign in
again, and a copy of the old database is saved in `/data` first, as `panelglide-before-v21.db`.

- EPUBs that are in your libraries' folders already are added by the first scan. With thousands of books it takes a
  few minutes.
- Comics in EPUB files, with panels, covers and uploads like CBZ. A scan tells them from books by what is inside.
  Wrong about one? Change it in Edit details. Settings, Libraries lists the EPUBs that cannot be opened, and why.
- Books in EPUB files, from the folders and from uploads. A book has authors, and no artists. They open as text, as
  pages or as a scroll, with contents, footnotes, bookmarks, text size, font, spacing, margins and light, sepia or dark
  paper.
- Libraries with tens of thousands of titles open much faster.
- A scan goes on when folders are moved meanwhile, as Calibre does, and says so. A problem in the panel finder links to
  its library in Settings, Libraries, where "Look again" starts a new scan.
- Two pages side by side, in the reader's View and under Settings, Reading. The cover and wide pictures stand alone, manga
  runs right to left, and "Shift pages by one" corrects the pairs of a comic. An upright phone shows one page.
- Closing a comic in its last tenth, with 5 pages or fewer left, counts it as finished. "Keep my place" on its page
  undoes that, and each user can switch it off under Settings, Reading.
- Download, on a comic's page, saves its original file. The admin decides who else may, in each profile; it is off at first.
- Account lists the devices you are signed in on, and signs out one or all others. Comics kept on such a device are
  removed when it next connects.
- The version is at the bottom of the menu, and the admin sees "Update" there when a newer release is on GitHub. The
  server asks GitHub for that twice a day; `PANELGLIDE_UPDATE_CHECK=off` stops it.
- − and + in the library change the size of covers, on each device.

## [1.1.0] - 2026-12-22

Make covers, see a comic's files, and clearer screens. Coming from 1.0, your data is kept, and a copy of the
old database is saved in `/data` first.

- Make a cover, in Edit details: from a page or one of its panels, in four styles, with the title, number and author.
  Your comic files are not changed, and "Use the found cover" undoes it.
- Files, a new tab in Edit details: the files in the comic's folder, or those named like the comic where several share one. The admin can delete supporting files there, such as
  a cover or notes, but never a comic or what could be a book. A comic keeps its details without `metadata.opf`. Mounted with `:ro`, nothing can be deleted.
- A series, author or genre is no longer there twice when its accents are stored in two ways in your files.
  Updating mends what is there already.
- Clearer screens. Under a cover is its author, and a state only when something is wrong or going on. Wide covers, such as
  comic strips, have more room, and their buttons stay inside. Search suggestions have covers. The Cover tab shows the
  cover. A series has its rarer buttons in a menu, and so has the reader, where "Fix panels" and the reading direction are
  now. The reader says when a comic's panels are not found yet. Stats no longer count unknown pages as none.
- On a phone, authors and series are two in a row, the reader's controls are lower, and search results stay on the screen.
- In Settings, Panel finder, "Scan" is now "Look for new comics", which is what it does.
- Home leaves out Discover while all of it is on Recently added.
- Search finds letters that are not on every keyboard: "lodz" finds "Łódź", "strasse" finds "Straße", and "12" finds
  "１２".

## [1.0.1] - 2026-12-22

- Security: a `ComicInfo.xml` or `metadata.opf` with a `DOCTYPE` or a very long namespace is not read, whatever its
  encoding. With these a small file could make the app use far more memory than its size. Before, namespaces, files in
  UTF-16, and a `metadata.opf` found by a scan were not checked for this.

## [1.0.0] - 2026-12-22

The first stable release. Coming from 0.4.0, the library, the reader, editing and uploads have all
grown.

### Upgrading from 0.4

- Pull the new image and start it. Your libraries, corrections and what was read are kept, and a
  copy of the old database is saved in `/data` first. The README says how to go back.
- The first scan opens every file once, to look for a `ComicInfo.xml`. It can take a while.
- The panel finder now has a switch for each library. It stays on where it was running; new
  libraries start with it off.

### Reading

- Bookmarks: mark a panel with Bookmark or the B key, with a note if you like. They are on the page
  slider, on the comic's page, and all together under Bookmarks.
- Offline reading: keep a comic on a device and read it without a connection. Your place, reading
  time and bookmarks are sent once the server is back. Browsers allow this only at an https address.
- A phone on its side has its own layout.
- "Read from beginning" shows whenever "Continue reading" does.

### Home and library

- Covers are shown whole, in the shape of their picture, and stand on the shelf.
- Covers have buttons to select, edit and read, and a menu for the rest. On a phone the menu has
  them all, and pressing and holding a cover starts selecting.
- Select works on Home, in the Library, and on the page of a series, an author or a collection, for
  everyone: mark several comics as finished or unread, or add them to a collection.
- Home has New in series, a better Discover, and lets you hide a comic or a series.
- Series show how many volumes you have read, and can be sorted, filtered and marked as a whole.
- Library takes several filters at once, with new ones for missing details and decade, and more
  ways to sort.
- Genres show among a comic's tags. Genres never decide what a user sees; of the tags, only your own
  do.
- Your year in Stats: what you finished, your reading time by month, and your top series, authors
  and genres, which you can save as a picture.
- The Wood look, under Settings, Reading: a wall of boards with a shelf under each row of covers.
- A comic's page uses the whole width of the window.
- Stats, Upload, Settings and your account are buttons at the top right.

### Details and uploads

- Details are read from the `ComicInfo.xml` inside a CBZ or CBR, with what each creator did, before
  Calibre's `metadata.opf`.
- Edit details is a window with tabs, names with their roles, a cover from a link, arrows to the
  previous and next comic, and a grid for several comics.
- Match looks up details and covers at Google Books, Comic Vine or Metron. Each needs your own free
  key or account; the README shows how to set it.
- Uploads: a card for each comic to check before it is sent, whole folders, and the `cover.jpg` and
  `metadata.opf` that belong to a comic. Each comic gets its own folder, `Author/Series/Title`.

### Running it

- Age ratings: rate comics or series, and give a user an age limit. Comics without a rating stay
  hidden from someone with a limit, unless you allow them. The AgeRating in a `ComicInfo.xml` counts
  until you set your own.
- Settings is a menu with a page for each part.
- The panel finder is switched on and off, and a scan started, for each library on its own.
- Rename, merge or remove a genre in Settings, under Tags. Undo brings back what the files say.
- A folder with a file named `.ignore` is skipped by scans, with all that is in it.
- Clear missing comics takes comics whose files are gone off the lists. What was read comes back
  with the same file.

### Fixed

- A comic marked as unread stays unread when a device that was without a connection sends its older
  place, and no longer offers Continue reading.
- Reading time counts once when the connection drops while it is saved.
- A comic with damaged details, an unknown text encoding or an impossible cover page stopped the
  scan of its library.
- Search finds words from their start, so "son" no longer finds "Davidson".
- Closing the reader after Read next shows the page of the volume you were reading.

### Security

- A small CBZ made to unpack to gigabytes can no longer use up the server's memory.
- Released images have signed build provenance; the README shows how to check it. They are built and
  tested with a read-only token and published by a separate job.
- The images are built from pinned base images and Python packages, and the parsers are fuzzed.

### Project

- Compose files, `ARCHITECTURE.md` and `THIRD_PARTY_NOTICES.md`, a contributing guide, a code of
  conduct, a security policy, and issue and pull request templates.

### Images

- NVIDIA: `ghcr.io/rgathub/panelglide:1.0.0-cuda`
- Intel GPU or CPU: `ghcr.io/rgathub/panelglide:1.0.0`

## [0.4.0] - 2026-12-21

- Each folder in the comics mount is a library. Add a library by choosing a
  folder or making a new one.
- An open app reloads itself after an update, when nothing is lost.

## [0.3.0] - 2026-12-19

- Several users, each signing in by name, with tags that decide which comics
  they see, and several libraries.
- Images are published only for a new version.

## [0.2.0] - 2026-12-19

- Comic scanner, panel finder, API and status page.
- Comic details, reading places, series and Home shelves.
- The web app with the panel-to-panel reader.
