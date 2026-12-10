"""The messages of the Manager show in its own message dialog, not in the error box of ComfyUI.

The cases run the shipped page code in Chromium with the stand-ins and the reset of the stylesheet of ComfyUI of
test_update_all_result.py; no ComfyUI server is used.
"""
import json
import re
from dataclasses import dataclass, field

import pytest
from playwright.sync_api import TimeoutError

import test_update_all_result
from test_grid_highlight_escaping import browser  # noqa: F401 -- fixture
from test_update_all_result import ANSWERS, ERROR_COLOR, EXTENSION, JS, REBOOT, UPDATED, finish, open_menu, queue_requests

page = test_update_all_result.page  # fixture

MESSAGE = "#cm-message-dialog"
GIT_URL = "/customnode/install/git_url"
PIP = "/customnode/install/pip"
URL = "https://example.test/someone/pack"


SHOWN = "() => [...document.querySelectorAll('#cm-message-dialog, .comfy-modal')].filter((box) => box.checkVisibility()).map((box) => box.innerText)"


def message(page, text):
    """The box that shows `text` as a message of the Manager: its message dialog, or the error box of ComfyUI."""
    try:
        page.wait_for_function(f"(text) => ({SHOWN})().some((shown) => shown.includes(text))", arg=text, timeout=5000)
    except TimeoutError:
        raise AssertionError(f"{text!r} is not shown; shown: {page.evaluate(SHOWN)!r}") from None
    assert page.evaluate("errors") == []
    return page.locator("#cm-message-dialog, .comfy-modal").filter(visible=True).filter(has_text=text).first


def where(box):
    return box.evaluate("box => box.id ? '#' + box.id : '.' + box.className")


def color_of(box, text):
    return box.locator("*", has_text=text).last.evaluate("element => getComputedStyle(element).color")


def requested(page, path):
    return page.evaluate("requested.filter((request) => request.path == '%s').map((request) => request.body)" % path)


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


@pytest.mark.parametrize("install, shown, body", [
    (lambda page: install_by_git_url(page, URL), f"'{URL}' is installed", (GIT_URL, {"url": URL})),
    (lambda page: install_pip(page, "verify-package"), "PIP package installation is processed.", (PIP, {"packages": "verify-package"})),
], ids=["git-url", "pip"])
def test_restart_of_an_install_is_below_its_sentence_and_asks_for_the_restart(page, install, shown, body):
    open_menu(page)
    install(page)

    box = message(page, shown)
    assert requested(page, body[0]) == [body[1]]
    assert box.locator("*", has_text=shown).last.locator("button").count() == 0
    assert where(box) == MESSAGE
    # the label of a button is one line
    assert box.locator(".cm-message-footer button").evaluate_all("""buttons => buttons.map((button) => {
        const range = document.createRange();
        range.selectNodeContents(button);
        return [button.innerText, new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size];
    })""") == [["Close", 1], ["Restart", 1]]
    restart_and_confirm(page, box)


@pytest.mark.parametrize("install, typed, shown", [
    (install_by_git_url, "https://example.test/someone/<b>pack</b>\"'", "'{}' is installed."),
    (install_pip, "<b>pack</b> & \"x\" 'y'", "Invalid PIP package enumeration: '{}'"),
], ids=["git-url", "pip"])
def test_what_was_typed_shows_in_the_message_as_typed(page, install, typed, shown):
    open_menu(page)
    install(page, typed)

    box = message(page, shown.format(typed))
    assert box.locator("b").count() == 0


def test_a_line_break_of_a_message_shows_and_its_text_is_text(page):
    page.evaluate("""async (module) => {
        window.requested = [];
        window.answers = {'/manager/queue/status': {is_processing: false}, '/manager/queue/uninstall': 'no <b>such</b> & "nodepack"'};
        window.statuses = {'/manager/queue/uninstall': 400};
        const { uninstallNodes } = await import(module);
        uninstallNodes([{title: 'Some Pack', name: 'some-pack'}]);
    }""", "http://manager.test/extensions/comfyui-manager/common.js")
    page.get_by_role("button", name="Confirm").click()

    box = message(page, "[Uninstall Errors]")
    assert ["[Uninstall Errors]", "'Some Pack': no <b>such</b> & \"nodepack\""] == [
        line for line in box.inner_text().splitlines() if "Uninstall Errors" in line or "Some Pack" in line]
    assert box.locator("b").count() == 0
    assert where(box) == MESSAGE
    assert color_of(box, "[Uninstall Errors]") == ERROR_COLOR


def test_a_long_text_without_a_place_to_break_stays_inside_the_message(page):
    long_url = "https://example.test/someone/" + "a" * 300
    page.evaluate("window.statuses = {'%s': 400}" % GIT_URL)
    open_menu(page)
    install_by_git_url(page, long_url)

    box = message(page, "Failed to install")
    assert where(box) == MESSAGE
    text = box.locator("*", has_text=long_url).last
    assert text.evaluate("""text => [text.scrollWidth <= text.clientWidth,
        text.getBoundingClientRect().right <= text.closest('.cm-ui-dialog').getBoundingClientRect().right]""") == [True, True]


def test_a_new_message_takes_the_place_of_the_one_shown(page):
    page.evaluate("window.statuses = {'%s': 400}" % GIT_URL)
    open_menu(page)
    page.get_by_role("button", name="Update All", exact=True).click()
    queue_requests(page)
    install_by_git_url(page, URL)
    message(page, "Failed to install")

    finish(page, {"comfyui-techstoolz": UPDATED})
    page.get_by_text("The following custom nodes have been updated:").wait_for(timeout=5000)
    assert page.get_by_text("Failed to install").filter(visible=True).count() == 0
    assert page.locator(MESSAGE).count() == 1


def test_close_and_the_x_of_the_frame_take_the_message_away(page):
    page.evaluate("window.statuses = {'%s': 400}" % GIT_URL)
    open_menu(page)
    install_by_git_url(page, URL)
    assert where(message(page, "Failed to install")) == MESSAGE
    page.locator(MESSAGE).get_by_text("Close", exact=True).click()
    assert page.locator(MESSAGE).count() == 0

    install_by_git_url(page, URL)
    message(page, "Failed to install")
    page.locator(MESSAGE).get_by_label("Close").click()
    assert page.locator(MESSAGE).count() == 0


# ---- every message of the Manager, one row per call of show_message --------------------------------------------

@dataclass
class Message:
    id: str
    site: tuple  # (file, the first characters of the argument of the call): which call of show_message it is
    trigger: str  # what the user does
    drive: str  # the body of an async function run in the page: the code path of the Manager that shows it
    fragment: str  # a piece of the message that one element holds
    failed: bool = False
    restart: bool = False
    server: dict = field(default_factory=dict)  # route: {status, json or text, contentType, fails}


PACK_URL = "https://github.com/someone/Other-Pack"
OTHER_PACK = {"id": "other-pack", "title": "Other Pack", "version": "nightly", "state": "disabled", "files": [PACK_URL],
              "repository": PACK_URL}
TRY_INSTALL = """
    await mod('cm-api.js');
    api.dispatchEvent(new CustomEvent('cm-api-try-install-customnode', {detail: {
        sender: 'Some Pack', msg: 'needed for the detector nodes',
        target: {title: 'Other Pack', installed: 'Disabled', files: ['%s'], id: 'other-pack'}}}));
""" % PACK_URL
QUEUE_IDLE = {"/manager/queue/status": {"json": {"is_processing": False}}}
UNINSTALL = """
    const { uninstallNodes } = await mod('common.js');
    await uninstallNodes([{title: 'Some Pack', name: 'some-pack'}]);
"""
UPDATE_ALL = """
    await mod('comfyui-manager.js');
    window.extension.commands.find((command) => command.id == 'Comfy.Manager.Menu.ToggleVisibility').function();
    await until(() => button('Update All'));
    button('Update All').click();
    await until(() => requested.some((request) => request.path == '/manager/queue/start'));
    api.dispatchEvent(new CustomEvent('cm-queue-status', {detail: {status: 'done', model_result: {},
        nodepack_result: {'comfyui-techstoolz': {msg: 'success', title: 'ComfyUI-TechsToolz', url: 'https://example.test/techstoolz'}}}}));
"""
COMPONENT = {"nodes": [], "links": [], "version": "1.0", "datetime": 1, "packname": "", "category": ""}
SAVE_COMPONENT = """
    app.graph.extra.groupNodes = {'pack::Pack Node': %s};
    const { ComponentBuilderDialog } = await mod('components-manager.js');
    const builder = new ComponentBuilderDialog();
    builder.target_node = {category: 'group nodes>workflow', comfyClass: 'workflow>pack::Pack Node'};
    builder.show();
    builder.save_button.click();
""" % json.dumps(COMPONENT)
PASTE_COMPONENTS = """
    await mod('components-manager.js');
    const data = new DataTransfer();
    data.setData('text/plain', JSON.stringify({kind: 'ComfyUI Components', timestamp: Date.now(),
        components: {'pack::one': %s, 'pack::two': %s}}));
    document.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data}));
""" % (json.dumps(COMPONENT), json.dumps(COMPONENT))
NODE_LIST = """
    window.LiteGraph = {registered_node_types: {}};
    const { setManagerInstance } = await mod('common.js');
    setManagerInstance({datasrc_combo: {value: 'cache'}});
    const { CustomNodesManager } = await mod('custom-nodes-manager.js');
    window.cnm = CustomNodesManager.instance = new CustomNodesManager(app, null);
    cnm.show(CustomNodesManager.ShowMode.%s);
    await until(() => /^[\\d,]+ custom nodes$/.test(document.querySelector('.cn-manager-status')?.textContent));
"""


def node_list(pack):
    return {"/customnode/getlist": {"json": {"channel": "default", "node_packs": {pack["id"]: pack}}},
            "/customnode/getmappings": {"json": {}}, **QUEUE_IDLE}


def usage_list():
    return {**node_list(row_pack(state="enabled")), "/customnode/get_node_types_in_workflows": {"status": 204}}


def row_pack(**fields):
    return {"id": "pack-x", "title": "Pack X", "author": "someone", "description": "nodes", "reference": PACK_URL,
            "repository": PACK_URL, "files": [PACK_URL], "install_type": "git-clone", "version": "unknown",
            "state": "not-installed", "stars": 1, "last_update": "2025-01-01 00:00:00", **fields}


ROW_BUTTON = NODE_LIST % "NORMAL" + """
    document.querySelector('.cn-manager-grid %s').click();
"""
QUEUE_ENDS = """
    window.onRequest = (request) => request.path == '/manager/queue/start' && setTimeout(() =>
        api.dispatchEvent(new CustomEvent('cm-queue-status', {detail: {status: 'done', %s}})), 50);
"""
MODEL = {"name": "Model A", "type": "checkpoint", "base": "SD1.5", "save_path": "default", "filename": "a.safetensors",
         "url": "https://example.test/a.safetensors", "size": "1KB", "installed": "False", "description": "a model",
         "reference": "https://example.test/a"}
MANAGER_MENU = """
    const { setManagerInstance } = await mod('common.js');
    setManagerInstance({datasrc_combo: {value: 'cache'}});
"""
MODEL_LIST = MANAGER_MENU + """
    const { ModelManager } = await mod('model-manager.js');
    ModelManager.instance = new ModelManager(app, null);
    ModelManager.instance.show();
    await until(() => document.querySelector('.cmm-manager-grid button[mode="install"]'));
    document.querySelector('.cmm-manager-grid button[mode="install"]').click();
"""
# no element of the Node Usage Analyzer has the mode "install": its install is reached by calling the method itself
USAGE = MANAGER_MENU + """
    const { NodeUsageAnalyzer } = await mod('node-usage-analyzer.js');
    const analyzer = NodeUsageAnalyzer.instance = new NodeUsageAnalyzer(app, null);
    analyzer.show();
    await until(() => analyzer.modelList?.length);
    await analyzer.installModels([analyzer.modelList[0]], document.createElement('button'));
"""
SNAPSHOTS = """
    const { SnapshotManager } = await mod('snapshot.js');
    SnapshotManager.instance = new SnapshotManager(app, null);
    SnapshotManager.instance.show();
    await until(() => document.querySelector('%s'));
    document.querySelector('%s').click();
"""
SNAPSHOT = "2026-01-01_00-00-00_snapshot"


SNAPSHOT_LIST = {"/snapshot/getlist": {"json": {"items": [SNAPSHOT]}}}
RESTORE = SNAPSHOTS % (".snapshot-restore-btn", ".snapshot-restore-btn")
REMOVE = SNAPSHOTS % (".snapshot-remove-btn", ".snapshot-remove-btn")
SAVE = SNAPSHOTS % (".snapshot-footer button", ".snapshot-footer button")
REFUSED = {"status": 400, "text": "Invalid target", "contentType": "text/plain"}


MESSAGES = [
    Message("enabling", ("cm-api.js", "`Enabling..."), "an extension asks for a disabled nodepack; the user agrees to enable it",
            TRY_INSTALL, "Enabling... 'Other Pack'", server={"/customnode/getlist": {"status": 500}}),
    Message("enable-failed", ("cm-api.js", "`Failed to enable"), "the same, and the node list cannot be read",
            TRY_INSTALL, "Failed to enable 'Other Pack'.", failed=True, server={"/customnode/getlist": {"status": 500}}),
    Message("rebooting", ("cm-api.js", "`Rebooting..."), "the same, and the queue enables the nodepack",
            QUEUE_ENDS % "model_result: {}, nodepack_result: {[md5('other-pack')]: 'success'}" + "const { md5 } = await mod('common.js');" + TRY_INSTALL,
            "Rebooting...", server={"/customnode/getlist": {"json": {"channel": "default", "node_packs": {"other-pack": OTHER_PACK}}}, **QUEUE_IDLE}),
    Message("update-all", ("comfyui-manager.js", "sections"), "Update All of the menu ends",
            UPDATE_ALL, "The following custom nodes have been updated:", restart=True,
            server={route: {"json": answer} for route, answer in ANSWERS.items()}),
    Message("outdated", ("common.js", "'ComfyUI version is outdated."), "Install PIP packages on a ComfyUI too old for the Manager",
            "const { install_pip } = await mod('common.js'); await install_pip('verify-package');",
            "ComfyUI version is outdated.", failed=True, server={PIP: {"status": 403, "json": {"error": "comfyui_outdated"}}}),
    Message("refused", ("common.js", "defaultMessage ||"), "Install PIP packages refused by the security settings",
            "const { install_pip } = await mod('common.js'); await install_pip('verify-package');",
            "To use this feature you need BOTH", failed=True, server={PIP: {"status": 403, "json": {"error": "forbidden"}}}),
    Message("refused-unreadable", ("common.js", "defaultMessage ||"), "the same, with an answer that is not JSON",
            "const { install_pip } = await mod('common.js'); await install_pip('verify-package');",
            "To use this feature you need BOTH", failed=True, server={PIP: {"status": 403, "text": "Forbidden", "unreadable": True}}),
    Message("pip-invalid", ("common.js", "`Invalid PIP package enumeration"), "Install PIP packages with an & in the list",
            "const { install_pip } = await mod('common.js'); await install_pip('a & b');",
            "Invalid PIP package enumeration", failed=True),
    Message("pip-processed", ("common.js", "\"PIP package installation is processed."), "Install PIP packages",
            "const { install_pip } = await mod('common.js'); await install_pip('verify-package');",
            "PIP package installation is processed.", restart=True),
    Message("pip-failed", ("common.js", "`Failed to install '${packages}'"), "Install PIP packages, and the server fails",
            "const { install_pip } = await mod('common.js'); await install_pip('verify-package');",
            "Failed to install 'verify-package'", failed=True, server={PIP: {"status": 500}}),
    Message("git-url-invalid", ("common.js", "`Invalid Git url"), "Install via Git URL with an address that is not one",
            "const { install_via_git_url } = await mod('common.js'); await install_via_git_url('not an address');",
            "Invalid Git url 'not an address'", failed=True),
    Message("git-url-wait", ("common.js", "`Wait..."), "Install via Git URL, while the server installs",
            f"const {{ install_via_git_url }} = await mod('common.js'); await install_via_git_url('{URL}');", "Wait..."),
    Message("git-url-installed", ("common.js", "`'${url}' is installed."), "Install via Git URL",
            f"const {{ install_via_git_url }} = await mod('common.js'); await install_via_git_url('{URL}');",
            "' is installed", restart=True),
    Message("git-url-failed", ("common.js", "`Failed to install '${url}'"), "Install via Git URL, and the server fails",
            f"const {{ install_via_git_url }} = await mod('common.js'); await install_via_git_url('{URL}');",
            f"Failed to install '{URL}'", failed=True, server={GIT_URL: {"status": 400}}),
    Message("uninstall-refused", ("common.js", "\"[Uninstall Errors]\\n\""), "Uninstall, and the server refuses the task",
            UNINSTALL, "'Some Pack': no such nodepack", failed=True,
            server={"/manager/queue/uninstall": {"status": 400, "text": "no such nodepack"}, **QUEUE_IDLE}),
    Message("uninstall-not-started", ("common.js", "\"[Uninstall Errors]\\n\""), "Uninstall, and the queue does not start",
            UNINSTALL, "Couldn't start the uninstall queue", failed=True,
            server={"/manager/queue/start": {"status": 500}, **QUEUE_IDLE}),
    Message("component-saved", ("components-manager.js", "`Component '${component_name}' is saved into"),
            "Save of the component builder", SAVE_COMPONENT, "is saved into:",
            server={"/manager/component/save": {"text": "components/pack.json"}}),
    Message("component-save-failed", ("components-manager.js", "`Failed to save component."),
            "Save of the component builder, and the server fails", SAVE_COMPONENT, "Failed to save component.", failed=True,
            server={"/manager/component/save": {"status": 500}}),
    Message("components-saved", ("components-manager.js", "'Components are saved.'"), "paste of components, saved",
            "window.confirms = [true, true];" + PASTE_COMPONENTS, "Components are saved."),
    Message("components-loaded", ("components-manager.js", "'Components are loaded.'"), "paste of components, loaded without saving",
            "window.confirms = [true, false];" + PASTE_COMPONENTS, "Components are loaded."),
    Message("import-fail", ("custom-nodes-manager.js", "[title, $el(\"hr\"), detail]"), "IMPORT FAILED of a row",
            ROW_BUTTON % ".cn-btn-import-failed", "Error message occurred while importing the 'Pack X' module.",
            server={**node_list(row_pack(state="enabled", **{"import-fail": True})),
                    "/customnode/import_fail_info": {"json": {"msg": "Traceback (most recent call last):\nRuntimeError: boom"}}}),
    Message("invalid-installation", ("custom-nodes-manager.js", "[ $el(\"b\", { textContent: `The '"), "INVALID INSTALLATION of a row",
            ROW_BUTTON % ".cn-btn-invalid-installation", "The 'Pack X' nodepack is an invalid installation.",
            server=node_list(row_pack(state="enabled", **{"invalid-installation": True}))),
    Message("versions-failed", ("custom-nodes-manager.js", "'Failed to fetch versions"), "Install of a registry nodepack, and its versions cannot be read",
            ROW_BUTTON % "button[mode=\"install\"]", "Failed to fetch versions from ComfyRegistry.", failed=True,
            server={**node_list(row_pack(version="1.0.0", cnr_latest="1.0.0")), "/customnode/versions/pack-x": {"status": 500}}),
    Message("install-refused", ("custom-nodes-manager.js", "\"[Installation Errors]\\n\""), "Install of a row, and the server refuses the task",
            ROW_BUTTON % "button[mode=\"install\"]", "[Installation Errors]", failed=True,
            server={**node_list(row_pack()), "/manager/queue/install": {"status": 400, "text": "the clone failed"}}),
    Message("install-failed", ("custom-nodes-manager.js", "\"Installation Error:\\n\""), "Install of a row, and the task fails",
            QUEUE_ENDS % "model_result: {}, nodepack_result: {[cnm.install_context.targets[0].hash]: 'the clone failed'}"
            + ROW_BUTTON % "button[mode=\"install\"]",
            "Installation Error:", failed=True, server=node_list(row_pack())),
    Message("registry-list", ("custom-nodes-manager.js", "$el(\"div\", [ $el(\"div\", { textContent: \"Failed to find"),
            "Install Missing Custom Nodes with a node whose id the registry does not have",
            "app.graph._nodes = [{type: 'NowhereNode', properties: {cnr_id: 'comfyui-nowhere', ver: '1.0.0'}}];" + NODE_LIST % "MISSING",
            "Failed to find the following ComfyRegistry list.", failed=True, server=node_list(row_pack())),
    Message("model-refused", ("model-manager.js", "\"[Installation Errors]\\n\""), "Install of a model, and the server refuses the task",
            MODEL_LIST, "[Installation Errors]", failed=True,
            server={"/externalmodel/getlist": {"json": {"models": [MODEL]}}, "/manager/queue/install_model": {"status": 400, "text": "no space"}, **QUEUE_IDLE}),
    Message("model-failed", ("model-manager.js", "\"Installation Error:\\n\""), "Install of a model, and the download fails",
            "window.onRequest = (request) => request.path == '/manager/queue/start' && setTimeout(() => api.dispatchEvent(new CustomEvent("
            "'cm-queue-status', {detail: {status: 'done', nodepack_result: {}, model_result: {[requested.find((r) => r.path == "
            "'/manager/queue/install_model').body.ui_id]: 'download failed'}}})), 50);" + MODEL_LIST,
            "Installation Error:", failed=True, server={"/externalmodel/getlist": {"json": {"models": [MODEL]}}, **QUEUE_IDLE}),
    Message("usage-refused", ("node-usage-analyzer.js", "\"[Installation Errors]\\n\""), "Install of the Node Usage Analyzer (no element calls it), and the server refuses the task",
            USAGE, "[Installation Errors]", failed=True,
            server={**usage_list(), "/manager/queue/install_model": {"status": 400, "text": "the clone failed"}}),
    Message("usage-failed", ("node-usage-analyzer.js", "\"Operation Error:\\n\""), "Install of the Node Usage Analyzer (no element calls it), and the task fails",
            "window.onRequest = (request) => request.path == '/manager/queue/start' && setTimeout(() => api.dispatchEvent(new CustomEvent("
            "'cm-queue-status', {detail: {status: 'done', model_result: {[requested.find((r) => r.path == "
            "'/manager/queue/install_model').body.ui_id]: 'the download failed'}}})), 50);" + USAGE,
            "Operation Error:", failed=True, server=usage_list()),
    Message("restore-refused", ("snapshot.js", "`Restore snapshot failed: ${target} / ${await"), "Restore of a snapshot, and the server refuses it",
            RESTORE, "Restore snapshot failed:", failed=True, server={**SNAPSHOT_LIST, "/snapshot/restore": REFUSED}),
    Message("restore-unanswered", ("snapshot.js", "`Restore snapshot failed: ${target} / ${exception}"), "Restore of a snapshot, and no answer comes",
            RESTORE, "Restore snapshot failed:", failed=True, server={**SNAPSHOT_LIST, "/snapshot/restore": {"fails": True}}),
    Message("remove-refused", ("snapshot.js", "`Remove snapshot failed: ${target} / ${await"), "Remove of a snapshot, and the server refuses it",
            REMOVE, "Remove snapshot failed:", failed=True, server={**SNAPSHOT_LIST, "/snapshot/remove": REFUSED}),
    Message("remove-unanswered", ("snapshot.js", "`Remove snapshot failed: ${target} / ${exception}"), "Remove of a snapshot, and no answer comes",
            REMOVE, "Remove snapshot failed:", failed=True, server={**SNAPSHOT_LIST, "/snapshot/remove": {"fails": True}}),
    Message("backup-unanswered", ("snapshot.js", "`Backup snapshot failed"), "Save snapshot, and no answer comes",
            SAVE, "Backup snapshot failed:", failed=True, server={**SNAPSHOT_LIST, "/snapshot/save": {"fails": True}}),
    Message("snapshot-list-failed", ("snapshot.js", "`Failed to get external model list."), "none: the try of SnapshotManager.show holds "
            "no statement that throws (the list is read by a call it does not await)", "", "Failed to get external model list."),
]
UNREACHABLE = {"snapshot-list-failed"}


def calls_of_show_message():
    """(file, line, the argument of the call with its white space collapsed) of every call of show_message."""
    for path in sorted(JS.glob("*.js")):
        source = path.read_text()
        for match in re.finditer(r"(?<![\w.])show_message\(", source):
            if source[max(0, match.start() - len("function ")):match.start()] != "function ":
                yield path.name, source.count("\n", 0, match.start()) + 1, re.sub(r"\s+", " ", source[match.end():match.end() + 120])


def rows_by_call():
    """Each call of show_message with its row: the rows of one site go to its calls in the order of the source."""
    calls = list(calls_of_show_message())
    rows = {}
    for message in MESSAGES:
        rows.setdefault(message.site, []).append(message)
    pairs, taken = [], {}
    for file, line, argument in calls:
        sites = [site for site in rows if site[0] == file and argument.startswith(site[1])]
        assert len(sites) == 1, (file, line, argument, sites)
        site = sites[0]
        index = taken.get(site, 0)
        taken[site] = index + 1
        pairs.append((file, line, rows[site][index] if index < len(rows[site]) else None))
    return pairs, {site: len(messages) - taken.get(site, 0) for site, messages in rows.items()}


def test_every_call_of_show_message_has_a_row():
    pairs, left = rows_by_call()
    assert [f"{file}:{line}" for file, line, row in pairs if row is None] == []
    assert {site: count for site, count in left.items() if count} == {}
    assert len(pairs) == len(MESSAGES)


OBSERVE = """async () => {
    window.shown = [];
    const errorBox = (await import('/scripts/app.js')).app.ui.dialog.element;
    const look = () => {
        // #cm-update-result-dialog: where the result of Update All was before it became a message
        for(const box of [document.querySelector('#cm-message-dialog'), document.querySelector('#cm-update-result-dialog'), errorBox]) {
            if(!box?.checkVisibility()) continue;
            const where = box == errorBox ? '.comfy-modal' : '#' + box.id;
            const own = (element) => [...element.childNodes].filter((node) => node.nodeType == 3).map((node) => node.textContent).join('').trim();
            const pieces = [box, ...box.querySelectorAll('*')].filter((element) => own(element) && element.tagName != 'BUTTON')
                .map((element) => [own(element), getComputedStyle(element).color]);
            const buttons = [...box.querySelectorAll('button')].map((button) => [button.innerText.trim(), getComputedStyle(button).color]);
            const text = box.innerText;
            if(window.shown.findLast((seen) => seen.box == where)?.text != text) {
                window.shown.push({box: where, text, pieces, buttons});
            }
        }
    };
    new MutationObserver(look).observe(document.body, {subtree: true, childList: true, characterData: true, attributes: true});
}"""


@pytest.mark.parametrize("row", [
    pytest.param(row, id=row.id, marks=[pytest.mark.skip(reason=row.trigger)] if row.id in UNREACHABLE else [])
    for row in MESSAGES])
def test_each_message_shows_in_the_message_dialog(page, row):
    page.evaluate("""async ({server}) => {
        window.requested = [];
        window.answers = {}; window.statuses = {}; window.contentTypes = {}; window.failing = []; window.unreadable = [];
        for(const [route, answer] of Object.entries(server)) {
            window.answers[route] = answer.json ?? answer.text ?? '';
            window.statuses[route] = answer.status ?? 200;
            if(answer.contentType) window.contentTypes[route] = answer.contentType;
            if(answer.fails) window.failing.push(route);
            if(answer.unreadable) window.unreadable.push(route);
        }
        // the dialogs of the frontend: confirm says the next of `confirms`, or yes
        window.app = {extensionManager: {dialog: {confirm: async () => window.confirms?.length ? window.confirms.shift() : true},
                                         toast: {add() {}, addAlert() {}}}};
        window.mod = (name) => import('%s' + name);
        window.until = async (check) => {
            for(let i = 0; i < 100 && !check(); i++) await new Promise((resolve) => setTimeout(resolve, 50));
            if(!check()) throw new Error('not reached: ' + check);
        };
        window.button = (name) => [...document.querySelectorAll('button')].find((button) => button.innerText.trim() == name);
        window.api = (await import('/scripts/api.js')).api;
        window.app_ = (await import('/scripts/app.js')).app;
        await mod('comfyui-gui-builder.js');  // its stylesheet holds the rules of the message dialog
        await until(() => [...document.styleSheets].some((sheet) => sheet.href?.endsWith('comfyui-gui-builder.css')));
    }""" % EXTENSION, {"server": row.server})
    page.evaluate(OBSERVE)
    page.evaluate("async () => { const app = window.app_; %s }" % row.drive)
    try:
        page.wait_for_function("(fragment) => shown.some((seen) => seen.text.includes(fragment))", arg=row.fragment, timeout=5000)
    except TimeoutError:
        raise AssertionError(f"{row.fragment!r} is not shown; shown: {page.evaluate('shown')!r}") from None
    page.wait_for_timeout(200)
    assert [error for error in page.evaluate("errors") if "ResizeObserver loop" not in error] == []

    seen = [shown for shown in page.evaluate("shown") if row.fragment in shown["text"]]
    looks = [(shown["box"], color) for shown in seen for text, color in shown["pieces"] if row.fragment in text]
    # base: [('.comfy-modal', 'rgb(255, 68, 68)')], the error box
    assert {box for box, _ in looks} == {MESSAGE}, looks
    assert {color == ERROR_COLOR for _, color in looks} == {row.failed}, looks
    buttons = {name: color for shown in seen for name, color in shown["buttons"]}
    assert ("Restart" in buttons) == row.restart, buttons
    assert buttons["Close"] != ERROR_COLOR, buttons
