# Changelog

## [Unreleased]

- Covers are shown whole, in the shape of their picture, and stand on the shelf. Those that are not
  shaped like a comic no longer have a blurred border.
- Match finds an issue on Comic Vine by its series and number when a search leaves it out.
- Match no longer offers to rename a comic to "TPB" or "Vol. 2", and searches a comic titled only
  "v01" together with its series.
- Fixed: a Match result without a cover drew an empty box over the logo, and Comic Vine's limit on
  searches was not explained.
- Match in Settings shows a provider as off while its key is missing, even if it was turned on before.
- The Wood look, under Settings, Reading, is on every screen: a wall of boards with a shelf under
  each row of covers in Home, Library, Series, Authors and Collections, and warm colors elsewhere.
- Fixed: the headings on an author's page lay over the top bar.
- Selected comics: Tags, Age rating and Collections open above the buttons, one at a time, and
  leave the covers in view on a phone. Escape closes what is open before it ends selecting.
- Edit details keeps its size between tabs, and its fields use the whole width.
- Search finds words from their start, so "son" no longer finds "Davidson".
- Group series sorts a series by its own name, not by that of its first comic.
- Closing the reader after Read next shows the page of the volume you were reading, when it
  was opened from a comic's page.
- A comic's page shows its genres once when it has none of your own tags.
- Fixed: the B key typed a "b" in the note of the new bookmark, and a wrong password stayed in
  its box when typing again.
- Fixed: a comic with damaged details, an unknown text encoding or an impossible cover page stopped
  the scan of its library.
- Security: a small CBZ made to unpack to gigabytes can no longer use up the server's memory.
- Security: released images have signed build provenance; the README shows how to check it. They
  are built and tested with a read-only token and published by a separate job.
- Security: the images are built from pinned base images and Python packages.
- Compose files, `ARCHITECTURE.md`, and `THIRD_PARTY_NOTICES.md`, which is also in the images.
- A comic marked as unread stays unread when another device that was without a connection sends
  its older place.
- Reading time counts once when the connection drops while it is saved.
- The panel finder has a switch for each library instead of Start and Pause, and says when new
  comics will wait because it is off.
- Stats, Upload, Settings and your account are buttons at the top right. On a phone they stay
  where they were.
- On a comic's page, the question before marking it as unread takes the place of the buttons,
  so it is not missed and Continue reading is gone at once.
- Library takes several filters at once, and has new ones for missing details and decade.
  It can be sorted by last read, date started or finished, page count, file size, or at random.
- Rename, merge or remove a genre in Settings, under Tags, for all comics and those added
  later. Undo brings back what the files say.
- A folder with a file named .ignore is skipped by scans, with all that is in it.
- Clear missing comics takes comics whose files are gone off the lists. What was read stays,
  and comes back with the same file.
- Bookmarks: mark a panel while reading with Bookmark or the B key, with a note if you like.
  They are ticks on the page slider, a list on the comic's page, and all together under
  Bookmarks. Each user has their own.
- Your year in Stats: what you finished, your reading time by month, and your top series,
  authors and genres of any year, which you can save as a picture.
- Offline reading: keep a comic on a device and read it without a connection. Your place,
  reading time and bookmarks are sent once the server is back. Browsers allow this only when
  PanelGlide is opened at an https address.
- A comic's page uses the whole width of the window, with a bigger cover and the description
  beside the facts.
- Age ratings: rate a comic, a series or the selected comics, and give a user an age limit.
  Comics without a rating stay hidden from someone with a limit, unless you allow them. The
  AgeRating in a ComicInfo.xml counts until you set your own. The first scan after the
  upgrade opens every file once to look for it.
- Hide a comic from Continue reading, or a series from Home, in the menu on its cover. It comes
  back when you read it again, or with Show on Home on its own page.
- Home has New in series: volumes that came after you began the series. Discover offers only
  comics without a series, and the first volume of series you have not begun.
- Series show how many volumes you have read, and can be sorted and filtered. A whole
  series can be marked as finished or unread on its page.
- Edit details has its previous and next arrows on either side of the window.
- The note that your comic files aren't changed is beside the Save buttons.
- A phone on its side has its own layout: a slim top bar, a narrow menu with every
  place in reach, smaller covers, and the reader's controls in one row.
- Covers have buttons on every page: select, edit, read, and a menu to read from the
  beginning, mark, collect, tag and match. On a phone the menu has them all, and
  pressing and holding a cover starts selecting.
- Select works on Home and on the pages of a series, an author and a collection too, and for everyone: mark
  several comics as finished or unread, or add them to a collection.
- Fixed in Match and covers from a link: IPv6 addresses that hold a private IPv4
  address are refused, a site's other addresses are tried when the first does not
  answer, Metron's pause no longer holds up the others, at most three covers load
  at once, old answers are forgotten, and long errors are cut.
- Fixed: the grid for several comics and the upload cards keep an author such as
  "Moore, Alan" as one name, in quotes, and roles find their author whatever the capitals.
- Genres show among a comic's tags and under Settings, Tags. Genres never
  decide what a user sees; of the tags, only your own do.
- "Read from beginning" shows whenever "Continue reading" does, also on page 1.
- Settings: a menu with a page for each part, instead of one long page.
- Fixed: the page to edit several comics was squeezed together. One uploaded comic
  now opens in the full Edit details window.
- Panel finder: start, pause and scan each library on its own. New libraries start
  paused.
- Uploads: a card for each comic to check before it is sent, whole folders, and
  the `cover.jpg` and `metadata.opf` that belong to a comic. Each comic gets its
  own folder, `Author/Series/Title`.
- Edit details is a window with tabs, name chips and roles, a cover from a link,
  a grid for several comics, and Match with Google Books, Comic Vine or Metron.
- Docs: contributing guide, code of conduct, security policy, issue and pull
  request templates, and this changelog. Dependabot keeps the actions, Python and
  web dependencies up to date, and a weekly audit checks them for known
  vulnerabilities.

## [0.4.0] - 2026-12-21

- Each folder in the comics mount is a library. Add a library by choosing a
  folder or making a new one.
- Titles, series and authors, with what each creator did, are read from the
  `ComicInfo.xml` inside a CBZ or CBR, before Calibre's `metadata.opf`.
- An open app reloads itself after an update, when nothing is lost.

## [0.3.0] - 2026-12-19

- Several users, each signing in by name, with tags that decide which comics
  they see, and several libraries.
- Images are published only for a new version.

## [0.2.0] - 2026-12-19

- Comic scanner, panel finder, API and status page.
- Comic details, reading places, series and Home shelves.
- The web app with the panel-to-panel reader.
