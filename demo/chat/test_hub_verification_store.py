"""Verification evidence is private, bounded, atomic and tied to resource configuration."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from threading import Event

import pytest

import hub_verification_store as store


def record(resource="resource-a", identity="model-a", **extra):
    return {"capability":"llm.chat","task":"analysis","resource_id":resource,
            "configuration_identity":identity,"status":"passed","tested_at":"2026-10-27T06:00:00Z",
            "latency_ms":123,"actual_model":"model-a","trace_id":"trace-a",
            "message":"测试成功","checks":[{"stage":"route","status":"passed","message":"路由通过"}],**extra}


def test_read_without_evidence_does_not_create_account(tmp_path):
    root=tmp_path/"alice"
    assert store.read_verification(root,"llm.chat","analysis","resource-a","model-a") is None
    assert not root.exists()


def test_roundtrip_is_scoped_to_account_task_resource_and_configuration(tmp_path):
    root=tmp_path/"alice"
    result=store.write_verification(root,record())
    assert result["status"]=="passed"
    assert store.read_verification(root,"llm.chat","analysis","resource-a","model-a")==result
    assert store.read_verification(root,"llm.chat","chat","resource-a","model-a") is None
    assert store.read_verification(root,"llm.chat","analysis","resource-b","model-a") is None
    assert store.read_verification(root,"llm.chat","analysis","resource-a","model-b") is None
    assert store.read_verification(tmp_path/"bob","llm.chat","analysis","resource-a","model-a") is None


def test_only_safe_bounded_metadata_is_written_without_mutating_input(tmp_path):
    raw=record(prompt="SECRET_PROMPT",rows=["SECRET_ROW"],password="SECRET_PASSWORD",
        message="检查 https://secret.local/v1 password=SECRET_VALUE",
        checks=[{"stage":"query","status":"partial","message":"缺少权限","repair_hint":"配置只读权限",
                 "latency_ms":3,"code":"PERMISSION_DENIED","trace_id":"trace","resource_id":"resource-a",
                 "row_count":1,"rows":["SECRET_VALUE"],"sql":"SELECT secret"}],
        db_type="postgresql",table_count=3,metadata_readable=True,query_ok=False)
    before=json.dumps(raw,ensure_ascii=False)
    saved=store.write_verification(tmp_path,raw)
    assert json.dumps(raw,ensure_ascii=False)==before
    text=json.dumps(saved,ensure_ascii=False)
    assert "SECRET" not in text and "secret.local" not in text and "SELECT" not in text
    assert saved["checks"][0]["repair_hint"]=="配置只读权限"
    assert saved["checks"][0]["row_count"]==1 and saved["table_count"]==3


def test_latest_attempt_replaces_success_with_failure(tmp_path):
    store.write_verification(tmp_path,record())
    store.write_verification(tmp_path,record(status="failed",message="调用失败"))
    assert store.read_verification(tmp_path,"llm.chat","analysis","resource-a","model-a")["status"]=="failed"


def test_store_has_fixed_record_and_file_budgets(tmp_path):
    for index in range(store.MAX_RECORDS+5):
        store.write_verification(tmp_path,record(resource=f"resource-{index}",message="x"*10000))
    payload=json.loads((tmp_path/store.VERIFICATION_FILE).read_text())
    assert len(payload["records"])==store.MAX_RECORDS
    assert (tmp_path/store.VERIFICATION_FILE).stat().st_size<=store.MAX_STORE_BYTES
    assert store.read_verification(tmp_path,"llm.chat","analysis","resource-0","model-a") is None


@pytest.mark.parametrize("change", [{"status":"success"},{"tested_at":"no-time"},{"resource_id":"../secret"},
                                   {"latency_ms":-1},{"latency_ms":True}])
def test_invalid_evidence_is_rejected_before_writing(tmp_path,change):
    with pytest.raises(store.VerificationStoreError):
        store.write_verification(tmp_path,record(**change))
    assert not (tmp_path/store.VERIFICATION_FILE).exists()


def test_corrupt_store_is_not_silently_replaced(tmp_path):
    path=tmp_path/store.VERIFICATION_FILE
    path.write_text("broken")
    with pytest.raises(store.VerificationStoreError):
        store.write_verification(tmp_path,record())
    assert path.read_text()=="broken"
    with pytest.raises(store.VerificationStoreError):
        store.read_verification(tmp_path,"llm.chat","analysis","resource-a","model-a")


def test_failed_atomic_write_keeps_previous_evidence(tmp_path,monkeypatch):
    store.write_verification(tmp_path,record())
    path=tmp_path/store.VERIFICATION_FILE
    before=path.read_bytes()
    def reject(*args):
        raise OSError("disk unavailable")
    monkeypatch.setattr(Path,"replace",reject)
    with pytest.raises(store.VerificationStoreError):
        store.write_verification(tmp_path,record(status="failed"))
    assert path.read_bytes()==before


def test_parallel_evidence_writes_preserve_both_resources(tmp_path):
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda value:store.write_verification(tmp_path,record(resource=value)),["one","two"]))
    assert len(results)==2
    assert store.read_verification(tmp_path,"llm.chat","analysis","one","model-a")
    assert store.read_verification(tmp_path,"llm.chat","analysis","two","model-a")


def test_verification_slot_blocks_only_same_account_and_releases_after_failure(tmp_path):
    with store.verification_slot(tmp_path/"alice"):
        with pytest.raises(store.VerificationBusyError):
            with store.verification_slot(tmp_path/"alice"):
                pytest.fail("must not acquire twice")
        with store.verification_slot(tmp_path/"bob"):
            pass
    with pytest.raises(RuntimeError):
        with store.verification_slot(tmp_path/"alice"):
            raise RuntimeError("test failure")
    with store.verification_slot(tmp_path/"alice"):
        pass


def test_store_rejects_symlinked_account_or_evidence_file(tmp_path):
    target=tmp_path/"target"
    target.mkdir()
    link=tmp_path/"link"
    link.symlink_to(target,target_is_directory=True)
    with pytest.raises(store.VerificationStoreError):
        store.write_verification(link,record())
    evidence=tmp_path/store.VERIFICATION_FILE
    evidence.symlink_to(target/"other.json")
    with pytest.raises(store.VerificationStoreError):
        store.write_verification(tmp_path,record())


def test_configuration_identity_accepts_model_names_with_provider_punctuation(tmp_path):
    identity="org/model name@2026"
    store.write_verification(tmp_path,record(identity=identity))
    assert store.read_verification(tmp_path,"llm.chat","analysis","resource-a",identity)


def test_byte_budget_evicts_oldest_records_before_atomic_save(tmp_path,monkeypatch):
    monkeypatch.setattr(store,"MAX_STORE_BYTES",5000)
    checks=[{"stage":"query","status":"passed","message":"x"*600} for _ in range(4)]
    store.write_verification(tmp_path,record(resource="one",checks=checks))
    store.write_verification(tmp_path,record(resource="two",checks=checks))
    assert (tmp_path/store.VERIFICATION_FILE).stat().st_size<=5000
    assert store.read_verification(tmp_path,"llm.chat","analysis","two","model-a")
    assert store.read_verification(tmp_path,"llm.chat","analysis","one","model-a") is None
