import warnings

from .base import DEVELOPMENT, BaseSettings, env_prefix
from .models import AwareDatetime, BaseModel

warnings.warn(
    "pydantic_base_settings uses a vendored deep_update implementation; "
    "future upstream changes may cause behavior divergence.",
    UserWarning,
    stacklevel=2,
)

__all__ = ["AwareDatetime", "BaseModel", "BaseSettings", "DEVELOPMENT", "env_prefix"]
