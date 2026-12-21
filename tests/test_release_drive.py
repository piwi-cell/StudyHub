import pytest
import release_drive as release


def test_gate():
    merge = dict(merged_at="today", base=dict(ref="main"), merge_commit_sha="abc")
    run = dict(head_sha="abc", head_branch="main", event="push", id=1, conclusion="success")
    assert release.eligible("abc", [merge], [run])
    assert not release.eligible("abc", [], [run])
    for change in [dict(event="pull_request"), dict(head_sha="def"), dict(conclusion=None), dict(conclusion="failure")]:
        assert not release.eligible("abc", [merge], [dict(run, **change)])


@pytest.mark.parametrize("case", ["ok", "public", "race", "checksum", "acl", "network"])
def test_publish(monkeypatch, tmp_path, case):
    meta = dict(
        id=release.FILE,
        name="StudyHub-Startpaket.zip",
        ownedByMe=True,
        trashed=False,
        permissions=[dict(id="1", type="user", role="owner")],
        version="1",
        sha256Checksum=release.digest(b"old"),
    )
    calls = []
    if case == "public":
        meta["permissions"].append(dict(id="2", type="anyone", role="reader"))

    def drive(access, data=None, download=False, fields=None):
        if download:
            return b"old"
        if data is not None:
            calls.append(data)
            meta["properties"] = fields
            if case == "network":
                raise OSError()
            if case != "checksum":
                meta["sha256Checksum"] = release.digest(data)
            if case == "acl":
                meta["permissions"].append(dict(id="3", type="user", role="reader"))
        return meta

    monkeypatch.setattr(release, "HOME", tmp_path)
    monkeypatch.setattr(release, "token", lambda: "test")
    monkeypatch.setattr(release, "ready", lambda sha: case != "race")
    monkeypatch.setattr(release, "drive", drive)
    if case in ("ok", "race"):
        release.publish("abc", b"new", {"build": "abc"})
    else:
        with pytest.raises((ValueError, OSError)):
            release.publish("abc", b"new", {"build": "abc"})
    assert calls == ([] if case in ("race", "public") else [b"new"])
    assert (tmp_path / "stand").exists() == (case == "ok")
    assert (tmp_path / "offen").exists() == (case in ("checksum", "acl", "network"))
    if calls:
        assert (tmp_path / "vorher.zip").read_bytes() == b"old"
