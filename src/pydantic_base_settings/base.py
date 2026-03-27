import datetime as dt
import importlib
import itertools
import os
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Tuple, Type

import pydantic
import pydantic_settings
from jinja2 import Environment

from .models import AwareDatetime, BaseModel, deep_update

JINJA2 = ".j2"
ENCODING = "utf-8"

YAML_EXTENSIONS = [".yml", ".yaml", ".yml" + JINJA2, ".yaml" + JINJA2]
JSON_EXTENSIONS = [".json", ".json" + JINJA2]
TOML_EXTENSIONS = [".toml", ".toml" + JINJA2]
ALLOWED_EXTENSIONS = YAML_EXTENSIONS + JSON_EXTENSIONS + TOML_EXTENSIONS

DEFAULT = "default"
FINAL = "final"
DEVELOPMENT = "development"

DOUBLE_UNDERSCORE = "__"

SETTINGS = "settings"
SETTINGS_PATH = "SETTINGS_PATH"
SETTINGS_BASENAMES = "SETTINGS_BASENAMES"
ENV_PREFIX = "ENV_PREFIX"
ENV_NESTED_DELIMITER = "ENV_NESTED_DELIMITER"
ENV_FILE_SUFFIX = "ENV_FILE_SUFFIX"


shared_settings = ContextVar("shared_settings", default=None)


environment = Environment()
environment.filters["hash"] = hash


def override(name: str):
    def decorator(func):
        @contextmanager
        def _override(value: str | None):
            old = os.environ.get(name)
            try:
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = str(value)
                getattr(func, "cache_clear", lambda: None)()
                yield
            finally:
                if old is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = old
                getattr(func, "cache_clear", lambda: None)()

        func.override = _override
        return func

    return decorator


@lru_cache
def settings_path():
    return Path(os.environ.get(SETTINGS_PATH, SETTINGS)).resolve()


@override(SETTINGS_BASENAMES)
@lru_cache
def settings_basenames(env, stage):
    basenames_ = [
        b  # pylint: disable=used-before-assignment
        for v in os.environ.get(SETTINGS_BASENAMES, "").split(",")
        if (b := v.strip())
    ]
    basenames = [Path(__file__).parent / DEFAULT]
    if basenames_:
        basenames += [settings_path() / p.strip() for p in basenames_]
    else:
        basenames += [settings_path() / env, settings_path() / stage]
    basenames += [settings_path() / FINAL]
    return basenames


@lru_cache
def env_nested_delimiter():
    return os.environ.get(ENV_NESTED_DELIMITER, DOUBLE_UNDERSCORE)


@lru_cache
def env_prefix():
    return os.environ.get(ENV_PREFIX, "APP_")


@lru_cache
def env_file_suffix():
    return os.environ.get(ENV_FILE_SUFFIX, ".env")


@lru_cache
def envs():
    result = {}
    for key, value in os.environ.items():
        if not key.startswith(env_prefix()):
            continue
        result[key.replace(env_prefix(), "", 1).replace(env_nested_delimiter(), DOUBLE_UNDERSCORE).lower()] = value
    return result


class ConfigFileSourceMixin(pydantic_settings.sources.ConfigFileSourceMixin):
    def _read_files(
        self,
        files: pydantic_settings.sources.PathType | None,
        deep_merge: bool = False,
    ) -> dict[str, Any]:
        if files is None:
            return {}
        if isinstance(files, (str, os.PathLike)):
            files = [files]
        data: dict[str, Any] = {}
        for file in files:
            file_path = Path(file).expanduser()
            if not file_path.is_file():
                continue
            with ExitStack() as es:
                if file_path.suffix == JINJA2:
                    f = es.enter_context(NamedTemporaryFile())
                    f.write(self._render_file(file_path).encode())
                    f.seek(0)
                    file_path = Path(f.name)
                file_data = self._read_file(file_path)
                data = deep_update(data, file_data) if deep_merge else {**data, **file_data}
        return data


class YamlConfigSettingsSource(pydantic_settings.YamlConfigSettingsSource, ConfigFileSourceMixin):
    def __init__(self, settings_cls: type[Any], *args, **kwargs):
        self.settings_cls = settings_cls
        super().__init__(settings_cls, *args, **kwargs)

    def _render_file(self, file_path: Path) -> str:
        rendered = environment.from_string(file_path.read_text(encoding=self.yaml_file_encoding)).render(
            envs=envs(), Settings=self.settings_cls
        )
        return rendered


class JsonConfigSettingsSource(pydantic_settings.JsonConfigSettingsSource, ConfigFileSourceMixin):
    def __init__(self, settings_cls: type[Any], *args, **kwargs):
        self.settings_cls = settings_cls
        super().__init__(settings_cls, *args, **kwargs)

    def _render_file(self, file_path: Path) -> str:
        rendered = environment.from_string(file_path.read_text(encoding=self.json_file_encoding)).render(
            envs=envs(), Settings=self.settings_cls
        )
        return rendered


class TomlConfigSettingsSource(pydantic_settings.TomlConfigSettingsSource, ConfigFileSourceMixin):
    def __init__(self, settings_cls: type[Any], *args, **kwargs):
        self.settings_cls = settings_cls
        super().__init__(settings_cls, *args, **kwargs)

    def _render_file(self, file_path: Path) -> str:
        rendered = environment.from_string(file_path.read_text(encoding=ENCODING)).render(
            envs=envs(), Settings=self.settings_cls
        )
        return rendered


class PyConfigSettingsSource(
    pydantic_settings.InitSettingsSource,
    pydantic_settings.sources.ConfigFileSourceMixin,
):
    def __init__(
        self,
        settings_cls: type[pydantic_settings.BaseSettings],
        py_file: pydantic_settings.sources.PathType = None,
    ):
        self.py_file_path = py_file or settings_cls.model_config.get("py_file")
        self.py_data = self._read_files(self.py_file_path)
        self.settings_cls = settings_cls
        super().__init__(settings_cls, self.py_data)

    def _read_file(self, file_path: Path) -> dict[str, Any]:
        data: dict[str, Any] = {}
        if file_path.suffix not in importlib.machinery.SOURCE_SUFFIXES:
            return data
        try:
            modulename = ".".join(file_path.relative_to(Path.cwd()).with_suffix("").parts)
        except ValueError:
            return data
        module = importlib.import_module(modulename)
        for var in getattr(module, "__all__", ()):
            data.update({var: getattr(module, var)})
        return data


class SharedSettings(pydantic_settings.InitSettingsSource):
    def __init__(self, settings_cls: type[pydantic_settings.BaseSettings]):
        super().__init__(settings_cls, {})

    def __call__(self) -> dict[str, Any]:
        return shared_settings.get() or {}


class BaseSettings(pydantic_settings.BaseSettings, BaseModel):
    model_config = pydantic_settings.SettingsConfigDict(
        env_prefix=env_prefix(),
        env_nested_delimiter=env_nested_delimiter(),
        nested_model_default_partial_update=True,
        validate_default=True,
    )

    @classmethod
    def build(cls, env: str, stage: str, **kwargs):
        settings_path.cache_clear()
        settings_basenames.cache_clear()
        env_nested_delimiter.cache_clear()
        env_prefix.cache_clear()
        env_file_suffix.cache_clear()
        envs.cache_clear()
        basenames = settings_basenames(env, stage)
        cls.model_config = pydantic_settings.SettingsConfigDict(
            env_prefix=env_prefix(),
            env_nested_delimiter=env_nested_delimiter(),
            nested_model_default_partial_update=True,
            validate_default=True,
            py_file=[
                k.with_suffix(k.suffix + v)
                for k, v in itertools.product(basenames, importlib.machinery.SOURCE_SUFFIXES)
            ],
            yaml_file=[k.with_suffix(k.suffix + v) for k, v in itertools.product(basenames, YAML_EXTENSIONS)],
            yaml_file_encoding=ENCODING,
            json_file=[k.with_suffix(k.suffix + v) for k, v in itertools.product(basenames, JSON_EXTENSIONS)],
            json_file_encoding=ENCODING,
            toml_file=[k.with_suffix(k.suffix + v) for k, v in itertools.product(basenames, TOML_EXTENSIONS)],
            env_file=[k.with_suffix(k.suffix + v) for k, v in itertools.product(basenames, [env_file_suffix()])],
            env_file_encoding=ENCODING,
        )
        return cls(env=env, stage=stage, **kwargs)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: Type[pydantic_settings.BaseSettings],
        init_settings: pydantic_settings.PydanticBaseSettingsSource,
        env_settings: pydantic_settings.PydanticBaseSettingsSource,
        dotenv_settings: pydantic_settings.PydanticBaseSettingsSource,
        file_secret_settings: pydantic_settings.PydanticBaseSettingsSource,
    ) -> Tuple[pydantic_settings.PydanticBaseSettingsSource, ...]:
        return (
            SharedSettings(settings_cls),
            file_secret_settings,
            env_settings,
            TomlConfigSettingsSource(settings_cls),
            JsonConfigSettingsSource(settings_cls),
            YamlConfigSettingsSource(settings_cls),
            PyConfigSettingsSource(settings_cls),
            dotenv_settings,
            init_settings,
        )

    env: str
    stage: str
    started_at: AwareDatetime = pydantic.Field(default_factory=lambda: dt.datetime.now(dt.timezone.utc))
