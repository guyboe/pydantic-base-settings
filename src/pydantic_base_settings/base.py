import datetime as dt
import importlib
import itertools
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Callable, Mapping, Sequence, Tuple, Type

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
DEFAULT_ENV_PREFIX = "APP_"

DOUBLE_UNDERSCORE = "__"

SETTINGS = "settings"
SETTINGS_PATH = "SETTINGS_PATH"
SETTINGS_BASENAMES = "SETTINGS_BASENAMES"
ENV_PREFIX = "ENV_PREFIX"
ENV_NESTED_DELIMITER = "ENV_NESTED_DELIMITER"
ENV_FILE_SUFFIX = "ENV_FILE_SUFFIX"


environment = Environment()
environment.filters["hash"] = hash


class EnvSnapshot(BaseModel):
    settings_path: Path
    settings_basenames: list[str]
    env_prefix: str = DEFAULT_ENV_PREFIX
    env_nested_delimiter: str = DOUBLE_UNDERSCORE
    env_file_suffix: str = ".env"
    env: dict[str, str]

    @staticmethod
    def parse_settings_basenames(raw: Any, env: str, stage: str) -> list[str]:
        if not raw:
            return [env, stage]
        try:
            parsed = [value.strip() for value in raw.split(",") if value.strip()]
        except Exception:
            return [env, stage]
        return parsed or [env, stage]

    @classmethod
    def from_mapping(
        cls, source: Mapping[str, str] | None = None, *, env: str, stage: str
    ) -> "EnvSnapshot":
        source_mapping = dict(source) if source is not None else dict(os.environ)
        environ = {
            str(key): str(value)
            for key, value in source_mapping.items()
            if value is not None
        }
        data: dict[str, Any] = {
            "settings_path": Path(environ.get(SETTINGS_PATH, SETTINGS)).resolve(),
            "settings_basenames": cls.parse_settings_basenames(
                environ.get(SETTINGS_BASENAMES, ""), env=env, stage=stage
            ),
            "env": environ,
        }

        data["env_prefix"] = environ.get(
            ENV_PREFIX, cls.model_fields["env_prefix"].default
        )
        data["env_nested_delimiter"] = environ.get(
            ENV_NESTED_DELIMITER, cls.model_fields["env_nested_delimiter"].default
        )
        data["env_file_suffix"] = environ.get(
            ENV_FILE_SUFFIX, cls.model_fields["env_file_suffix"].default
        )

        data["env"] = {
            key.replace(data["env_prefix"], "", 1)
            .replace(data["env_nested_delimiter"], DOUBLE_UNDERSCORE)
            .lower(): value
            for key, value in environ.items()
            if key.startswith(data["env_prefix"])
        }

        return cls(**data)


SnapshotFactory = Callable[[Mapping[str, str]], EnvSnapshot]


def _uniq_keep_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        value = item.strip()
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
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
        destination: dict[str, Any] = {}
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
                source = self._read_file(file_path)
                destination = (
                    deep_update(destination, source)
                    if True  # TODO Найти ошибку и пофиксить!
                    else {**destination, **source}
                )
        return destination


class YamlConfigSettingsSource(
    pydantic_settings.YamlConfigSettingsSource, ConfigFileSourceMixin
):
    def __init__(
        self, settings_cls: type[Any], env_vars: dict[str, str], *args, **kwargs
    ):
        self.settings_cls = settings_cls
        self._env_vars = env_vars
        super().__init__(settings_cls, *args, **kwargs)

    def _render_file(self, file_path: Path) -> str:
        rendered = environment.from_string(
            file_path.read_text(encoding=self.yaml_file_encoding)
        ).render(envs=self._env_vars, Settings=self.settings_cls)
        return rendered


class JsonConfigSettingsSource(
    pydantic_settings.JsonConfigSettingsSource, ConfigFileSourceMixin
):
    def __init__(
        self, settings_cls: type[Any], env_vars: dict[str, str], *args, **kwargs
    ):
        self.settings_cls = settings_cls
        self._env_vars = env_vars
        super().__init__(settings_cls, *args, **kwargs)

    def _render_file(self, file_path: Path) -> str:
        rendered = environment.from_string(
            file_path.read_text(encoding=self.json_file_encoding)
        ).render(envs=self._env_vars, Settings=self.settings_cls)
        return rendered


class TomlConfigSettingsSource(
    pydantic_settings.TomlConfigSettingsSource, ConfigFileSourceMixin
):
    def __init__(
        self, settings_cls: type[Any], env_vars: dict[str, str], *args, **kwargs
    ):
        self.settings_cls = settings_cls
        self._env_vars = env_vars
        super().__init__(settings_cls, *args, **kwargs)

    def _render_file(self, file_path: Path) -> str:
        rendered = environment.from_string(
            file_path.read_text(encoding=ENCODING)
        ).render(envs=self._env_vars, Settings=self.settings_cls)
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
            modulename = ".".join(
                file_path.relative_to(Path.cwd()).with_suffix("").parts
            )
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
        return {}


class BaseSettings(pydantic_settings.BaseSettings, BaseModel):
    @classmethod
    def build(
        cls,
        *,
        env: str,
        stage: str,
        snapshot_factory: SnapshotFactory,
        shared_settings_class: type[pydantic_settings.InitSettingsSource] = None,
        **kwargs,
    ):
        snapshot = snapshot_factory(dict(os.environ))
        if not isinstance(snapshot, EnvSnapshot):
            raise TypeError("snapshot_factory must return EnvSnapshot")

        resolved = _uniq_keep_order(snapshot.settings_basenames)
        basenames = _uniq_keep_order([*resolved, FINAL])
        base_paths = [
            Path(
                getattr(sys.modules[cls.__module__], "__file__", snapshot.settings_path)
            ).parent.resolve()
            / DEFAULT
        ] + [snapshot.settings_path / basename for basename in basenames]

        def _ext_files(*extensions: str) -> list[Path]:
            return [
                k.with_suffix(k.suffix + v)
                for k, v in itertools.product(base_paths, extensions)
            ]

        cls.model_config = pydantic_settings.SettingsConfigDict(
            env_prefix=snapshot.env_prefix,
            env_nested_delimiter=snapshot.env_nested_delimiter,
            nested_model_default_partial_update=True,
            # validate_default=True,
            py_file=_ext_files(*importlib.machinery.SOURCE_SUFFIXES),
            yaml_file=_ext_files(*YAML_EXTENSIONS),
            yaml_file_encoding=ENCODING,
            json_file=_ext_files(*JSON_EXTENSIONS),
            json_file_encoding=ENCODING,
            toml_file=_ext_files(*TOML_EXTENSIONS),
            env_file=_ext_files(snapshot.env_file_suffix),
            env_file_encoding=ENCODING,
        )
        cls._env_vars = snapshot.env
        cls._shared_settings_class = shared_settings_class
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
            (settings_cls._shared_settings_class or SharedSettings)(settings_cls),
            file_secret_settings,
            env_settings,
            TomlConfigSettingsSource(settings_cls, env_vars=settings_cls._env_vars),
            JsonConfigSettingsSource(settings_cls, env_vars=settings_cls._env_vars),
            YamlConfigSettingsSource(settings_cls, env_vars=settings_cls._env_vars),
            PyConfigSettingsSource(settings_cls),
            dotenv_settings,
            init_settings,
        )

    env: str
    stage: str
    started_at: AwareDatetime = pydantic.Field(
        default_factory=lambda: dt.datetime.now(dt.timezone.utc)
    )
