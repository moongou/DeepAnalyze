from haisee_handoff import HaiSeeHandoffStore, is_loopback_client


def test_handoff_store_returns_then_consumes_a_handoff() -> None:
    store = HaiSeeHandoffStore()
    handoff_id = store.create(
        {"source_task_id": "task_001", "title": "风险任务", "prompt": "请开展数据分析"}
    )

    handoff = store.get(handoff_id)

    assert handoff is not None
    assert handoff.prompt == "请开展数据分析"
    assert store.consume(handoff_id) is True
    assert store.get(handoff_id) is None


def test_handoff_allows_only_loopback_clients() -> None:
    assert is_loopback_client("127.0.0.1") is True
    assert is_loopback_client("::1") is True
    assert is_loopback_client("192.168.1.20") is False
