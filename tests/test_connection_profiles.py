import asyncio
import json

import httpx
import psycopg
import pytest

import day5
from pgmcp import profiles
from pgmcp.profiles import Profile

LOCAL = dict(
    name="Research",
    mode="local",
    host="127.0.0.1",
    port=5432,
    user="lab_reader",
    maintenance="postgres",
    sslmode="prefer",
)


@pytest.mark.parametrize(
    "change",
    [
        {"host": "db.example.org"},
        {"mode": "remote", "sslmode": "prefer"},
        {"host": "localhost,example.org", "mode": "remote", "sslmode": "verify-full"},
        {"port": 65536},
        {"port": 0},
        {"user": ""},
        {"name": "Workshop"},
    ],
)
def test_invalid_profile(change):
    with pytest.raises(ValueError):
        Profile.parse({**LOCAL, **change})


def test_profiles_are_public_fields_only(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles, "HOME", tmp_path)
    profile = Profile.parse(dict(LOCAL, password="never-save", writes=True))
    assert profiles.store_profile(profile) == [LOCAL]
    assert profiles.profiles() == [LOCAL]
    assert "never-save" not in (tmp_path / "profiles.json").read_text()
    edited = Profile.parse(dict(LOCAL, port=5440))
    assert profiles.store_profile(edited) == [dict(LOCAL, port=5440)]
    assert profiles.store_profile(edited, remove=True) == []


def test_switch_and_disconnect(monkeypatch):
    monkeypatch.setattr(day5, "state", {})
    monkeypatch.setattr(day5, "external", None)
    monkeypatch.setattr(day5, "workshop_db", None)
    day5.fresh()
    original = day5.state["db"]
    catalog = [dict(name="demo", selectable=True, exists=True, reason="")]

    def fake_probe(profile, password, writes):
        if password != "session-only":
            raise psycopg.OperationalError("sensitive details")
        cfg = day5.WebConfig(
            profile.host, profile.port, [], {"reader": [profile.user, password]}, access="reader"
        )
        return cfg, catalog, True

    monkeypatch.setattr(day5, "probe", fake_probe)

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=day5.app), base_url=day5.URL
        ) as client:

            async def post(action, **kw):
                params = dict(
                    action=action, profile=LOCAL, password="session-only", session=day5.state["session"]
                )
                response = await client.post(
                    "/", headers={"origin": day5.URL, "x-lab": day5.KEY}, json={**params, **kw}
                )
                assert "session-only" not in response.text
                assert "sensitive details" not in response.text
                return response.json()

            assert "message" in await post("testProfile")
            assert day5.external is None
            old = day5.state["session"]
            connected = (await post("connectProfile"))["state"]
            assert connected["access"] == "reader" and not connected["guided"]
            assert connected["catalog"] == catalog
            assert "error" in await post("disconnect", session=old)
            assert "error" in await post("connectProfile", password="wrong")
            assert day5.external is not None
            assert (await post("disconnect"))["state"]["mode"] == "offline"
            assert day5.external is None
            assert (await post("workshop"))["state"]["db"] == original
            assert day5.state["guided"]

    asyncio.run(check())


def test_real_profile_when_requested():
    """Optional integration test against a disposable operator-supplied profile."""
    import os

    if not os.getenv("PGMCP_TEST_PROFILE"):
        pytest.skip("No disposable server supplied")
    profile = Profile.parse(json.loads(os.environ["PGMCP_TEST_PROFILE"]))
    password = os.environ["PGMCP_TEST_PASSWORD"]
    with pytest.raises(psycopg.Error):
        day5.probe(profile, password + "-wrong", False)
    cfg, catalog, tls = day5.probe(profile, password, False)
    assert cfg.access == "reader"
    assert any(db["selectable"] for db in catalog)
    if profile.mode == "remote":
        assert tls
    if os.getenv("PGMCP_TEST_MISMATCH"):
        with pytest.raises(psycopg.Error):
            day5.probe(
                Profile.parse(
                    dict(
                        json.loads(os.environ["PGMCP_TEST_PROFILE"]),
                        host=os.environ["PGMCP_TEST_MISMATCH"],
                    )
                ),
                password,
                False,
            )
