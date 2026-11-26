from __future__ import annotations

import json
import os
from hashlib import sha256
from pathlib import Path
from typing import Literal, Protocol, TypeVar

import yaml
from pydantic import Field, ValidationError

from .schema import Record


T = TypeVar("T", bound=Record)
Stage = Literal["screen", "audit"]


def digest(content: str) -> str:
    return sha256(content.encode("utf-8")).hexdigest()


class ModelConfig(Record):
    model: str
    api_base: str | None = None
    api_key_env: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    response_mode: Literal["schema", "json", "prompt"] = "schema"
    context_chars: int = Field(ge=500, le=250_000)


class Routing(Record):
    screen: ModelConfig
    audit: ModelConfig
    timeout_seconds: int = Field(default=90, ge=1, le=600)


def load_yaml(path: Path, schema: type[T]) -> T:
    try:
        return schema.model_validate(yaml.safe_load(path.read_text(encoding="utf-8-sig")))
    except yaml.YAMLError:
        raise ValueError(f"invalid YAML in {path}") from None
    except ValidationError as error:
        raise ValueError(f"{path}: {validation_hint(error)}") from None


def validation_hint(error: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(map(str, item['loc'])) or 'record'}: {item['msg']}"
        for item in error.errors(include_input=False, include_url=False)
    )


class Router(Protocol):
    config: Routing

    def ask(self, stage: Stage, prompt: str, payload: dict, schema: type[T]) -> T: ...


class LiteLLMRouter:
    def __init__(self, config: Routing):
        self.config = config

    def ask(self, stage: Stage, prompt: str, payload: dict, schema: type[T]) -> T:
        os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
        os.environ.setdefault("LITELLM_TELEMETRY", "False")
        try:
            import litellm
        except ImportError:
            raise ValueError('install the model adapter with pip install ".[models]"') from None

        settings = getattr(self.config, stage)
        options = {"model": settings.model, "timeout": self.config.timeout_seconds, "num_retries": 0}
        if settings.api_base:
            options["api_base"] = settings.api_base
        if settings.api_key_env:
            key = os.getenv(settings.api_key_env)
            if not key:
                raise ValueError(f"missing credential environment variable {settings.api_key_env}")
            options["api_key"] = key
        if settings.response_mode == "schema":
            options["response_format"] = schema
        else:
            prompt += "\nReturn raw JSON matching this schema:\n" + json.dumps(schema.model_json_schema())
            if settings.response_mode == "json":
                options["response_format"] = {"type": "json_object"}
        data = json.dumps(payload, ensure_ascii=False)
        correction = ""
        for _ in range(2):
            messages = [
                {"role": "system", "content": prompt + correction},
                {"role": "user", "content": data},
            ]
            try:
                response = litellm.completion(messages=messages, **options)
                content = response.choices[0].message.content or ""
            except Exception as error:
                raise ValueError(f"{stage} model request failed ({type(error).__name__})") from None
            try:
                return schema.model_validate_json(content)
            except ValidationError as error:
                correction = "\nPrevious output failed local validation. Fix these fields: " + ", ".join(
                    ".".join(map(str, item["loc"])) or "record"
                    for item in error.errors(include_input=False)
                )
        raise ValueError(f"{stage} model output failed schema validation twice." + correction)
