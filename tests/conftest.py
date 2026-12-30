import pytest


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    for var in ("HOME", "USERPROFILE", "LOCALAPPDATA"):
        monkeypatch.setenv(var, str(tmp_path))
    for kind in ["CACHE", "CONFIG", "DATA"]:
        monkeypatch.setenv("XDG_" + kind + "_HOME", str(tmp_path / kind))
