"""OCS v1 answers HTTP 200 on errors; ocs_ok must look at meta.statuscode."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _key, _value in {
    "NC_URL": "http://nextcloud.invalid",
    "NC_ANCHOR_USER": "anchor_user",
    "NC_ANCHOR_APP_PW": "not-a-real-password",
    "NC_QUOTA_GB": "1",
    "NC_SUBFOLDERS": "Public,Private",
    "NC_PUBLIC_SUBFOLDER": "Public",
}.items():
    os.environ.setdefault(_key, _value)

import pytest  # noqa: E402

import setup_folder_permissions  # noqa: E402
import setup_working_group  # noqa: E402


class _Resp:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def ocs(code, message=""):
    return {"ocs": {"meta": {"statuscode": code, "message": message}, "data": {}}}


@pytest.mark.parametrize("module", [setup_working_group, setup_folder_permissions])
@pytest.mark.parametrize("resp, ok", [
    (_Resp(200, ocs(100)), True),             # v1 ok
    (_Resp(200, ocs(200)), True),             # v2 ok
    (_Resp(200, ocs(102, "group exists")), False),
    (_Resp(200, ocs(997, "Unauthorised")), False),
    (_Resp(200, None, "plain"), True),        # no OCS body: HTTP status decides
    (_Resp(404, ocs(404)), False),
    (_Resp(500, None, "boom"), False),
])
def test_ocs_ok(module, resp, ok):
    assert module.ocs_ok(resp) is ok


def test_ocs_error_mentions_ocs_message():
    msg = setup_working_group.ocs_error(_Resp(200, ocs(997, "Unauthorised")))
    assert "997" in msg and "Unauthorised" in msg
