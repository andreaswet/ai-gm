"""The committed Fly.io and model configs agree with each other and with the image."""

import re
import tomllib
from pathlib import Path

from aigm.llm import load_models
from aigm.pipeline.turn import ROLES

ROOT = Path(__file__).resolve().parents[1]
MODEL_CONFIG = ROOT / "deploy" / "aigm.toml"


def fly() -> dict:
    with (ROOT / "fly.toml").open("rb") as file:
        return tomllib.load(file)


def test_fly_runs_one_always_on_machine_in_stockholm() -> None:
    config = fly()
    assert config["primary_region"] == "arn"
    assert config["build"]["dockerfile"] == "Dockerfile"
    assert config["vm"] == [{"size": "shared-cpu-1x", "memory": "512mb"}]
    service = config["http_service"]
    assert service["internal_port"] == int(config["env"]["PORT"])
    assert service["force_https"] is True
    assert service["auto_stop_machines"] == "off"
    assert service["min_machines_running"] == 1
    assert [check["path"] for check in service["checks"]] == ["/healthz"]


def test_fly_mounts_the_campaign_volume_at_the_data_dir() -> None:
    config = fly()
    assert [mount["destination"] for mount in config["mounts"]] == ["/data"]
    assert config["env"]["AIGM_DATA_DIR"] == "/data"


def test_model_config_is_built_into_the_image_where_fly_points() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text()
    workdirs = re.findall(r"^WORKDIR (\S+)$", dockerfile, re.MULTILINE)
    copy = re.search(r"^COPY deploy/aigm\.toml (\S+)$", dockerfile, re.MULTILINE)
    assert workdirs and copy
    image_path = Path(workdirs[-1]) / copy[1]  # the last stage is the image that runs
    assert str(image_path) == fly()["env"]["AIGM_CONFIG"]
    assert "!deploy/aigm.toml" in (ROOT / ".dockerignore").read_text().splitlines()


def test_model_config_names_real_models_with_prices_and_no_secrets() -> None:
    models = load_models(MODEL_CONFIG)
    assert set(models) == set(ROLES)
    for spec in models.values():
        assert "<" not in spec.model

    with MODEL_CONFIG.open("rb") as file:
        document = tomllib.load(file)
    assert set(document) == {"models", "pricing"}
    for role in ROLES:
        rates = document["pricing"][role]
        assert rates["input_per_million"] > 0
        assert rates["output_per_million"] > 0
