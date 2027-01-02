import type { Own as Look } from "./looks";
import type { Opening } from "./settings";
import type { Traveled } from "./travel";
export type Direction = "ltr" | "rtl";
export type Box = { x: number; y: number; w: number; h: number; /** How large it is shown, where that does not follow from its size. */ scale?: number };
/** A piece of a magazine’s page between its gaps, such as a column. */
export type Piece = Box & { text?: boolean };
export type Spot = { page: number; panel: number; /** Of a book: how far in all its text, from 0 to 1. */ share?: number | null; /** And the last paragraph that begins on the screen. */ upto?: number; /** Kept in place of having finished by closing it near the end. */ undo?: boolean };

export type Comic = {
  id: string; /** A book has text, and its chapters are its pages. */ kind: "comic" | "book"; /** A comic by its kind, but without panels. */ magazine?: boolean; title: string; authors: string[]; series: string; /** As it is on this comic. The series has the spelling of most. */ series_spelled: string; series_key: string; series_index: number | null;
  position: number; direction: Direction; state: "queued" | "processing" | "done" | "failed"; missing: boolean;
  error: string; page_count: number; pages_done: number; unsure_pages: number; publisher: string; year: number | null;
  library: string; genres: string[]; /** The tags of its file or of Calibre, when it has some. They decide nothing. */ labels?: string[]; /** The admin's own, by id. Empty for everyone else. */ tags: string[]; added: number; /** Of its file, in bytes. */ size: number; /** The details it is without. */ lacks: string[]; cover_version: string; place: Spot | null; started: number | null;
  finished: number | null; updated: number | null; /** How its series opens for this user, or it, if there is no series. */ opens?: Opening;
  /** This user hid it, or its series, from what Home continues, and has not read on since. */ hidden: boolean; series_hidden: boolean;
  /** The youngest it is for, if it has a rating. */ age: number | null; /** What its file says. */ age_file: number | null; /** By the admin, not by its file. */ rated: boolean;
  /** These are only there when it has some. `sorts`: how names of its authors sort, where that is not by the last word. `published`: the date, when more than the year is known. */
  characters?: string[]; teams?: string[]; arcs?: string[]; language?: string; published?: string; sorts?: Record<string, string>; /** One's own columns of Calibre. */ own?: Record<string, Own>;
  /** This user's own, from 1 to 5. */ stars: number | null; /** What its file says, also parts of one. */ stars_file: number | null;
};

export type Own = boolean | number | string | string[];
/** `view` is what the library showed when it was saved. */
export type SavedFilter = { id: string; name: string; library: string; home: boolean; view: { filters: { kind: string; value: string }[]; sort: string; descending: boolean; grouped: boolean } };

export type Stop = { page: number; width: number | null; height: number | null; box: Box | null };
export type Shelf = { name: string; comics: (Comic & { stop?: Stop })[] };
/** A page of a comic that is not processed yet has only a name. */
export type Page = { name: string; width?: number; height?: number; mode?: "panels" | "full"; panels?: Box[]; corrected?: boolean;
  /** Boxes found on a page that is shown whole because they are unsure. */
  maybe?: Box[];
  /** In a magazine: what guides through the page, and its columns or panels in order. "" where nothing does. */
  flow?: "columns" | "panels" | ""; boxes?: Piece[] };
export type OpenComic = Comic & { isbn: string; /** Its numbers elsewhere, such as at Goodreads. */ ids?: Record<string, string>; web?: string; /** Of issues in its series. */ count?: number; /** Its place in each story arc. */ arc_numbers?: Record<string, string>; /** Of the file. */ version: string; /** Its file came through the browser, so it can be deleted. */ uploaded: boolean; description: string; /** What each author did, by name, from ComicInfo.xml. */ roles: Record<string, string[]>; pages: Page[]; next: string | null; bookmarks: Mark[]; highlights: Light[];
  /** How far its columns are. Null for what is no magazine, and where nobody wants them. */ guided?: { state: "waiting" | "processing" | "done" | "failed"; done: number; count: number; error: string } | null;
  /** Its panels are looked for: in its library, or because someone asked for this one. */ finding: boolean; /** Why the panel finder did not start, for those who may fix panels. */ finder_problem: string | null };
/** A bookmark of this user. */
export type Mark = Spot & { note: string; created: number };
export const COLORS = ["yellow", "green", "blue", "pink"] as const;
/** A highlight of this user in a book. It starts and ends at letters of the chapter, and `panel` is the paragraph it starts in. */
export type Light = { id: string; chapter: number; panel: number; start: number; end: number; text: string; color: (typeof COLORS)[number]; note: string; created: number };

export type Values = {
  title: string; authors: string[]; series: string; series_index: number | null; publisher: string; year: number | null; genres: string[]; /** Tags of the file. */ labels: string[]; description: string;
  /** What each author did: pairs of name and role. */
  roles: [string, string][];
  characters: string[]; teams: string[]; /** Story arcs. */ arcs: string[]; /** A code, such as "en". */ language: string; isbn: string;
};
export type Field = keyof Values;
/** A provider of details, as the admin set it up. */
export type Provider = { id: string; name: string; ready: boolean; needs: string[]; on: boolean };
/** What a provider found. `full` is false when `match/<provider>/<id>` has more. */
export type Result = Omit<Values, "roles" | "labels"> & { /** The websites have genres only. */ labels?: string[]; provider: string; id: string; roles: [string, string][]; cover: string | null; full: boolean };
/** `found` is what the scan found for the fields that were corrected. `version` is of the file. */
export type Details = { kind: Comic["kind"]; magazine: boolean; /** These are a comic or a book, others a comic or a magazine. */ epub: boolean; values: Values; found: Partial<Values>; cover_page: number | null; /** An uploaded picture, which comes before the page. */ own_cover: boolean; pages: number; version: string; /** Where the details were looked up the last time. */ matched: { name: string; at: number } | null };

/** `modified` is in milliseconds. Only an `other` file can be deleted. `unknown`: it could be a book. */
export type BesideFile = { name: string; kind: "comic" | "book" | "unknown" | "other"; size: number; modified: number; picture: boolean };
/** `shared`: other comics are in this folder too, so only files with the name of this one are listed. Only the admin is told. `problem`: why nothing can be deleted. */
export type BesideFiles = { folder: string; shared: boolean; files: BesideFile[]; problem: string | null };

type AuthorCredit = { by: string; license: string; license_link: string; link: string };
/** `photo`: its version, or nothing. `edited`: the words of the source were changed. `lookup`: authors can be looked up. */
export type AuthorInfo = { text: string; years: string; photo: string; source: string; link: string; credit: AuthorCredit | null; edited: boolean; lookup: boolean };
/** `names`: one of the titles that is named there. */
export type AuthorFound = { provider: "wikipedia" | "openlibrary"; id: string; name: string; description: string; years: string; text: string; link: string; photo: (AuthorCredit & { url: string }) | null; names: string | null };
export type Me = { /** What goes with the account, see travel.ts. */ settings: Traveled; looks: (Look & { id: string })[];  id: string; name: string; admin: boolean; fix: boolean; edit: boolean; /** Comes after the last panel of a page. */ whole_page: boolean; /** Closing a comic on its last pages finishes it. */ near_end: boolean; download: boolean; /** Collections, with the other users. */ share: boolean; /** How scans and the panel finder go. */ watch: boolean; /** To one of the libraries at least, now. */ upload: boolean; must_change: boolean; version: string; /** Languages that the admin added, and which version of their texts. An older server says nothing. */ languages?: Record<string, string>; /** For the admin: the release that is newer. */ update: { version: string; url: string } | null; libraries: { id: string; name: string; upload: boolean }[] };
export type User = {
  id: string; name: string; /** The main one, or one that they made. */ admin: boolean; disabled: boolean; fix: boolean; edit: boolean; upload: boolean; download: boolean; share: boolean; watch: boolean; all_libraries: boolean; libraries: string[];
  tag_access: "all" | "only" | "except"; tags: string[]; /** How many they can see. */ comics: number;
  /** The oldest rating they see. */ age_limit: number | null; /** Also what has no rating. */ unrated: boolean; /** Hidden only because it has none. */ without_rating: number;
};
/** Where this user is signed in. `device` is empty and `used` nothing when it is not known. */
export type Device = { id: string; device: string; used: number | null; current: boolean };
/** A key for another app. Its text is only known when it is made. */
export type Key = { id: string; name: string; created: number; expires: number | null; used: number | null; /** Whether it manages the library too. */ admin: boolean };
export type Tag = { id: string; name: string; comics: number; users: string[] };
/** All genres and tags of the files, and those the admin gave another name, or none to leave them out. */
export type Genres = { genres: string[]; /** Those that are a genre and a tag, in any library. */ both: string[]; changed: { genre: string; name: string }[] };
/** Who sees a column of Calibre. */
export type Seen = "admins" | "everyone" | "nobody";
export type Libraries = {
  libraries: { id: string; name: string; folder: string; comics: number; /** Comics whose files are gone. */ missing: number; /** Folders with a file named .ignore, at the last scan. */ skipped: number; books: number; /** Panels are looked for in it. */ finding: boolean; /** EPUBs that are not in it. */ left_out: number; /** It takes uploads. */ upload: boolean; /** Or it will be soon. */ scanning: boolean; /** After another library. */ in_line: boolean; error: string | null;
    /** Looking for the chapters of its books, since the server started. */ chapters: { active: boolean; done: number; of: number; made: number } | null;
    /** One's own of Calibre. `yes`: on how many it is ticked, if it is a yes or no. */ columns: { name: string; comics: number; yes: number | null; seen: Seen }[] }[];
  /** Folders in the comics folder that are not libraries yet. */
  available: string[];
  /** How often all are scanned. 0 is only when the app starts. */
  scan_hours: number;
  /** In megapixels. Larger ones are not read. */
  largest_page: number;
  /** The app may make folders in the comics folder. */
  writable: boolean;
};

/** The EPUBs that are not in a library. There can be thousands, so `files` has only the first. */
export type LeftOut = { counts: Partial<Record<"locked" | "broken" | "twin", number>>; found: number; files: { path: string; reason: "locked" | "broken" | "twin"; size: number }[] };

/** One of several copies of a title. */
export type Copy = Comic & { path: string; isbn: string; published: string; language: string };
type Place = { id: string; title: string; library: string; path: string };
/** `lacks`: how many titles are without each detail, by library. */
export type CheckUp = { twice: Copy[][]; gone: Place[]; broken: { library: string; path: string; size: number }[]; failed: (Place & { error: string })[]; /** The number and the name of each page that could not be read. */ pages: (Place & { pages: [number, string][] })[]; /** Magazines without theirs. */ columns: (Place & { error: string })[]; lacks: Record<string, Record<string, number>>; spelled: Spelled[] };
/** How far the look-up of many titles is. `until`: when a provider that had enough is asked again, in seconds. */
export type LookedUp = { running: boolean; waiting: number; sure: number; unsure: number; none: number; failed: number; problem: string; until: number | null };
/** What was found for a title. `wanted`: what was looked for. */
export type Suggestion = { id: string; title: string; sure: boolean; wanted: (Field | "cover")[]; results: Result[]; now: Values & { cover: boolean } };
export type NameKind = "authors" | "series" | "publishers";
/** One name in several spellings, the most used first. `library`: only for a series, as in `Names`. */
export type Spelled = { kind: NameKind; library: string; names: { name: string; comics: number }[] };
/** All names of a kind, and those the admin gave another one. */
export type Names = { names: { name: string; library: string; comics: number }[]; changed: { name: string; now: string; library: string }[] };

/** What would go to the trash. `problem`: why this one cannot. */
export type ToTrash = { titles: { id: string | null; title: string; files: { name: string; size: number }[]; problem: string | null }[]; size: number; calibre: boolean };
/** `left`: its days, or null for one that is not deleted by itself. */
export type InTrash = { titles: { key: string; title: string; library: string; size: number; deleted: number; files: string[]; left: number | null; problem: string | null }[]; size: number };

/** A title of a reading list that is not in the library. `at`: how many titles come before it. */
export type Gap = { id: number; series: string; number: string; volume: string; year: string; at: number };
/** `owner`: whose it is, or null for one's own. `gaps` are only told to the owner. */
export type Collection = { id: string; name: string; comics: string[]; shared: boolean; owner: string | null; /** The one all its titles are of. None as long as no title decided it. */ library: string | null; gaps: Gap[] };
/** A reading list from a file. `comics`: the titles each entry can be, the most likely first. */
export type ReadList = { name: string; entries: { series: string; number: string; volume: string; year: string; state: "sure" | "unsure" | "missing"; comics: string[] }[] };
/** What a file with panels of another PanelGlide is for. */
export type PanelFile = { id: string; entries: { entry: number; title: string; series: string; number: number | null; state: "ready" | "same" | "unsure" | "missing" | "double" | "broken";
  comics: { id: string; title: string; pages: number; of: number; changes: number; corrected: number; kept: number;
    /** In the file, if it is another one here. */ direction: "ltr" | "rtl" | null; /** Whether the one here is not what its own files say, as when somebody chose it. */ chosen: boolean }[] }[] };
export type Day = { day: string; seconds: number; pages: number };
/** When one title was read, the last first. `marked`: a column of Calibre said that it was read, but not when. */
export type TitlePast = { started: string | null; finishes: number[]; marked: boolean; days: Day[] };
/** Some days of reading, the last first. `next` asks for the days before them. */
/** What someone changed. `about` is a name, of the first if there are several. */
export type Entry = { id: number; at: number; action: string; who: string | null; key: string | null; about: string | null; count: number; place: string | null };
export type Activity = { entries: Entry[]; next: number | null };
export type Past = { days: { day: string; titles: { id: string; title: string; cover_version: string; /** By the admin. */ deleted: boolean; seconds: number; pages: number; finished: boolean }[] }[]; next: string | null };
export type Stats = {
  /** With the books and magazines. */ comics: number; books: number; magazines: number; pages: number; /** Comics whose pages are known. */ counted: number; bytes: number; series: number; authors: number; today: string; days: Day[];
  top_genres: [string, number][]; top_tags: [string, number][]; top_authors: [string, number][];
  finished: { all: number; year: number }; run: { now: number; longest: number };
};

/** This user's reading in one year, in all libraries. */
export type Year = {
  year: number; years: number[]; seconds: number; pages: number; days: number; run: number; /** Seconds, from January. */ months: number[]; finished: number;
  covers: Pick<Comic, "id" | "title" | "cover_version">[]; top_series: [string, number][]; top_authors: [string, number][]; top_genres: [string, number][]; top_tags: [string, number][];
  /** The highest that this user gave in it. */ rated: (Pick<Comic, "id" | "title" | "cover_version"> & { stars: number })[];
};

export type Status = {
  /** `running` while panels are looked for in it. */
  /** `sure`: how sure the finder must be of a page to split it, in percent. `older`: comics that another finder did, or an older version of this one. `later`: those that a Rescan without panels found. */
  libraries: { id: string; name: string; running: boolean; sure: number; older: number; later: number; counts: Partial<Record<Comic["state"], number>>; missing: number; scanning: boolean;
    /** Its magazines: whether columns are looked for, how many have them, and how sure PanelGlide’s own model must be of a comic page in them. */ guided: { running: boolean; done: number; count: number; sure: number }; /** Its comics wait for its folder, which is not there. */ away?: boolean; /** It is scanned after another library. */ in_line: boolean; /** For the admin. */ error: string | null }[];
  /** The one comic that is worked on now, of all libraries. */
  current: (Pick<Comic, "id" | "title" | "page_count" | "pages_done"> & { library: string }) | null; pages_per_minute: number | null;
  worker: { device?: string; warning?: string } | null;
  /** The same for the model that finds columns in magazines. */ guide: { device?: string; warning?: string } | null;
  /** How low and high `sure` can be set for the chosen finder. */ least: number; most: number;
  /** For the admin. `missing`: model files that are not in the models folder. `with_app`: its model comes with the app. */
  finders: { id: "own" | "pair"; chosen: boolean; missing: string[]; with_app: boolean }[] | null;
};
/** The optional model for magazines. `done` and `size` in bytes. */
export type Layout = { state: "missing" | "downloading" | "ready" | "wrong"; done: number; size: number; /** Whether the models folder can be written to. */ writable: boolean; problem: string };
