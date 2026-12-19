import time
from api import signaling


def test_turn_ttl_clamping_bounds():
    assert signaling._clamp_turn_ttl(5) == 60
    assert signaling._clamp_turn_ttl(3600) == 3600
    assert signaling._clamp_turn_ttl(999999) == 86400


def test_turn_credentials_bind_peer_id_and_expiry():
    signaling.configure("unit-test-secret", "1.0.0")
    before = int(time.time())
    username, credential = signaling._turn_credentials("abc-defg-hij", 600)
    exp_str, bound_peer = username.split(":", 1)
    assert bound_peer == "abc-defg-hij"
    assert before + 595 <= int(exp_str) <= before + 605
    assert len(credential) >= 20
