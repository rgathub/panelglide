"""The databases of earlier versions, to upgrade."""


NEWER = tuple(f"ALTER TABLE comics DROP COLUMN {name}" for name in ("finder", "language", "isbn", "published", "sorts", "own", "more", "magazine")) + ("DROP TABLE columns", "ALTER TABLE libraries DROP COLUMN guided", "ALTER TABLE users DROP COLUMN share", "ALTER TABLE users DROP COLUMN watch", "ALTER TABLE users DROP COLUMN admin", "ALTER TABLE keys DROP COLUMN admin", "ALTER TABLE collections DROP COLUMN shared", "ALTER TABLE collections DROP COLUMN library")
TWENTYTHREE = (*NEWER, "ALTER TABLE comics DROP COLUMN stars", "ALTER TABLE comics DROP COLUMN splits",)
TWENTYTWO = (*TWENTYTHREE, "ALTER TABLE progress DROP COLUMN share", "ALTER TABLE progress DROP COLUMN upto")
TWENTYONE = (*TWENTYTWO, "DROP INDEX same_file", "DROP INDEX shelved", "ALTER TABLE comics DROP COLUMN kind")
TWENTY = (*TWENTYONE, "ALTER TABLE users DROP COLUMN download", "ALTER TABLE users DROP COLUMN near_end", "ALTER TABLE sessions DROP COLUMN id",
          "ALTER TABLE sessions DROP COLUMN device", "ALTER TABLE sessions DROP COLUMN used")
