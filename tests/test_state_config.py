"""State (SQLite) and config tests — no network."""

import os

from satswatch.config import Config, load_config, save_config
from satswatch.state import State


def test_state_addresses(tmp_path):
    st = State(tmp_path / "s.db")
    assert st.list_addresses() == []
    assert st.add_address("bc1qaaa", "donations") is True
    assert st.add_address("bc1qaaa") is False  # duplicate
    assert st.is_watched("bc1qaaa") is True
    assert st.is_watched("bc1qbbb") is False
    assert len(st.list_addresses()) == 1
    assert st.remove_address("bc1qaaa") is True
    assert st.remove_address("bc1qaaa") is False
    st.close()


def test_state_seen_txs(tmp_path):
    st = State(tmp_path / "s.db")
    st.add_address("bc1qaaa")
    assert st.is_seen("tx1", "bc1qaaa") is False
    st.mark_seen("tx1", "bc1qaaa", "received", 210_000, 3, announced=False)
    assert st.is_seen("tx1", "bc1qaaa") is True
    st.mark_announced("tx1", "bc1qaaa")
    seen = st.get_seen("bc1qaaa")
    assert len(seen) == 1
    assert seen[0]["announced"] == 1
    assert seen[0]["amount_sats"] == 210_000
    st.update_confirmations("tx1", "bc1qaaa", 6)
    assert st.get_seen("bc1qaaa")[0]["confirmations"] == 6
    st.close()


def test_state_meta(tmp_path):
    st = State(tmp_path / "s.db")
    assert st.get_meta("tip_height") is None
    st.set_meta("tip_height", "900002")
    assert st.get_meta("tip_height") == "900002"
    st.set_meta("tip_height", "900003")
    assert st.get_meta("tip_height") == "900003"
    st.close()


def test_config_defaults_and_env(tmp_path, monkeypatch):
    monkeypatch.delenv("SATSWATCH_NOSTR_KEY", raising=False)
    cfg = load_config(tmp_path / "nonexistent.toml")
    assert cfg.esplora_url == "https://mempool.space/api"
    assert cfg.poll_interval == 60.0
    assert len(cfg.relays) == 3
    assert cfg.nostr_key_hex is None

    monkeypatch.setenv("SATSWATCH_NOSTR_KEY", "ab" * 32)
    cfg = load_config(tmp_path / "nonexistent.toml")
    assert cfg.nostr_key_hex == "ab" * 32


def test_config_roundtrip_never_writes_key(tmp_path, monkeypatch):
    monkeypatch.setenv("SATSWATCH_NOSTR_KEY", "cd" * 32)
    cfg = Config(
        esplora_url="http://localhost:3000/api",
        poll_interval=30.0,
        relays=["wss://relay.example"],
        data_dir=tmp_path / "data",
    )
    cfg.nostr_key_hex = "cd" * 32
    path = save_config(cfg, tmp_path / "config.toml")
    text = path.read_text()
    assert "cd" * 32 not in text  # key must never be persisted
    assert "SATSWATCH_NOSTR_KEY" in text

    loaded = load_config(path)
    assert loaded.esplora_url == "http://localhost:3000/api"
    assert loaded.poll_interval == 30.0
    assert loaded.relays == ["wss://relay.example"]
    assert str(loaded.data_dir) == str(tmp_path / "data")
    assert loaded.nostr_key_hex == "cd" * 32  # from env, not from file
