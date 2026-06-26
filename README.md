# pydantic-base-settings

A robust, extensible base settings loader built on top of [Pydantic v2](https://docs.pydantic.dev/) and [pydantic-settings](https://github.com/pydantic/pydantic-settings). It provides environment-aware configuration with support for layered config files (YAML, JSON, TOML, Python), Jinja2 templating, and deep-merged overrides.

## Features

- **Multi-format configuration**: Load settings from `.yaml`, `.json`, `.toml`, and `.py` files.
- **Layered environment overrides**: Automatically merge `default` → `env` → `stage` → `final` config layers.
- **Jinja2 templating**: Use `.j2` extensions (e.g., `settings.yml.j2`) to render dynamic values via environment variables.
- **Deep merging**: Nested dictionaries are recursively merged, not shallow-copied.
- **Environment variable integration**: Prefix-based env vars (e.g., `APP_DEBUG=true`) are parsed and injected.
- **Context manager support**: All models support `with` statements for resource management.
- **Timezone-aware datetime handling**: Custom `AwareDatetime` type with flexible input parsing.

## Install

From git:

```bash
pip install 'git+https://github.com/guyboe/pydantic-base-settings.git'
```

## Quick Start

```python
from pydantic_base_settings import BaseSettings
from pydantic_base_settings.base import EnvSnapshot


class Settings(BaseSettings):
    debug: bool = False


settings = Settings.build(
    env="dev",
    stage="local",
    snapshot_factory=EnvSnapshot.from_mapping,
)

print(settings.debug)
```

## Configuration File Resolution

When you call `Settings.build(...)`, the library resolves config files in this order:

1. **`default/`** directory next to the module where `Settings` is defined.
2. **`settings/`** directory (or `SETTINGS_PATH` env var) with subdirectories named after `env` and `stage`.
3. **`final/`** layer applied last.

For example, with `env="dev"` and `stage="local"`, the following files are loaded (if they exist):

```
my_module/default/settings.yml
my_module/default/settings.yml.j2
settings/dev/settings.yml
settings/dev/settings.yml.j2
settings/local/settings.yml
settings/local/settings.yml.j2
settings/final/settings.yml
settings/final/settings.yml.j2
```

Files are deep-merged in the order above. Later files override earlier ones.

## Environment Variables

The library reads environment variables prefixed with `APP_` by default (configurable via `ENV_PREFIX`).

| Variable | Description | Default |
|----------|-------------|---------|
| `SETTINGS_PATH` | Directory containing env/stage config folders | `settings` |
| `SETTINGS_BASENAMES` | Comma-separated list of config layer names | `env,stage` |
| `ENV_PREFIX` | Prefix for environment variables | `APP_` |
| `ENV_NESTED_DELIMITER` | Delimiter for nested model env vars | `__` |
| `ENV_FILE_SUFFIX` | Suffix for `.env` files | `.env` |

Example:

```bash
export APP_DEBUG=true
export APP_DATABASE__HOST=localhost
```

## Advanced Usage

### Custom Snapshot Factory

You can provide a custom `snapshot_factory` to control how the environment is captured:

```python
from pydantic_base_settings import BaseSettings, EnvSnapshot
from pathlib import Path


def custom_snapshot(environ: dict[str, str]) -> EnvSnapshot:
    return EnvSnapshot(
        settings_path=Path("/etc/myapp"),
        settings_basenames=["base", "override"],
        env_prefix="MYAPP_",
        env_nested_delimiter="__",
        env_file_suffix=".env",
        env={k: v for k, v in environ.items() if k.startswith("MYAPP_")},
    )


settings = Settings.build(env="prod", stage="eu", snapshot_factory=custom_snapshot)
```

### Jinja2 Templated Configs

Create a file like `settings.yml.j2`:

```yaml
# settings/dev/settings.yml.j2
debug: {{ envs.get('APP_DEBUG', 'false') | lower }}
database:
  host: "{{ envs.get('APP_DB_HOST', 'localhost') }}"
```

The template receives two variables:
- `envs`: The full environment dictionary.
- `Settings`: The settings class being built.

### Python Config Files

You can also use Python files as config sources. The library imports the module and reads variables listed in `__all__`:

```python
# settings/dev/settings.py
__all__ = ["debug", "api_key"]

debug = True
api_key = "secret-key"
```

## API Reference

### `BaseSettings`

The core class extending `pydantic_settings.BaseSettings`. It adds:

- `env: str` — The environment name (e.g., `dev`, `prod`).
- `stage: str` — The deployment stage (e.g., `local`, `eu`, `us`).
- `started_at: AwareDatetime` — Timestamp of when the settings were built (UTC).

#### `BaseSettings.build(env, stage, snapshot_factory, **kwargs)`

Class method to construct settings with layered configuration.

| Parameter | Type | Description |
|-----------|------|-------------|
| `env` | `str` | Environment name |
| `stage` | `str` | Stage name |
| `snapshot_factory` | `Callable[[Mapping[str, str]], EnvSnapshot]` | Factory that creates an `EnvSnapshot` from the current environment |
| `**kwargs` | — | Additional fields passed to the model constructor |

### `EnvSnapshot`

Captures the state of the environment at build time.

| Field | Type | Description |
|-------|------|-------------|
| `settings_path` | `Path` | Root directory for config files |
| `settings_basenames` | `list[str]` | Ordered list of config layer names |
| `env_prefix` | `str` | Prefix for env vars (`APP_`) |
| `env_nested_delimiter` | `str` | Delimiter for nested models (`__`) |
| `env_file_suffix` | `str` | Suffix for dotenv files (`.env`) |
| `env` | `dict[str, str]` | Filtered environment variables |

#### `EnvSnapshot.from_mapping(source=None, *, env, stage)`

Factory method that parses the environment and returns an `EnvSnapshot`.

### `AwareDatetime`

A custom Pydantic type that accepts:
- `str` (ISO format)
- `int` (Unix timestamp)
- `datetime.datetime`
- `datetime.timedelta` (relative to now)

It always serializes to an ISO 8601 string with UTC timezone.

### `BaseModel`

Extends `pydantic.BaseModel` with context manager support (`__enter__` / `__exit__`).

## Settings Source Priority

When `BaseSettings.build()` is called, values are resolved in this order (later overrides earlier):

1. `SharedSettings` (empty placeholder)
2. File secret settings
3. Environment variables (prefixed)
4. TOML config files
5. JSON config files
6. YAML config files
7. Python config files
8. Dotenv files
9. Initialization arguments passed to `build()`

## Development

```bash
# Install in editable mode
pip install -e .

# Code formatting (ruff)
ruff format .

# Linting
ruff check .
```

## License

MIT
