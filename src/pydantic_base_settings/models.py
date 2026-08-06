import datetime as dt
from typing import Annotated, Any, TypeVar

import pydantic


MILLIS_THRESHOLD = 1e11


KeyType = TypeVar("KeyType")


def deep_update(
    destination: dict[KeyType, Any], *sources: dict[KeyType, Any]
) -> dict[KeyType, Any]:
    # WARNING: This is a vendored implementation from pydantic v1.
    # If upstream merge semantics change in future versions, behavior may diverge.
    updated_mapping = destination.copy()
    for source in sources:
        for k, v in source.items():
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
    if isinstance(value, (int, float)):
        if value >= MILLIS_THRESHOLD:
            value = value / 1000
        return dt.datetime.fromtimestamp(value, dt.timezone.utc)
    if isinstance(value, str):
        return fix_timezone(
            pydantic.TypeAdapter(dt.datetime).validate_python(value),
            dt.timezone.utc,
        )
    raise TypeError(
        "Unsupported datetime value type. Expected str, int, float, datetime, or timedelta."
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


class AnyUrl(pydantic.AnyUrl):
    @classmethod
    def coerce(cls, type_: type) -> Any:
        def inner(value: Any) -> Any:
            if isinstance(value, str):
                return pydantic.TypeAdapter(type_).validate_python(value)
            return value

        return inner
