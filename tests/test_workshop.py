"""The short launcher must keep the operator's selected target consistent."""

import json
import subprocess

import pytest

import workshop
from pgmcp.config import Config


@pytest.fixture
def selection(tmp_path, monkeypatch):
    cfg = Config("127.0.0.1", 55432, ["research_lab", "rehearsal_two"], {})
    monkeypatch.setattr(workshop, "HOME", tmp_path)
    monkeypatch.setattr(workshop.Config, "load", lambda: cfg)
    return tmp_path, cfg


def test_replacing_selection_changes_only_the_saved_target(selection):
    home, _ = selection
    existing_data = home / "existing-data"
    existing_data.write_text("keep these observations")
    workshop.save_target("research_lab")
    workshop.save_target("rehearsal_two")
    assert workshop.selected_database() == "rehearsal_two"
    assert existing_data.read_text() == "keep these observations"
    assert not list(home.glob("workshop-*.json"))


def test_failed_rehearsal_preserves_previous_target(selection, monkeypatch):
    home, _ = selection
    workshop.save_target("research_lab")
    original = (home / "workshop.json").read_bytes()
    calls = []
    # The preflight must match the fixed model used by the interactive launcher.
    monkeypatch.setenv("OLLAMA_MODEL", "another-model")
    monkeypatch.setattr(workshop, "ensure_model", lambda: None)

    def fail(*args):
        calls.append(args)
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(workshop, "run_python", fail)
    with pytest.raises(subprocess.CalledProcessError):
        workshop.prepare_demo("rehearsal_two")
    assert calls == [("-u", "-m", "tests.simple_live", "--model", workshop.MODEL)]
    assert (home / "workshop.json").read_bytes() == original


@pytest.mark.parametrize("database", ["postgres", "../outside"])
def test_invalid_target_is_rejected_before_model_or_preflight(selection, monkeypatch, database):
    home, _ = selection

    def unexpected():
        pytest.fail("Invalid target reached model preparation")

    monkeypatch.setattr(workshop, "ensure_model", unexpected)
    with pytest.raises(ValueError):
        workshop.prepare_demo(database)
    assert not (home / "workshop.json").exists()


def test_chat_and_verification_use_the_same_persisted_target(selection, monkeypatch):
    from tests import simple_live

    _, cfg = selection
    workshop.save_target("rehearsal_two")
    calls = []
    verified = []
    monkeypatch.setattr(workshop, "run_python", lambda *args: calls.append(args))
    monkeypatch.setattr(simple_live, "verify_demo", lambda config, db: verified.append((config, db)))
    workshop.chat()
    workshop.verify()
    assert calls == [
        (
            "agent.py",
            "--free",
            "--model",
            workshop.MODEL,
            "--database",
            "rehearsal_two",
            "--focus",
            workshop.FOCUS,
        )
    ]
    assert verified == [(cfg, "rehearsal_two")]
    assert workshop.FOCUS == simple_live.FOCUS


def test_manually_changed_selection_cannot_escape_allowlist(selection, monkeypatch):
    home, _ = selection
    (home / "workshop.json").write_text(json.dumps({"database": "unapproved_lab"}))
    calls = []
    monkeypatch.setattr(workshop, "run_python", lambda *args: calls.append(args))
    with pytest.raises(ValueError, match="allowlist"):
        workshop.chat()
    assert not calls
