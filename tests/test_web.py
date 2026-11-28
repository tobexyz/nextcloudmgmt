"""Tests for the rights grid and the local web page. No Nextcloud is contacted."""
import http.client
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

import pytest

from toolkit import connection, plain, rights
from toolkit import settings as st
from toolkit.jobs import JobManager
from toolkit.web import App, make_handler

TOKEN = "test-token"


# --- rights grid ----------------------------------------------------------------

def test_grid_shows_effective_level():
    config = rights.load(plain.example_rights_file())
    groups, rows = rights.grid(config)
    assert groups[0] == "all_users"
    first = rows[0]
    assert (first["name"], first["path"]) == ("GroupA", "01_GroupA_Public")
    assert first["cells"]["all_users"] == "read" and first["cells"]["GroupA"] == "edit"
    internal = next(r for r in rows if r["path"] == "02_GroupA_Private/SubGroup1/internal")
    assert internal["cells"]["GroupA"] == "block"


def test_update_changes_cells_deletes_and_adds():
    config = rights.load(plain.example_rights_file())
    groups, _ = rights.grid(config)
    new = rights.update(config, groups, {(0, 0, "GroupB"): "read", (0, 0, "all_users"): ""},
                        delete=[(0, 2)], new_folders=[(1, "/02_GroupB_New/")], new_group="GroupC")
    public = new["groupfolders"][0]["folders"][0]
    assert public == {"path": "01_GroupA_Public", "block": [], "read": ["GroupB"], "write": ["GroupA"]}
    assert "02_GroupA_Archive" not in [f["path"] for f in new["groupfolders"][0]["folders"]]
    assert new["groupfolders"][1]["folders"][-1]["path"] == "02_GroupB_New"
    assert new["global_groups"][-1] == "GroupC"
    # unchanged folders keep their effective rights
    after = rights.grid(new)[1][1]["cells"]
    assert {g: after[g] for g in groups} == rights.grid(config)[1][1]["cells"]
    assert after["GroupC"] == ""


def test_saved_file_is_readable_by_scripts(tmp_path):
    import setup_folder_permissions
    config = rights.load(plain.example_rights_file())
    path = tmp_path / "r.yaml"
    rights.save(path, rights.update(config, rights.groups(config), {}))
    loaded = setup_folder_permissions.load_yaml_config(str(path))
    assert loaded["groupfolders"][0]["name"] == "GroupA"


@pytest.mark.parametrize("name, ok", [("rights.yaml", True), ("a-b_c.yml", True), ("../x.yaml", False),
                                      (".hidden.yaml", False), ("x.txt", False), ("a/b.yaml", False)])
def test_valid_file_name(name, ok):
    assert rights.valid_file_name(name) is ok


# --- jobs -----------------------------------------------------------------------

def wait(job):
    for _ in range(200):
        if not job.running:
            return job
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_job_runs_script_with_stdin(tmp_path, monkeypatch):
    script = tmp_path / "echo_stdin.py"
    script.write_text("import os, sys\nprint('got', sys.stdin.readline().strip(), os.environ['NC_URL'])\nsys.exit(3)\n")
    monkeypatch.setattr(st, "ROOT", tmp_path)
    jobs = JobManager()
    values = dict(st.defaults({}), server_url="https://cloud.example.org")
    job = jobs.start("t", "echo_stdin.py", [], values, lambda j, code: ("ok", f"code {code}", None),
                     stdin_text="secret\n")
    wait(job)
    assert job.output() == "got secret https://cloud.example.org\n"
    assert job.code == 3 and job.result == ("ok", "code 3", None)


def test_only_one_job_at_a_time(tmp_path, monkeypatch):
    script = tmp_path / "slow.py"
    script.write_text("import time\ntime.sleep(0.5)\n")
    monkeypatch.setattr(st, "ROOT", tmp_path)
    jobs = JobManager()
    first = jobs.start("a", "slow.py", [], {})
    assert jobs.start("b", "slow.py", [], {}) is None
    wait(first)
    assert jobs.start("c", "slow.py", [], {}) is not None


# --- web page ---------------------------------------------------------------------

class FakeJobs(JobManager):
    def __init__(self):
        super().__init__()
        self.started = []

    def start(self, title, script, args, values, on_done=None, stdin_text=None, extra_env=None):
        self.started.append((script, [str(a) for a in args], stdin_text, extra_env))
        return _DoneJob(len(self.started))


class _DoneJob:
    def __init__(self, n):
        self.id = str(n)


@pytest.fixture
def server(tmp_path, monkeypatch):
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "a.yaml").write_text(plain.example_rights_file().read_text())
    values = dict(st.defaults({}), server_url="https://cloud.example.org", admin_user="anchor",
                  app_password="pw", language="en", rules_folder=str(rules))
    st.save(values, tmp_path / "settings.yaml")
    monkeypatch.setattr(connection, "group_exists", lambda v, n: False)
    app = App(tmp_path / "settings.yaml", token=TOKEN, jobs=FakeJobs(),
              check=lambda v: [("ok", "conn_login_ok", {"user": "anchor"})])
    holder = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app, holder))
    holder.append(srv)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield app, srv.server_address[1], rules
    srv.shutdown()
    srv.server_close()


def request(port, method, path, form=None, cookie=True, host=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Host": host or f"127.0.0.1:{port}"}
    if cookie:
        headers["Cookie"] = f"nctool={TOKEN}"
    body = None
    if form is not None:
        body = urlencode(form)
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    return resp.status, resp.getheader("Location"), resp.read().decode("utf-8")


def test_needs_token(server):
    app, port, _ = server
    assert request(port, "GET", "/", cookie=False)[0] == 403
    status, location, _ = request(port, "GET", f"/auth?token={TOKEN}", cookie=False)
    assert status == 303 and location == "/"
    assert request(port, "GET", "/auth?token=wrong", cookie=False)[0] == 403


def test_rejects_foreign_host_and_missing_csrf(server):
    app, port, _ = server
    assert request(port, "GET", "/", host="evil.example:80")[0] == 400
    assert request(port, "POST", "/backup/run", form={})[0] == 403
    assert app.jobs.started == []


def test_home_lists_actions(server):
    app, port, _ = server
    status, _, body = request(port, "GET", "/")
    assert status == 200
    assert "Connected to https://cloud.example.org as anchor." in body
    assert "Create a new working group" in body and "Back up the wikis" in body


def test_create_group_flow(server):
    app, port, _ = server
    _, _, body = request(port, "POST", "/create/preview", {"csrf": TOKEN, "name": "x"})
    assert "at least 3 characters" in body
    _, _, body = request(port, "POST", "/create/preview", {"csrf": TOKEN, "name": "WG_Test"})
    assert "02_WG_Test_Internal" in body and 'name="password"' in body
    status, location, _ = request(port, "POST", "/create/run", {"csrf": TOKEN, "name": "WG_Test", "password": "pw!"})
    assert status == 303 and location == "/job/1"
    assert app.jobs.started == [("setup_working_group.py", ["WG_Test"], "pw!\n", {"NC_CONFIRM_PASSWORD_STDIN": "1"})]


def test_rights_edit_and_apply(server):
    app, port, rules = server
    _, _, body = request(port, "GET", "/rights")
    assert "a.yaml" in body and "can only read: all_users" in body
    _, _, body = request(port, "GET", "/rights/edit?file=a.yaml")
    assert 'name="c_0_0_0"' in body
    assert request(port, "GET", "/rights/edit?file=../settings.yaml")[0] == 404
    groups = rights.groups(rights.load(rules / "a.yaml"))
    form = {"csrf": TOKEN, "file": "a.yaml", "newgroup": "GroupC", "c_0_0_0": "block", "nf_0": "02_GroupA_New"}
    form.update({f"g{k}": g for k, g in enumerate(groups)})
    _, _, body = request(port, "POST", "/rights/save", form)
    assert "Saved." in body
    saved = rights.load(rules / "a.yaml")
    assert saved["groupfolders"][0]["folders"][0]["block"] == ["all_users"]
    assert saved["groupfolders"][0]["folders"][-1]["path"] == "02_GroupA_New"
    assert "GroupC" in saved["global_groups"]
    status, location, _ = request(port, "POST", "/rights/apply", {"csrf": TOKEN, "file": "a.yaml"})
    assert status == 303
    assert app.jobs.started[-1][:2] == ("setup_folder_permissions.py", [str(rules / "a.yaml")])


def test_new_rights_file(server):
    app, port, rules = server
    status, location, _ = request(port, "POST", "/rights/new", {"csrf": TOKEN, "file": "team"})
    assert status == 303 and location == "/rights/edit?file=team.yaml"
    assert (rules / "team.yaml").exists()
    _, _, body = request(port, "POST", "/rights/new", {"csrf": TOKEN, "file": "../x.yaml"})
    assert "Please use only letters" in body


def test_settings_keep_password_when_empty(server, tmp_path):
    app, port, _ = server
    form = {"csrf": TOKEN, "language": "de", "server_url": "cloud2.example.org", "admin_user": "anchor",
            "app_password": "", "quota_gb": "20"}
    _, _, body = request(port, "POST", "/settings", form)
    assert "Einstellungen gespeichert." in body
    values, _ = st.load(tmp_path / "settings.yaml", environ={})
    assert values["server_url"] == "https://cloud2.example.org"
    assert values["app_password"] == "pw" and values["quota_gb"] == "20"


def test_report_files_are_restricted(server, tmp_path, monkeypatch):
    app, port, _ = server
    monkeypatch.setattr(plain, "REPORTS", tmp_path)
    (tmp_path / "r.html").write_text("<p>report</p>")
    assert request(port, "GET", "/report-file/r.html")[2] == "<p>report</p>"
    assert request(port, "GET", "/report-file/settings.yaml")[0] == 404
    assert request(port, "GET", "/report-file/../settings.yaml")[0] == 404
