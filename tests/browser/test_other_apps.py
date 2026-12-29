"""Settings, Account, Other apps: the keys that e-readers and scripts use."""
import re

import httpx
import pytest
from screen import expect, sign_in, soon

pytestmark = pytest.mark.browser


@pytest.mark.parametrize("size", [(1440, 860), (390, 800)])
def test_a_key_from_making_to_removing(page, server, size):
    page.set_viewport_size(dict(zip(("width", "height"), size)))
    page.goto(f"{server.url}/#/settings/account")
    apps = page.locator("section", has=page.get_by_role("heading", name="Other apps"))
    expect(apps.get_by_label("Catalog (OPDS)")).to_have_value(f"{server.url}/opds")
    expect(apps.get_by_label("KOReader progress sync")).to_have_value(f"{server.url}/koreader")
    apps.get_by_role("button", name="New key").click()
    expect(apps.get_by_label("What is it for?")).to_be_focused()
    apps.get_by_label("What is it for?").fill("Kobo")
    apps.get_by_label("Stops working").select_option(label="After 90 days")
    apps.get_by_label("Your own password").fill("wrong")
    apps.get_by_role("button", name="Make the key").click()
    expect(apps.get_by_role("alert").filter(has_text="not right")).to_be_visible()
    page.problems.clear()       # the refusal
    apps.get_by_label("Your own password").fill("secret")
    apps.get_by_role("button", name="Make the key").click()
    shown = apps.get_by_label("Your new key")
    expect(shown).to_be_focused()
    key = shown.input_value()
    assert httpx.get(f"{server.url}/opds", auth=("admin", key)).status_code == 200
    apps.get_by_role("button", name="Show it as a QR code").click()
    expect(apps.get_by_role("img", name="QR code of the key")).to_be_visible()
    page.evaluate("document.execCommand = (what) => { window.copied = String(getSelection()) || document.activeElement.value; return what === 'copy' }; Object.defineProperty(navigator, 'clipboard', { value: undefined })")
    apps.get_by_role("button", name="Copy the key").click()
    expect(apps.get_by_text("Copied")).to_be_visible()
    assert soon(lambda: page.evaluate("copied") == key)
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    apps.get_by_role("button", name="Done").click()
    expect(shown).to_have_count(0)
    expect(apps.locator("li")).to_have_text(re.compile(r"^KoboLast used today. Stops on .*Remove"))
    page.reload()
    expect(apps.locator("li")).to_have_count(1)
    assert key not in page.content()
    apps.get_by_role("button", name="Remove Kobo").click()
    apps.get_by_role("button", name="Remove this key").click()
    expect(apps.locator("li")).to_have_count(0)
    assert httpx.get(f"{server.url}/opds", auth=("admin", key)).status_code == 401


def test_it_says_when_there_are_no_books_to_download(page, server):
    server.store.save_user(name="Kid", password="a longer one", tag_access="all")
    page.goto(f"{server.url}/#/settings/account")
    expect(page.get_by_role("heading", name="Other apps")).to_be_visible()
    expect(page.get_by_text("You may not download")).to_have_count(0)
    page.get_by_role("button", name="Sign out", exact=True).click()
    sign_in(page, "a longer one", "Kid")
    page.goto(f"{server.url}/#/settings/account")
    expect(page.get_by_text("You may not download")).to_be_visible()


def test_an_admin_key_is_for_an_agent(page, server):
    page.goto(f"{server.url}/#/settings/account")
    apps = page.locator("section", has=page.get_by_role("heading", name="Other apps"))
    apps.get_by_role("button", name="New key").click()
    apps.get_by_label("What is it for?").fill("Agent")
    expect(apps.get_by_label("Stops working")).to_have_value("")
    apps.get_by_label("What may it do?").select_option(label="Manage the library")
    expect(apps.get_by_text("For a script or an AI agent that you trust")).to_be_visible()
    expect(apps.get_by_label("Stops working")).to_have_value("90")
    apps.get_by_label("Your own password").fill("secret")
    apps.get_by_role("button", name="Make the key").click()
    key = apps.get_by_label("Your new key").input_value()
    headers = {"Authorization": f"Bearer {key}"}
    assert httpx.get(f"{server.url}/api/v1/state", headers=headers).status_code == 200
    assert httpx.get(f"{server.url}/opds", headers=headers).status_code == 403
    apps.get_by_role("button", name="Done").click()
    expect(apps.locator("li")).to_contain_text("Admin key.")
