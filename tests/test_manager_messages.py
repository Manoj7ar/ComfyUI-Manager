"""The messages of the Manager show in its own message dialog, not in the error box of ComfyUI.

The cases run the shipped page code in Chromium with the stand-ins and the reset of the stylesheet of ComfyUI of
test_update_all_result.py; no ComfyUI server is used.
"""
# ruff: noqa: F811 -- the page fixture is imported by name and taken as an argument
import re
from collections import Counter, namedtuple

import pytest

from test_grid_highlight_escaping import browser  # noqa: F401 -- fixture
from test_update_all_result import EXTENSION, ERROR_COLOR, JS, REBOOT, UPDATED, finish, open_menu, page, sent_batch  # noqa: F401 -- fixture

MESSAGE = "#cm-message-dialog"
GIT_URL = "/v2/customnode/install/git_url"
PIP = "/v2/customnode/install/pip"
BATCH = "/v2/manager/queue/batch"
URL = "https://example.test/someone/pack"
GREEN = "rgb(0, 128, 0)"
PACKS = {
    "comfyui-broken": {"id": "comfyui-broken", "title": "Broken Pack", "state": "enabled", "import-fail": True,
                       "author": "someone", "description": "", "files": ["https://example.test/broken"],
                       "version": "1.0.0", "cnr_latest": "1.0.0"},
    "comfyui-loose": {"id": "comfyui-loose", "title": "Loose Pack", "state": "enabled", "invalid-installation": True,
                      "author": "someone", "description": "", "files": ["https://example.test/loose"],
                      "version": "1.0.0", "cnr_latest": "1.0.0"},
}


# the message dialog, the dialog of the result of Update All of #3710, and the error box of ComfyUI
BOXES = "#cm-message-dialog, #cm-update-result-dialog, .comfy-modal"


def message(page, text):
    """The box that shows `text` as a message of the Manager."""
    page.wait_for_function("""([boxes, text]) => [...document.querySelectorAll(boxes)]
        .some((box) => box.checkVisibility() && box.innerText.includes(text))""", arg=[BOXES, text], timeout=5000)
    assert page.evaluate("errors") == []
    return page.locator(BOXES).filter(visible=True).filter(has_text=text).first


def where(box):
    return box.evaluate("box => box.id ? '#' + box.id : '.' + box.className")


def color_of(box, text):
    return box.locator("*", has_text=text).last.evaluate("element => getComputedStyle(element).color")


def lines_from(box, first, count):
    """The lines of the message as they show, from the one that is `first`."""
    shown = [line.strip() for line in box.inner_text().splitlines() if line.strip()]
    return shown[shown.index(first):][:count]


def requested(page, path):
    return page.evaluate("requested.filter((request) => request.path == '%s').map((request) => request.body)" % path)


def answer(page, path, body, status=200):
    page.evaluate("([path, body, status]) => { window.answers[path] = body; (window.statuses ??= {})[path] = status; }",
                  [path, body, status])


def install_by_git_url(page, url):
    page.once("dialog", lambda dialog: dialog.accept(url))
    page.get_by_role("button", name="Install via Git URL", exact=True).click()


def install_pip(page, packages):
    page.once("dialog", lambda dialog: dialog.accept(packages))
    page.get_by_role("button", name="Install PIP packages", exact=True).click()


def restart_and_confirm(page, box):
    box.get_by_role("button", name="Restart", exact=True).click()
    page.get_by_text("Are you sure you'd like to reboot the server?").wait_for()
    page.get_by_role("button", name="Confirm").click()
    page.wait_for_function("requested.some((request) => request.method == 'POST' && request.path == '%s')" % REBOOT)


def open_custom_nodes_manager(page):
    answer(page, "/v2/customnode/getlist", {"channel": "default", "node_packs": PACKS})
    answer(page, "/v2/customnode/getmappings", {})
    page.get_by_role("button", name="Custom Nodes Manager", exact=True).click()
    page.locator(".cn-manager-grid .tg-body .tg-row").first.wait_for()


@pytest.mark.parametrize("install, shown, restart, body", [
    (lambda page: install_by_git_url(page, URL), f"'{URL}' is installed", "Restart ComfyUI to apply the installed custom node.",
     (GIT_URL, {"url": URL})),
    (lambda page: install_pip(page, "verify-package"), "PIP package installation is processed.", "Restart ComfyUI to apply the pip packages.",
     (PIP, {"packages": "verify-package"})),
], ids=["git-url", "pip"])
def test_restart_of_an_install_is_below_its_sentence_and_asks_for_the_restart(page, install, shown, restart, body):
    open_menu(page)
    install(page)

    box = message(page, shown)
    assert requested(page, body[0]) == [body[1]]
    assert restart in box.inner_text()
    assert box.locator("*", has_text=shown).last.locator("button").count() == 0
    assert where(box) == MESSAGE
    # the label of a button is one line
    assert box.locator(".cm-message-footer button").evaluate_all("""buttons => buttons.map((button) => {
        const range = document.createRange();
        range.selectNodeContents(button);
        return [button.innerText, new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size];
    })""") == [["Close", 1], ["Restart", 1]]
    restart_and_confirm(page, box)


def test_restart_of_an_install_on_comfy_desktop_closes_the_message_and_the_menu(page):
    open_menu(page, electron=True)
    install_by_git_url(page, URL)

    box = message(page, f"'{URL}' is installed")
    box.get_by_role("button", name=re.compile("^restart$", re.IGNORECASE)).click()
    page.wait_for_function("window.restarts == 1")
    assert page.evaluate("errors") == []
    assert page.get_by_text(f"'{URL}' is installed").filter(visible=True).count() == 0
    page.locator("#cm-manager-dialog").wait_for(state="hidden")


@pytest.mark.parametrize("install, typed, path, status, shown", [
    (install_by_git_url, 'https://example.test/someone/<b>pack</b>"q"', GIT_URL, 200, "'{}' is installed"),
    (install_pip, '<b>pack</b> "q"', PIP, 500, "Failed to install '{}'"),
], ids=["git-url", "pip"])
def test_what_a_user_typed_shows_as_typed(page, install, typed, path, status, shown):
    open_menu(page)
    answer(page, path, "", status)
    install(page, typed)

    box = message(page, shown.split("'")[0] if shown.startswith("Failed") else "' is installed")
    assert shown.format(typed) in box.inner_text()
    assert box.locator("b").count() == 0
    assert where(box) == MESSAGE


def test_an_invalid_pip_enumeration_is_a_failure_and_sends_nothing(page):
    typed = '<b>pack</b> & "q"'
    open_menu(page)
    install_pip(page, typed)

    page.wait_for_timeout(500)
    assert requested(page, PIP) == []
    shown = f"Invalid PIP package enumeration: '{typed}'"
    box = message(page, "Invalid PIP package enumeration")
    assert shown in box.inner_text()
    assert box.locator("b").count() == 0
    assert color_of(box, "Invalid PIP package enumeration") == ERROR_COLOR
    assert where(box) == MESSAGE


def test_a_title_and_a_traceback_with_markup_show_as_text(page):
    title, traceback = '<b>Pack</b> & "q"', 'ImportError: <b>x</b> & "q"'
    open_menu(page)
    # the server sends the title of a row with < and > as entities
    packs = {"comfyui-broken": {**PACKS["comfyui-broken"], "title": title.replace("<", "&lt;").replace(">", "&gt;")}}
    answer(page, "/v2/customnode/import_fail_info", {"msg": traceback})
    answer(page, "/v2/customnode/getlist", {"channel": "default", "node_packs": packs})
    answer(page, "/v2/customnode/getmappings", {})
    page.get_by_role("button", name="Custom Nodes Manager", exact=True).click()
    page.locator(".cn-btn-import-failed").click()

    box = message(page, "Error message occurred while importing")
    shown = box.inner_text().replace("\xa0", " ")
    assert f"Error message occurred while importing the '{title}' module." in shown
    assert traceback in shown
    assert box.locator("b", has_text="Pack").count() == 1
    assert box.locator("b", has_text="x").count() == 0
    assert where(box) == MESSAGE


@pytest.mark.parametrize("button, heading, body", [
    (".cn-btn-import-failed", "Error message occurred while importing the 'Broken Pack' module.", "ImportError: no module named gguf"),
    (".cn-btn-invalid-installation", "The 'Loose Pack' nodepack is an invalid installation.", "To fix it, click Reinstall"),
], ids=["import-failed", "invalid-installation"])
def test_what_a_row_says_about_its_nodepack_is_in_the_color_of_the_text(page, button, heading, body):
    open_menu(page)
    answer(page, "/v2/customnode/import_fail_info", {"msg": "Traceback (most recent call last):\nImportError: no module named gguf"})
    open_custom_nodes_manager(page)
    page.locator(button).click()

    box = message(page, heading)
    colors = {color_of(box, heading), color_of(box, body)}
    assert len(colors) == 1
    assert colors.isdisjoint({ERROR_COLOR, GREEN})
    assert where(box) == MESSAGE


def test_the_nodepacks_the_registry_does_not_have_are_a_list_with_bullets(page):
    open_menu(page)
    page.evaluate("""async () => {
        const { app } = await import('/scripts/app.js');
        app.graph._nodes = ['pack-one', 'pack-two'].map((cnr_id, i) => ({type: 'Missing' + i, properties: {cnr_id}}));
    }""")
    answer(page, "/v2/customnode/getlist", {"channel": "default", "node_packs": PACKS})
    answer(page, "/v2/customnode/getmappings", {})
    page.get_by_role("button", name="Install Missing Custom Nodes", exact=True).click()

    box = message(page, "Failed to find the following ComfyRegistry list.")
    assert lines_from(box, "Failed to find the following ComfyRegistry list.", 4) == [
        "Failed to find the following ComfyRegistry list.",
        "The cache may be outdated, or the nodes may have been removed from ComfyRegistry.",
        "pack-one", "pack-two"]
    # the marker of an item is drawn left of it, inside the box of its list, which clips what is outside of it
    assert box.locator("li").evaluate_all("""items => items.map((item) => [getComputedStyle(item).listStyleType,
        item.getBoundingClientRect().left - item.parentElement.getBoundingClientRect().left >= 16])""") == [["disc", True]] * 2
    assert color_of(box, "pack-one") == ERROR_COLOR
    assert where(box) == MESSAGE


def test_a_line_break_of_a_message_shows(page):
    open_menu(page)
    open_custom_nodes_manager(page)
    answer(page, BATCH, {"failed": ["comfyui-broken"]})
    page.locator(".cn-manager-grid button[mode='disable']").first.click()

    box = message(page, "[Installation Errors]")
    assert where(box) == MESSAGE
    assert lines_from(box, "[Installation Errors]", 2) == ["[Installation Errors]", "[FAIL] Broken Pack"]
    assert color_of(box, "[Installation Errors]") == ERROR_COLOR


def test_a_long_text_without_a_place_to_break_stays_inside_the_message(page):
    long_url = "https://example.test/someone/" + "a" * 300
    open_menu(page)
    answer(page, GIT_URL, "", 400)
    install_by_git_url(page, long_url)

    box = message(page, "Failed to install")
    assert where(box) == MESSAGE
    text = box.locator("*", has_text=long_url).last
    assert text.evaluate("""text => [text.scrollWidth <= text.clientWidth,
        text.getBoundingClientRect().right <= text.closest('.cm-ui-dialog').getBoundingClientRect().right]""") == [True, True]


def test_a_new_message_takes_the_place_of_the_one_shown(page):
    open_menu(page)
    page.get_by_role("button", name="Update All", exact=True).click()
    answer(page, GIT_URL, "", 400)
    install_by_git_url(page, URL)
    message(page, "Failed to install")

    finish(page, {"comfyui-techstoolz": UPDATED})
    page.get_by_text("The following custom nodes have been updated:").wait_for(timeout=5000)
    assert page.get_by_text("Failed to install").filter(visible=True).count() == 0
    assert page.locator(MESSAGE).count() == 1


def test_close_and_the_x_of_the_frame_take_the_message_away(page):
    open_menu(page)
    answer(page, GIT_URL, "", 400)
    install_by_git_url(page, URL)
    assert where(message(page, "Failed to install")) == MESSAGE
    page.locator(MESSAGE).get_by_text("Close", exact=True).click()
    assert page.locator(MESSAGE).count() == 0

    install_by_git_url(page, URL)
    message(page, "Failed to install")
    page.locator(MESSAGE).get_by_label("Close").click()
    assert page.locator(MESSAGE).count() == 0


# ---------------------------------------------------------------------------------------------------------------------
# Every message of the Manager: one row per call of show_message. A row names its call by the file and the first
# characters of what the call shows, and brings the message up the way a user does: through the buttons and the
# events of the page, with `server` saying how the stand-in API answers. While the row runs, the page records each
# message that shows, in which box, and the color of each piece of its text, so a message that another one replaces
# (Wait..., Enabling...) is still seen.

Message = namedtuple("Message", "id site trigger drive fragment failed restart server", defaults=(False, False, {}))

SNAPSHOT = "2026-12-10_00-00-00_snapshot"
NEW_PACK = {"id": "comfyui-new", "title": "New Pack", "state": "not-installed", "author": "someone", "description": "",
            "files": ["https://example.test/new"], "version": "1.0.0", "cnr_latest": "1.0.0"}
OFF_PACK = {"comfyui-off": {"title": "Off Pack", "state": "disabled", "files": ["https://example.test/off"]}}
MODEL = {"id": "model-x", "name": "Model X", "type": "checkpoint", "base": "SD1.5", "save_path": "default",
         "description": "", "reference": "https://example.test/model-x", "filename": "model-x.safetensors",
         "url": "https://example.test/model-x.safetensors", "size": "1MB", "installed": "False"}
FAILED = {"json": {"failed": ["comfyui-broken"]}}
WATCH = """() => {
    window.shown = [];
    const name = (box) => box.id ? '#' + box.id : '.' + box.classList[0];
    const look = () => {
        for(const box of document.querySelectorAll('#cm-message-dialog, #cm-update-result-dialog, .comfy-modal')) {
            if(!box.checkVisibility()) {
                continue;
            }
            const text = box.innerText.replace(/\\u00a0/g, ' ');
            if(window.shown.some((seen) => seen.box == name(box) && seen.text == text)) {
                continue;
            }
            const pieces = [...box.querySelectorAll('*')]
                .filter((element) => [...element.childNodes].some((node) => node.nodeType == 3 && node.textContent.trim()))
                .map((element) => [element.innerText.replace(/\\u00a0/g, ' ').trim(), getComputedStyle(element).color]);
            const restart = [...box.querySelectorAll('.cm-message-footer button')].some((button) => button.innerText == 'Restart');
            window.shown.push({box: name(box), text, pieces, restart});
        }
    };
    new MutationObserver(look).observe(document.body, {subtree: true, childList: true, characterData: true, attributes: true});
}"""


def report_queue(page, detail):
    page.evaluate("""async (detail) => {
        const { api } = await import('/scripts/api.js');
        api.dispatchEvent(new CustomEvent('cm-queue-status', {detail}));
    }""", detail)


def last_batch(page):
    page.wait_for_function("requested.some((request) => request.path == '%s')" % BATCH)
    return page.evaluate("requested.filter((request) => request.path == '%s').at(-1).body" % BATCH)


def ask_for(packs, remaining=None):
    """An extension asks for a disabled nodepack and the user agrees; the queue then reports the batch, when `remaining` is given."""
    def drive(page):
        answer(page, "/v2/customnode/getlist", {"channel": "default", "node_packs": packs})
        answer(page, "/v2/manager/queue/status", {"is_processing": False})
        page.evaluate("""async (module) => {
            await import(module);
            const { api } = await import('/scripts/api.js');
            api.dispatchEvent(new CustomEvent('cm-api-try-install-customnode', {detail: {
                sender: 'Some Extension', msg: 'it needs Off Pack',
                target: {title: 'Off Pack', installed: 'Disabled', files: ['https://example.test/off']}}}));
        }""", EXTENSION + "cm-api.js")
        page.get_by_role("button", name="Confirm").click()
        if remaining is not None:
            batch = last_batch(page)
            report_queue(page, {"status": "batch-done", "batch_id": batch["batch_id"], "remaining_batch_count": remaining,
                                "nodepack_result": {batch["install"][0]["ui_id"]: "success"}, "model_result": {}})
    return drive


def custom_nodes_manager_with(page, *packs):
    answer(page, "/v2/customnode/getlist", {"channel": "default", "node_packs": {**PACKS, **{p["id"]: p for p in packs}}})
    answer(page, "/v2/customnode/getmappings", {})
    page.get_by_role("button", name="Custom Nodes Manager", exact=True).click()
    page.locator(".cn-manager-grid .tg-body .tg-row").first.wait_for()


def click_in_custom_nodes_manager(selector, *packs):
    def drive(page):
        custom_nodes_manager_with(page, *packs)
        page.locator(selector).first.click()
    return drive


disable_broken_pack = click_in_custom_nodes_manager(".cn-manager-grid button[mode='disable']")


def disable_broken_pack_and_report(result):
    def drive(page):
        disable_broken_pack(page)
        batch = last_batch(page)
        report_queue(page, {"status": "batch-done", "batch_id": batch["batch_id"], "remaining_batch_count": 0,
                            "nodepack_result": {batch["disable"][0]["ui_id"]: result}, "model_result": {}})
    return drive


def install_model(page):
    answer(page, "/v2/externalmodel/getlist", {"models": [dict(MODEL)]})
    page.get_by_role("button", name="Model Manager", exact=True).click()
    page.locator(".cmm-manager-grid .cmm-btn-install").first.click()


def install_model_and_report(result):
    def drive(page):
        install_model(page)
        batch = last_batch(page)
        report_queue(page, {"status": "batch-done", "batch_id": batch["batch_id"], "remaining_batch_count": 0,
                            "nodepack_result": {}, "model_result": {batch["install_model"][0]["ui_id"]: result}})
    return drive


def in_snapshot_manager(button):
    def drive(page):
        answer(page, "/v2/snapshot/getlist", {"items": [SNAPSHOT]})
        page.get_by_role("button", name="Snapshot Manager", exact=True).click()
        page.get_by_role("button", name=button, exact=True).click()
    return drive


def update_all(page):
    page.get_by_role("button", name="Update All", exact=True).click()
    finish(page, {"comfyui-techstoolz": UPDATED})


def install_missing(page):
    page.evaluate("""async () => {
        const { app } = await import('/scripts/app.js');
        app.graph._nodes = [{type: 'MissingNode', properties: {cnr_id: 'pack-one'}}];
    }""")
    answer(page, "/v2/customnode/getlist", {"channel": "default", "node_packs": PACKS})
    answer(page, "/v2/customnode/getmappings", {})
    page.get_by_role("button", name="Install Missing Custom Nodes", exact=True).click()


IMPORT_FAIL_INFO = {"/v2/customnode/import_fail_info": {"json": {"msg": "ImportError: no module named gguf"}}}
ENABLE = "an extension asks for a disabled nodepack; Confirm"
MESSAGES = [
    Message("enabling", ("cm-api.js", "`Enabling..."), f"{ENABLE}; while the queue enables it",
            ask_for(OFF_PACK), "Enabling... 'Off Pack'"),
    Message("enable-failed", ("cm-api.js", "`Failed to enable"), f"{ENABLE}; the list has no such disabled nodepack, or the queue runs",
            ask_for({}), "Failed to enable 'Off Pack'.", failed=True),
    Message("enabled-busy", ("cm-api.js", "`'${title}' is enabled."), f"{ENABLE}; other work is queued behind it",
            ask_for(OFF_PACK, remaining=2), "Other tasks are still in progress."),
    Message("reboot-refused", ("cm-api.js", "'This action is not allowed"), f"{ENABLE}; the server refuses the restart",
            ask_for(OFF_PACK, remaining=1), "This action is not allowed", failed=True, server={REBOOT: {"status": 403}}),
    Message("rebooting", ("cm-api.js", "`Rebooting..."), f"{ENABLE}; the restart is sent",
            ask_for(OFF_PACK, remaining=1), "Rebooting..."),
    Message("update-all", ("comfyui-manager.js", "sections"), "Update All, when the queue ends",
            update_all, "The following custom nodes have been updated:", restart=True),
    Message("pip-invalid", ("common.js", "`Invalid PIP package enumeration"), "Install PIP packages with an `&` in the list",
            lambda page: install_pip(page, "a & b"), "Invalid PIP package enumeration: 'a & b'", failed=True),
    Message("pip-refused", ("common.js", "await install_denial_message(res, 'allow_pip_install')"), "Install PIP packages, refused",
            lambda page: install_pip(page, "verify-package"), "set allow_pip_install = true", failed=True, server={PIP: {"status": 403}}),
    Message("pip-processed", ("common.js", '"PIP package installation is processed."'), "Install PIP packages, accepted",
            lambda page: install_pip(page, "verify-package"), "PIP package installation is processed.", restart=True),
    Message("pip-failed", ("common.js", "`Failed to install '${packages}'"), "Install PIP packages, any other answer",
            lambda page: install_pip(page, "verify-package"), "Failed to install 'verify-package'", failed=True, server={PIP: {"status": 500}}),
    Message("git-url-invalid", ("common.js", "`Invalid Git url"), "Install via Git URL with an address that is not one",
            lambda page: install_by_git_url(page, "not an address"), "Invalid Git url 'not an address'", failed=True),
    Message("git-url-wait", ("common.js", "`Wait..."), "Install via Git URL, while the server works",
            lambda page: install_by_git_url(page, URL), f"Installing '{URL}'"),
    Message("git-url-refused", ("common.js", "await install_denial_message(res, 'allow_git_url_install')"), "Install via Git URL, refused",
            lambda page: install_by_git_url(page, URL), "set allow_git_url_install = true", failed=True, server={GIT_URL: {"status": 403}}),
    Message("git-url-installed", ("common.js", "`'${url}' is installed."), "Install via Git URL, installed",
            lambda page: install_by_git_url(page, URL), f"'{URL}' is installed", restart=True),
    Message("git-url-failed", ("common.js", "`Failed to install '${url}'"), "Install via Git URL, failed",
            lambda page: install_by_git_url(page, URL), f"Failed to install '{URL}'", failed=True, server={GIT_URL: {"status": 400}}),
    Message("import-failed", ("custom-nodes-manager.js", "[title, $el(\"hr\"), detail]"), "IMPORT FAILED of a row",
            click_in_custom_nodes_manager(".cn-btn-import-failed"), "Error message occurred while importing the 'Broken Pack' module.",
            server=IMPORT_FAIL_INFO),
    Message("invalid-installation", ("custom-nodes-manager.js", "["), "INVALID INSTALLATION of a row",
            click_in_custom_nodes_manager(".cn-btn-invalid-installation"), "The 'Loose Pack' nodepack is an invalid installation."),
    Message("versions-failed", ("custom-nodes-manager.js", "'Failed to fetch versions"), "Install of a registry row, its versions cannot be read",
            click_in_custom_nodes_manager(".cn-manager-grid button[mode='install']", NEW_PACK), "Failed to fetch versions from ComfyRegistry.",
            failed=True, server={"/v2/customnode/versions/comfyui-new": {"status": 500}}),
    Message("not-listed", ("custom-nodes-manager.js", '"[Installation Errors]\\n"+'), "an action on rows of which one is not in the list",
            None, "Not found custom node", failed=True),
    Message("submit-failed", ("custom-nodes-manager.js", '"[Installation Errors]\\n" + '), "an action on rows; the batch cannot be sent",
            disable_broken_pack, "Failed to submit installation request", failed=True, server={BATCH: {"status": 500}}),
    Message("refused-rows", ("custom-nodes-manager.js", '"[Installation Errors]\\n" + '), "an action on rows; the queue refuses rows",
            disable_broken_pack, "[FAIL] Broken Pack", failed=True, server={BATCH: FAILED}),
    Message("task-failed", ("custom-nodes-manager.js", '"Installation Error:'), "an action on rows; a task of the queue fails",
            disable_broken_pack_and_report("the folder is in use"), "the folder is in use", failed=True),
    Message("missing-ids", ("custom-nodes-manager.js", "$el(\"div\", ["), "Install Missing Custom Nodes, ids the registry does not have",
            install_missing, "Failed to find the following ComfyRegistry list.", failed=True),
    Message("model-submit-failed", ("model-manager.js", '"[Installation Errors]\\n" + '), "Install of a model; the batch cannot be sent",
            install_model, "Failed to submit installation request", failed=True, server={BATCH: {"status": 500}}),
    Message("model-refused", ("model-manager.js", '"[Installation Errors]\\n" + '), "Install of a model; the queue refuses it",
            install_model, "[FAIL] Model X", failed=True, server={BATCH: {"json": {"failed": ["model-x"]}}}),
    Message("model-task-failed", ("model-manager.js", '"Installation Error:'), "Install of a model; its task fails",
            install_model_and_report("the download failed"), "the download failed", failed=True),
    Message("restore-refused", ("snapshot.js", "'This action is not allowed"), "Restore of a snapshot, refused by the security level",
            in_snapshot_manager("Restore"), "This action is not allowed", failed=True, server={"/v2/snapshot/restore": {"status": 403}}),
    Message("restore-failed", ("snapshot.js", "`Restore snapshot failed: ${target} / ${await"), "Restore of a snapshot, another answer that is not ok",
            in_snapshot_manager("Restore"), f"Restore snapshot failed: {SNAPSHOT} / HTTP 400", failed=True,
            server={"/v2/snapshot/restore": {"status": 400}}),
    Message("restore-unanswered", ("snapshot.js", "`Restore snapshot failed: ${target} / ${exception}"), "Restore of a snapshot, no answer",
            in_snapshot_manager("Restore"), f"Restore snapshot failed: {SNAPSHOT} / TypeError: Failed to fetch", failed=True,
            server={"/v2/snapshot/restore": {"fails": True}}),
    Message("remove-refused", ("snapshot.js", "'This action is not allowed"), "Remove of a snapshot, refused by the security level",
            in_snapshot_manager("Remove"), "This action is not allowed", failed=True, server={"/v2/snapshot/remove": {"status": 403}}),
    Message("remove-failed", ("snapshot.js", "`Remove snapshot failed: ${target} / ${await"), "Remove of a snapshot, another answer that is not ok",
            in_snapshot_manager("Remove"), f"Remove snapshot failed: {SNAPSHOT} / HTTP 400", failed=True,
            server={"/v2/snapshot/remove": {"status": 400}}),
    Message("remove-unanswered", ("snapshot.js", "`Remove snapshot failed: ${target} / ${exception}"), "Remove of a snapshot, no answer",
            in_snapshot_manager("Remove"), f"Remove snapshot failed: {SNAPSHOT} / TypeError: Failed to fetch", failed=True,
            server={"/v2/snapshot/remove": {"fails": True}}),
    Message("backup-unanswered", ("snapshot.js", "`Backup snapshot failed"), "Save snapshot, no answer",
            in_snapshot_manager("Save snapshot"), "Backup snapshot failed: TypeError: Failed to fetch", failed=True,
            server={"/v2/snapshot/save": {"fails": True}}),
    Message("model-list-failed", ("snapshot.js", "`Failed to get external model list"), "opening the Snapshot Manager, its list fails",
            None, "Failed to get external model list.", failed=True),
]
# No user brings up the two rows without a drive: the buttons of a row and of a selection act only on rows that are
# listed, and a new filter clears the selection; show() of the Snapshot Manager does not wait for invalidateControl(),
# so nothing in its try throws.


def show_message_calls():
    """What each call of show_message in the web code shows: its file, and the text of the call from its argument on."""
    calls = []
    for file in sorted({row.site[0] for row in MESSAGES}):
        source = (JS / file).read_text(encoding="utf-8")
        calls += [(file, source[match.end():match.end() + 200]) for match in re.finditer(r"(?<!function )show_message\(", source)]
    return calls


def test_every_call_of_show_message_has_a_row():
    rows = Counter(row.site for row in MESSAGES)
    called = Counter((file, max((site for f, site in rows if f == file and call.startswith(site)), key=len, default=call[:40]))
                     for file, call in show_message_calls())
    assert called == rows


@pytest.mark.parametrize("row", [pytest.param(row, id=row.id) for row in MESSAGES if row.drive is not None])
def test_each_message_shows_in_the_message_dialog(page, row):
    open_menu(page)
    page.evaluate(WATCH)
    for path, how in row.server.items():
        if how.get("fails"):
            page.evaluate("(path) => (window.unreachable ??= []).push(path)", path)
        else:
            answer(page, path, how.get("json", ""), how.get("status", 200))
    row.drive(page)

    page.wait_for_function("(fragment) => window.shown.some((seen) => seen.text.includes(fragment))", arg=row.fragment, timeout=5000)
    page.wait_for_timeout(300)
    shown = [seen for seen in page.evaluate("window.shown") if row.fragment in seen["text"]]
    # the color of the innermost piece that holds the fragment
    colors = {min((piece for piece in seen["pieces"] if row.fragment in piece[0]), key=lambda piece: len(piece[0]), default=("", ""))[1]
              for seen in shown} - {""}
    seen = "; ".join(f"{seen['box']}, {', '.join(sorted(colors))}" for seen in shown)
    assert {seen["box"] for seen in shown} == {MESSAGE}, seen
    assert colors == ({ERROR_COLOR} if row.failed else colors - {ERROR_COLOR}) != set(), seen
    assert all(seen["restart"] for seen in shown) == row.restart, seen
