export type Direction = "ltr" | "rtl";
export type Box = { x: number; y: number; w: number; h: number };
export type Spot = { page: number; panel: number };

export type Comic = {
  id: string; title: string; authors: string[]; series: string; series_key: string; series_index: number | null;
  position: number; direction: Direction; state: "queued" | "processing" | "done" | "failed"; missing: boolean;
  error: string; page_count: number; pages_done: number; unsure_pages: number; publisher: string; year: number | null;
  tags: string[]; added: number; cover_version: string; place: Spot | null; started: number | null;
  finished: number | null; updated: number | null;
};

export type Stop = { page: number; width: number | null; height: number | null; box: Box | null };
export type Shelf = { name: string; comics: (Comic & { stop?: Stop })[] };
/** A page of a comic that is not processed yet has only a name. */
export type Page = { name: string; width?: number; height?: number; mode?: "panels" | "full"; panels?: Box[]; corrected?: boolean };
export type OpenComic = Comic & { /** Of the file. */ version: string; description: string; pages: Page[]; next: string | null };

export type Collection = { id: string; name: string; comics: string[] };
export type Day = { day: string; seconds: number; pages: number };
export type Stats = {
  comics: number; pages: number; bytes: number; series: number; authors: number; today: string; days: Day[];
  top_genres: [string, number][]; top_authors: [string, number][];
  finished: { all: number; year: number }; run: { now: number; longest: number };
};

export type Status = {
  running: boolean; counts: Partial<Record<Comic["state"], number>>; missing: number;
  current: Pick<Comic, "id" | "title" | "page_count" | "pages_done"> | null; pages_per_minute: number | null;
  worker: { device?: string; warning?: string } | null;
  scan: { active: boolean; error?: string | null } | null;
};
