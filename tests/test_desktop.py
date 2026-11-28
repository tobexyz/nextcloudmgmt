"""Tests for the desktop window. Skipped where Tkinter or a display is missing."""
import os
import time

import pytest

tk = pytest.importorskip("tkinter")

from toolkit import plain, rights  # noqa: E402
from toolkit import settings as st  # noqa: E402


@pytest.fixture
def root():
    if os.name != "nt" and not os.environ.get("DISPLAY"):
        pytest.skip("no display (run with xvfb-run)")
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk cannot start here")
    r.withdraw()
    yield r
    r.destroy()


class FakeJobs:
    def __init__(self):
        self.started = []
        self.jobs = {}

    def busy(self):
        return False

    def start(self, title, script, args, values, on_done=None, stdin_text=None, extra_env=None):
        self.started.append((script, [str(a) for a in args], stdin_text, extra_env))
        return None


def make_app(root, tmp_path, **values):
    from toolkit.desktop import DesktopApp
    rules = tmp_path / "rules"
    rules.mkdir(exist_ok=True)
    (rules / "a.yaml").write_text(plain.example_rights_file().read_text())
    base = dict(st.defaults({}), server_url="https://cloud.example.org", admin_user="anchor", app_password="pw",
                language="en", rules_folder=str(rules))
    base.update(values)
    st.save(base, tmp_path / "settings.yaml")
    jobs = FakeJobs()
    app = DesktopApp(root, tmp_path / "settings.yaml", jobs=jobs,
                     check=lambda v: [("ok", "conn_login_ok", {"user": "anchor"})],
                     open_url=lambda url: None, group_exists=lambda v, n: False)
    return app, jobs, rules


def texts(widget):
    """All label/button texts below a widget."""
    found = []
    for child in widget.winfo_children():
        try:
            found.append(str(child.cget("text")))
        except tk.TclError:
            pass
        found += texts(child)
    return found


def pump(root, seconds=0.5):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.02)


def test_first_start_opens_settings(root, tmp_path):
    app, _, _ = make_app(root, tmp_path, server_url="", app_password="")
    assert "Settings" in texts(app.content)


def test_home_shows_connection_and_actions(root, tmp_path):
    app, _, _ = make_app(root, tmp_path)
    pump(root)
    shown = texts(app.content)
    assert any("Connected to https://cloud.example.org as anchor." in s for s in shown)
    assert "Create a new working group" in shown


def test_create_group_passes_password_via_stdin(root, tmp_path):
    app, jobs, _ = make_app(root, tmp_path)
    app.show_plan("WG_Test", False)
    assert any("02_WG_Test_Internal" in s for s in texts(app.content))
    entry = [w for w in app.content.winfo_children()[1].winfo_children() if isinstance(w, tk.ttk.Entry)][0]
    entry.insert(0, "secret")
    buttons = [b for f in app.content.winfo_children()[1].winfo_children() if isinstance(f, tk.ttk.Frame)
               for b in f.winfo_children()]
    [b for b in buttons if str(b.cget("text")) == "Create the working group"][0].invoke()
    assert jobs.started == [("setup_working_group.py", ["WG_Test"], "secret\n", {"NC_CONFIRM_PASSWORD_STDIN": "1"})]


def test_rights_editor_saves_changes(root, tmp_path):
    app, _, rules = make_app(root, tmp_path)
    path = rules / "a.yaml"
    app.show_rights_editor(path)
    combos = []

    def collect(w):
        for c in w.winfo_children():
            if isinstance(c, tk.ttk.Combobox):
                combos.append(c)
            collect(c)
    collect(app.content)
    groups = rights.groups(rights.load(path))
    assert len(combos) == len(groups) * 14
    combos[0].set("no access")          # first folder, first group (all_users)
    save = [b for b in app.content.winfo_children()[1].winfo_children()[-1].winfo_children()
            if str(b.cget("text")) == "Save"][0]
    save.invoke()
    assert rights.load(path)["groupfolders"][0]["folders"][0]["block"] == ["all_users"]
    assert any("Saved." in s for s in texts(app.content))


def test_settings_save_keeps_password(root, tmp_path):
    app, _, _ = make_app(root, tmp_path)
    app.show_settings()
    app.vars["server_url"].set("cloud2.example.org")
    buttons = []

    def collect(w):
        for c in w.winfo_children():
            if isinstance(c, tk.ttk.Button):
                buttons.append(c)
            collect(c)
    collect(app.content)
    [b for b in buttons if str(b.cget("text")) == "Save and test the connection"][0].invoke()
    pump(root)
    values, _ = st.load(tmp_path / "settings.yaml", environ={})
    assert values["server_url"] == "https://cloud2.example.org"
    assert values["app_password"] == "pw"
