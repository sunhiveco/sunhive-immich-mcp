"""Exercise the archive through the workbench interface without database handles."""

from contextlib import closing
from uuid import uuid4

import pytest

from sunhive_immich.adapters.archive import LocalArchive
from sunhive_immich.domain.archive import MAX_ARCHIVE_BYTES, Rendition, digest
from sunhive_immich.domain.operations import Refused
from sunhive_immich.domain.photos import Unavailable

NAME = "sunhive-demo.sqlite3"


def branch(source):
    return tuple(Rendition(source, digest(b"root"), b"preview" * n, ("{}",) * n) for n in (1, 2))


def test_rollback_after_second_write(tmp_path, monkeypatch):
    source = uuid4()
    versions = branch(source)
    with closing(LocalArchive(tmp_path)) as store:
        load = store.image
        seen = []

        def interrupted(root, version):
            seen.append(load(root, version))
            if len(seen) == 2:
                raise Unavailable
            return seen[-1]

        monkeypatch.setattr(store, "image", interrupted)
        with pytest.raises(Unavailable):
            store.apply(source, 0, None, versions)
        assert seen == [v.content for v in versions]
        assert store.history(source).revision == 0
    with closing(LocalArchive(tmp_path)) as reopened:
        assert not reopened.history(source).entries
        history = reopened.apply(source, 0, None, versions)
        assert len(history.entries) == 2 and history.revision == 1
        with pytest.raises(Refused):
            reopened.apply(source, 0, None, versions)
        assert reopened.history(source) == history


def test_capacity_charges_only_new_versions():
    source = uuid4()
    versions = branch(source)
    with closing(LocalArchive()) as store:
        history = store.apply(source, 0, None, versions[:1])
        with pytest.raises(Refused):
            history.plan(1, None, versions, MAX_ARCHIVE_BYTES)
        plan = history.plan(1, None, versions, MAX_ARCHIVE_BYTES - len(versions[1].content))
        assert [item.existing for item in plan] == [True, False]
        with pytest.raises(Refused):
            store.apply(source, 1, None, versions[1:])
        with pytest.raises(Refused):
            store.apply(source, 1, None, (Rendition(source, digest(b"changed"), b"x", ("a",)),))


def test_safe_file_and_closed_repository(tmp_path):
    store = LocalArchive(tmp_path)
    assert not hasattr(store, "db")
    assert (tmp_path / NAME).stat().st_mode & 0o777 == 0o600
    store.close()
    with pytest.raises(Unavailable) as caught:
        store.history(uuid4())
    assert not str(caught.value)


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
def test_reject_symlinks_including_recovery_files(tmp_path, suffix):
    target = tmp_path / "untouched"
    target.write_bytes(b"marker")
    (tmp_path / (NAME + suffix)).symlink_to(target)
    with pytest.raises(Unavailable):
        LocalArchive(tmp_path)
    assert target.read_bytes() == b"marker"


def test_reject_shared_paths(tmp_path):
    tmp_path.chmod(0o755)
    with pytest.raises(Unavailable):
        LocalArchive(tmp_path)
    tmp_path.chmod(0o700)
    path = tmp_path / NAME
    path.touch(mode=0o600)
    path.chmod(0o644)
    with pytest.raises(Unavailable):
        LocalArchive(tmp_path)
    path.chmod(0o600)
    (tmp_path / "alias").hardlink_to(path)
    with pytest.raises(Unavailable):
        LocalArchive(tmp_path)


def test_failed_migration_rolls_back_and_retries(tmp_path, monkeypatch):
    def fail_validation(_):
        raise ValueError("private schema details")

    with monkeypatch.context() as patch:
        patch.setattr("sunhive_immich.adapters.database.sqlite._schema._normalize", fail_validation)
        with pytest.raises(Unavailable) as caught:
            LocalArchive(tmp_path)
        assert not str(caught.value)
    assert (tmp_path / NAME).stat().st_size == 0
    with closing(LocalArchive(tmp_path)) as store:
        assert store.history(uuid4()).revision == 0


@pytest.mark.parametrize("corrupt", [True, False])
def test_invalid_or_future_archive_unchanged(tmp_path, corrupt):
    with closing(LocalArchive(tmp_path)):
        pass
    path = tmp_path / NAME
    raw = bytearray(path.read_bytes())
    # File header offset 60 holds the application schema version.
    raw[60:64] = (999).to_bytes(4)
    data = b"invalid database" if corrupt else bytes(raw)
    path.write_bytes(data)
    with pytest.raises(Unavailable) as caught:
        LocalArchive(tmp_path)
    assert not str(caught.value)
    assert path.read_bytes() == data
