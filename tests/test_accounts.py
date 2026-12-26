import asyncio
from pathlib import Path
from uuid import uuid4

import pytest

from sunhive_immich.adapters.account_secrets import AccountSecrets
from sunhive_immich.adapters.database.sqlite.accounts import AccountRepository
from sunhive_immich.application.accounts import Accounts
from sunhive_immich.domain.accounts import AccountBinding, VerifiedAccount
from sunhive_immich.domain.photos import Unavailable

_OWNER = uuid4()
_OTHER = uuid4()
_HOST = "immich.example.invalid"
_PERMISSIONS = frozenset({"user.read", "asset.read", "asset.view", "album.read"})


def test_link_and_secret_revisions_survive_restart(tmp_path: Path):
    async def scenario():
        tmp_path.chmod(0o700)

        async def verify(host, key):
            assert host == _HOST
            owner = _OTHER if key == "different-generated-owner" else _OWNER
            return VerifiedAccount(owner, _PERMISSIONS, "4.0.0")

        def opened():
            return Accounts(AccountRepository(tmp_path), AccountSecrets(tmp_path), verify)

        accounts = opened()
        original = await accounts.add_connection("Synthetic", _HOST, "fixture-first", _OWNER)
        link = await accounts.add_link(
            "fixture-sub", "fixture-client", original.id, frozenset({"edit"})
        )
        old = AccountBinding(original, link)
        await accounts.require_binding(old)

        with pytest.raises(Unavailable):
            await accounts.rotate_key(original.id, "different-generated-owner")
        assert await accounts.key(original) == "fixture-first"
        rotated = await accounts.rotate_key(original.id, "fixture-replacement")
        assert rotated.id == original.id
        assert rotated.owner == original.owner
        assert rotated.revision == original.revision + 1
        assert rotated.secret_id != original.secret_id
        assert all(path.stat().st_mode & 0o777 == 0o600 for path in tmp_path.glob("immich-*.key"))
        accounts = opened()
        snapshot = await accounts.snapshot()
        assert snapshot.connections == (rotated,)
        assert snapshot.links == (link,)
        assert [item.action for item in snapshot.activity] == [
            "key_rotated",
            "link_enabled",
            "connection_added",
        ]
        assert b"fixture-replacement" not in (tmp_path / "sunhive-accounts.sqlite3").read_bytes()
        with pytest.raises(Unavailable):
            await accounts.require_binding(old)
        with pytest.raises(Unavailable):
            await accounts.key(original)
        assert await accounts.key(rotated) == "fixture-replacement"
        await accounts.require_binding(AccountBinding(rotated, link))

        await accounts.disable_link(link.id)
        with pytest.raises(Unavailable):
            await accounts.require_binding(AccountBinding(rotated, link))
        replacement = await accounts.add_link(
            "fixture-sub", "fixture-client", rotated.id, frozenset({"metadata"})
        )
        assert replacement.id == link.id and replacement.revision > link.revision
        await accounts.require_binding(AccountBinding(rotated, replacement))

        await accounts.disable_connection(rotated.id)
        with pytest.raises(Unavailable):
            await accounts.require_binding(AccountBinding(rotated, replacement))
        with pytest.raises(Unavailable):
            await accounts.add_link("other", "fixture-client", rotated.id, frozenset({"edit"}))
        assert not (await accounts.snapshot()).links[0].enabled

    asyncio.run(scenario())


def test_refused_link_and_duplicate_connection_leave_no_records_or_new_key(tmp_path: Path):
    async def scenario():
        tmp_path.chmod(0o700)

        async def verify(host, key):
            if key == "fixture-wildcard":
                return VerifiedAccount(_OWNER, frozenset({"all"}), "4.0.0")
            if key == "fixture-admin":
                return VerifiedAccount(_OWNER, _PERMISSIONS, "4.0.0", True)
            return VerifiedAccount(_OWNER, _PERMISSIONS, "4.0.0")

        accounts = Accounts(AccountRepository(tmp_path), AccountSecrets(tmp_path), verify)
        for key in ("fixture-wildcard", "fixture-admin"):
            with pytest.raises(Unavailable):
                await accounts.add_connection("Fixture", _HOST, key, _OWNER)
        with pytest.raises(Unavailable):
            await accounts.add_connection("Fixture", _HOST, "fixture-key", _OTHER)
        record = await accounts.add_connection("Fixture", _HOST, "fixture-key", _OWNER)
        with pytest.raises(Unavailable):
            await accounts.add_connection("Duplicate", _HOST, "other-fixture-key", _OWNER)
        assert len(list(tmp_path.glob("immich-*.key"))) == 1
        with pytest.raises(Unavailable):
            await accounts.add_link("fixture-sub", "fixture-client", record.id, frozenset({"all"}))
        await accounts.add_link("fixture-sub", "fixture-client", record.id, frozenset({"edit"}))
        with pytest.raises(Unavailable):
            await accounts.add_link("other-sub", "fixture-client", record.id, frozenset({"edit"}))
        snapshot = await accounts.snapshot()
        assert len(snapshot.connections) == 1
        assert len(snapshot.links) == 1
        assert len(snapshot.activity) == 2

    asyncio.run(scenario())


def test_account_store_rejects_key_aliases_and_public_permissions(tmp_path: Path):
    tmp_path.chmod(0o700)
    secrets = AccountSecrets(tmp_path)
    uid = uuid4()
    path = tmp_path / f"immich-{uid.hex}.key"
    other = tmp_path / "unrelated.txt"
    other.write_text("unrelated")
    path.symlink_to(other)
    with pytest.raises(Unavailable):
        secrets.create(uid, "fixture")
    with pytest.raises(Unavailable):
        secrets.read(uid)
    assert other.read_text() == "unrelated"
    path.unlink()
    secrets.create(uid, "fixture")
    path.chmod(0o644)
    with pytest.raises(Unavailable):
        secrets.read(uid)
    tmp_path.chmod(0o755)
    with pytest.raises(Unavailable):
        AccountRepository(tmp_path)


def test_account_store_cannot_be_rebound_to_a_different_issuer(tmp_path: Path):
    tmp_path.chmod(0o700)
    issuer = "https://identity.example.invalid/realms/disposable"
    AccountRepository(tmp_path, issuer)
    AccountRepository(tmp_path, issuer)
    with pytest.raises(Unavailable):
        AccountRepository(tmp_path, "https://different.example.invalid/realms/disposable")


def test_concurrent_rotations_commit_one_key_and_one_audit_entry(tmp_path: Path):
    async def scenario():
        tmp_path.chmod(0o700)
        entered = 0
        ready = asyncio.Event()

        async def verify(host, key):
            nonlocal entered
            if key != "fixture-first":
                entered += 1
                if entered == 2:
                    ready.set()
                await ready.wait()
            return VerifiedAccount(_OWNER, _PERMISSIONS, "4.0.0")

        accounts = Accounts(AccountRepository(tmp_path), AccountSecrets(tmp_path), verify)
        original = await accounts.add_connection("Synthetic", _HOST, "fixture-first", _OWNER)
        results = await asyncio.gather(
            accounts.rotate_key(original.id, "fixture-left"),
            accounts.rotate_key(original.id, "fixture-right"),
            return_exceptions=True,
        )
        assert sum(isinstance(item, Unavailable) for item in results) == 1
        snapshot = await accounts.snapshot()
        assert len(snapshot.connections) == 1
        winner = snapshot.connections[0]
        assert winner.revision == original.revision + 1
        assert await accounts.key(winner) in {"fixture-left", "fixture-right"}
        assert [item.action for item in snapshot.activity] == ["key_rotated", "connection_added"]
        assert len(list(tmp_path.glob("immich-*.key"))) == 2

    asyncio.run(scenario())
