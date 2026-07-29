import warnings

from .base import DEFAULT_ENV_PREFIX, DEVELOPMENT, BaseSettings, EnvSnapshot
from .models import AnyUrl, AwareDatetime, BaseModel

warnings.warn(
    "pydantic_base_settings uses a vendored deep_update implementation; "
    "future upstream changes may cause behavior divergence.",
    UserWarning,
    stacklevel=2,
)

__all__ = [
    "AnyUrl",
    "AwareDatetime",
    "BaseModel",
    "BaseSettings",
    "DEVELOPMENT",
    "DEFAULT_ENV_PREFIX",
    "EnvSnapshot",
]
