import pytest

from deck.auth import DeviceBook, Pairing, PairingError


def wrong(pairing):
    return "000000" if pairing.code != "000000" else "111111"


def test_a_code_works_once(book):
    pairing = Pairing(book)
    code = pairing.code
    assert book.is_known(pairing.pair(code, "iPad"))
    if pairing.code != code:  # one in a million: the new code is the same
        with pytest.raises(PairingError, match="wrong_code"):
            pairing.pair(code, "Another")


def test_guessing_locks_pairing_and_changes_the_code(book, monkeypatch):
    now = [100.0]
    monkeypatch.setattr("deck.auth.time.monotonic", lambda: now[0])
    codes = []
    pairing = Pairing(book, codes.append)
    for _ in range(5):
        with pytest.raises(PairingError, match="wrong_code"):
            pairing.pair(wrong(pairing), "x")
    assert len(codes) == 2
    with pytest.raises(PairingError, match="locked"):
        pairing.pair(pairing.code, "iPad")
    now[0] += 31
    assert pairing.pair(pairing.code, "iPad")


def test_devices_survive_a_restart_without_storing_the_token(tmp_path):
    path = tmp_path / "devices.json"
    token = DeviceBook(path).add("iPad")
    assert DeviceBook(path).is_known(token)
    assert token not in path.read_text()


def test_revoking_from_another_process_is_noticed(tmp_path):
    path = tmp_path / "devices.json"
    running = DeviceBook(path)
    token = running.add("iPad")
    command = DeviceBook(path)
    assert command.revoke(next(iter(command.list())))
    assert not running.is_known(token)


def test_damaged_file_locks_everyone_out_instead_of_crashing(tmp_path):
    path = tmp_path / "devices.json"
    path.write_text("{broken")
    assert not DeviceBook(path).is_known("anything")
