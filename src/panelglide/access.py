"""Which comics a user may see. Everything that shows comics to a person goes through `rule`."""
import re

from .accounts import ADMIN

TAGGED = "SELECT t.comic_id FROM tagged t JOIN user_tags u ON u.tag_id=t.tag_id WHERE u.user_id=?"
COUNTED = r" \((?:[2-9]|[1-9]\d{1,2})\)"      # what an upload adds to a name that is taken. Not a year
AGE = "coalesce(c.age_set, c.age)"       # nothing without a rating, which is not within any limit


def file_name(comic, user):
    """The name of a comic's file. "Name (2)" of an upload only for who sees all titles: it tells that there is another, which can be hidden."""
    name = comic["path"].rsplit("/", 1)[-1]
    return name if not comic["uploaded"] or not limited(user) else re.sub(rf"{COUNTED}(?=\.[^.]+$)", "", name)


def limited(user):
    """Whether there can be comics that this user does not see."""
    return user["id"] != ADMIN and not (user["all_libraries"] and user["tag_access"] == "all" and user["age_limit"] is None)


def rule(user, library=None, deleted=False):
    """An SQL condition on `comics c`, and its values. With `library`, only the comics of that one.

    Comics the admin deleted are left out. For what was read, `deleted` keeps them."""
    conditions, values = ["c.library IN (SELECT id FROM libraries WHERE removed=0)"], []
    if not deleted:
        conditions.append("c.missing<2")
    if library is not None:
        conditions.append("c.library=?")
        values.append(library)
    if user["id"] != ADMIN:
        if not user["all_libraries"]:
            conditions.append("c.library IN (SELECT library_id FROM user_libraries WHERE user_id=?)")
            values.append(user["id"])
        if user["tag_access"] == "except":
            conditions.append(f"c.id NOT IN ({TAGGED})")
            values.append(user["id"])
        elif user["tag_access"] != "all":       # "only", and whatever else it could be
            conditions.append(f"c.id IN ({TAGGED})")
            values.append(user["id"])
        if user["age_limit"] is not None:
            conditions.append(f"({AGE}<=?{f' OR {AGE} IS NULL' if user['unrated'] else ''})")
            values.append(user["age_limit"])
    return " AND ".join(conditions), values
