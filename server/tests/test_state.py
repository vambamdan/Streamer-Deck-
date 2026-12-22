from deck.state import StateStore


def test_patch_updates_state_and_notifies_with_next_revision():
    store, seen = StateStore({"obs": {"scene": "A", "scenes": []}}), []
    store.subscribe(seen.append)
    store.patch({"obs.scene": "B"})
    assert seen == [{"type": "patch", "rev": 1, "changes": {"obs.scene": "B"}}]
    assert store.snapshot() == {"type": "state", "rev": 1, "state": {"obs": {"scene": "B", "scenes": []}}}


def test_unchanged_values_send_nothing():
    store, seen = StateStore({"obs": {"scene": "A"}}), []
    store.subscribe(seen.append)
    store.patch({"obs.scene": "A"})
    assert seen == [] and store.snapshot()["rev"] == 0


def test_unsubscribe_stops_updates():
    store, seen = StateStore({"obs": {"scene": "A"}}), []
    store.subscribe(seen.append)()
    store.patch({"obs.scene": "B"})
    assert seen == []


def test_snapshot_cannot_change_the_store():
    store = StateStore({"obs": {"scenes": ["A"]}})
    store.snapshot()["state"]["obs"]["scenes"].append("B")
    assert store.get("obs.scenes") == ["A"]
