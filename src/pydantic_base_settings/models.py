import datetime as dt
from typing import Annotated, Any, Dict, TypeVar

import pydantic

KeyType = TypeVar("KeyType")


def deep_update(
    mapping: Dict[KeyType, Any], *updating_mappings: Dict[KeyType, Any]
) -> Dict[KeyType, Any]:
    # WARNING: This is a vendored implementation from pydantic v1.
    # If upstream merge semantics change in future versions, behavior may diverge.
    updated_mapping = mapping.copy()
    for updating_mapping in updating_mappings:
        for k, v in updating_mapping.items():
            if (
                k in updated_mapping
                and isinstance(updated_mapping[k], dict)
                and isinstance(v, dict)
            ):
                updated_mapping[k] = deep_update(updated_mapping[k], v)
            else:
                updated_mapping[k] = v
    return updated_mapping


def fix_timezone(value: dt.datetime, timezone: dt.timezone = dt.timezone.utc):
    return value.replace(tzinfo=timezone) if value.tzinfo is None else value


def validate_datetime(value: Any) -> "AwareDatetime":
    if isinstance(value, dt.timedelta):
        return dt.datetime.now(dt.timezone.utc) + value
    if isinstance(value, dt.datetime):
        return fix_timezone(value, dt.timezone.utc)
    if isinstance(value, int):
        return dt.datetime.fromtimestamp(value, dt.timezone.utc)
    if isinstance(value, str):
        return fix_timezone(
            pydantic.TypeAdapter(dt.datetime).validate_python(value),
            dt.timezone.utc,
        )
    raise TypeError(
        "Unsupported datetime value type. Expected str, int, datetime, or timedelta."
    )


class BaseModel(pydantic.BaseModel):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        pass

    @classmethod
    def __repr_name__(cls) -> str:
        return cls.__qualname__


AwareDatetime = Annotated[
    str | dt.timedelta | dt.datetime | pydantic.AwareDatetime,
    pydantic.BeforeValidator(validate_datetime),
    pydantic.PlainSerializer(
        lambda x: x.isoformat(sep=" "), return_type=str, when_used="json"
    ),
]
