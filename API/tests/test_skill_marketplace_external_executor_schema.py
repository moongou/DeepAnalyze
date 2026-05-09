import importlib

import pytest


@pytest.fixture
def marketplace_service(tmp_path, monkeypatch):
    module = importlib.import_module("skill_marketplace_service")
    monkeypatch.setattr(module, "SKILL_MARKETPLACE_PATH", str(tmp_path / "_skill_marketplace.json"))
    monkeypatch.setattr(module, "SKILL_INSTALLS_PATH", str(tmp_path / "_skill_installs.json"))
    return module.SkillMarketplaceService(), module


def _register_external_skill(service, skill_id: str = "schema-external-skill"):
    return service.register_skill(
        {
            "id": skill_id,
            "name": "Schema External Skill",
            "version": "1.0.0",
            "publisher": "test",
            "description": "schema validation test",
            "runtime": "workflow",
            "entrypoint": "builtin:external_skill_reference",
            "permissions": ["data.read"],
            "tags": ["test"],
            "directory": "test",
            "compatibility": "通用",
            "install_commands": {},
            "requires": [],
            "benchmark": False,
            "security_scan": "",
            "homepage": "",
            "source": "test",
            "config_schema": {},
            "enabled": True,
        }
    )


def test_install_rejects_invalid_http_external_executor_schema(marketplace_service):
    service, module = marketplace_service
    _register_external_skill(service)

    with pytest.raises(module.ExternalExecutorSchemaError) as exc_info:
        service.install_skill(
            skill_id="schema-external-skill",
            config={
                "external_executor": {
                    "type": "http",
                    "endpoint": "ftp://api.example.com/run",
                    "headers": "Authorization: bad",
                    "unexpected": True,
                }
            },
        )

    field_errors = exc_info.value.field_errors
    fields = {item.get("field") for item in field_errors}
    assert "config.external_executor.endpoint" in fields
    assert "config.external_executor.headers" in fields
    assert "config.external_executor.unexpected" in fields


def test_install_rejects_invalid_sdk_external_executor_schema(marketplace_service):
    service, module = marketplace_service
    _register_external_skill(service, skill_id="schema-sdk-skill")

    with pytest.raises(module.ExternalExecutorSchemaError) as exc_info:
        service.install_skill(
            skill_id="schema-sdk-skill",
            config={
                "external_executor": {
                    "type": "sdk",
                    "callable": "bad.callable.format",
                }
            },
        )

    field_errors = exc_info.value.field_errors
    fields = {item.get("field") for item in field_errors}
    assert "config.external_executor.callable" in fields


def test_install_normalizes_valid_http_external_executor_schema(marketplace_service):
    service, _ = marketplace_service
    _register_external_skill(service, skill_id="schema-http-normalize")

    installed = service.install_skill(
        skill_id="schema-http-normalize",
        config={
            "external_skill_id": "vendor/http-normalize",
            "external_executor": {
                "type": "http",
                "endpoint": "https://api.example.com/run",
                "timeout_sec": "30",
                "max_retries": "2",
                "retry_backoff_sec": "0.8",
                "headers": {
                    "Authorization": "Bearer test",
                },
            },
        },
    )

    executor = installed["config"]["external_executor"]
    assert installed["config"]["external_skill_id"] == "vendor/http-normalize"
    assert executor["type"] == "http"
    assert executor["endpoint"] == "https://api.example.com/run"
    assert executor["timeout_sec"] == 30
    assert executor["max_retries"] == 2
    assert abs(executor["retry_backoff_sec"] - 0.8) < 1e-6
    assert executor["headers"]["Authorization"] == "Bearer test"
