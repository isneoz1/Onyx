from __future__ import annotations

from onyx.discord_rpc import DiscordRPC, decode_frame, encode_frame


def test_frame_roundtrip():
    payload = {"cmd": "SET_ACTIVITY", "nonce": "abc"}
    op, decoded = decode_frame(encode_frame(1, payload))
    assert op == 1
    assert decoded == payload


def test_connect_without_client_id_is_false():
    rpc = DiscordRPC("")
    assert rpc.connect() is False
    assert not rpc.connected


def test_set_activity_without_connection_is_false():
    rpc = DiscordRPC("123")
    assert rpc.set_activity("x", "y") is False
