from datetime import datetime, timezone
from openaq import OpenAQ
from typing import Any

import pandas as pd

from ._exceptions import *

__all__ = ["fetch_and_process_sensor_data"]
JITTER = 2


def fetch_and_process_sensor_data(
    sensor_id: int,
    client: OpenAQ,
    datetime_from: datetime,
) -> dict[str, Any]:
    """Fetch hourly measurements for a single OpenAQ sensor and return a processed DataFrame.

    Args:
        sensor_id: Target OpenAQ sensor identifier.
        client: Initialized and authenticated ``OpenAQ`` client instance.
        datetime_from: Inclusive start timestamp for querying measurements.

    Returns:
        A dictionary containing:
            - ``requests_left`` (int | None): Remaining API requests reported by headers.
            - ``reset_time`` (int): Rate limit reset duration in seconds.
            - ``results_from_datetime`` (Any): Earliest start timestamp in the returned DataFrame.
            - ``results_to_datetime`` (Any): Latest start timestamp in the returned DataFrame.
            - ``results`` (pd.DataFrame): DataFrame of hourly measurement records.

    Raises:
        MissingRequiredParameterError: If ``sensor_id``, ``client``, or ``datetime_from`` is
            missing or invalid.
        AccessDeniedError: If authentication fails or access to the resource is forbidden.
        NoRequestsError: If the API rate limit is reached; sets ``requests_left`` to ``0``
            and ``reset_time`` to ``actual_reset + 2`` on the raised exception.
        SensorDataError: For other unexpected API or data processing errors.
    """
    if (sensor_id is None) or isinstance(sensor_id, bool) or (int(sensor_id) <= 0):
        raise MissingRequiredParameterError(
            "Missing or invalid required parameter: 'sensor_id' must be a positive integer."
        )
    
    if client is None:
        raise MissingRequiredParameterError(
            "Missing required parameter: 'client' must be an initialized OpenAQ instance."
        )
    
    if (datetime_from is None) or (not isinstance(datetime_from, datetime)):
        raise MissingRequiredParameterError(
            "Missing or invalid required parameter: 'datetime_from' must be a datetime object."
        )

    sensor_id = int(sensor_id)
    datetime_to = datetime.now(timezone.utc)

    result: dict[str, Any] = {
        "requests_left": None,
        "reset_time": 60,
        "results_from_datetime": None,
        "results_to_datetime": None,
        "results": None,
    }

    try:
        response = client.measurements.list(
            sensors_id=sensor_id,
            data="hours",
            datetime_from=datetime_from,
            datetime_to=datetime_to,
            limit=1000,
            page=1,
        )
    except SensorDataError:
        raise

    except Exception as exc:
        status_code = getattr(exc, "status_code", None) or getattr(
            getattr(exc, "response", None), "status_code", None
        )
        exc_text = str(exc).lower()

        if status_code in (401, 403) or any(
            token in exc_text
            for token in ("unauthorized", "forbidden", "access denied", "api key", "api_key")
        ):
            raise AccessDeniedError(
                f"Access denied while fetching hourly data for sensor {sensor_id}: {exc}"
            ) from exc

        if status_code == 429 or any(
            token in exc_text
            for token in ("rate limit", "too many requests", "quota", "no requests")
        ):
            _, actual_reset = extract_rate_limit_headers(
                getattr(exc, "response", None),
                default_reset_time=result["reset_time"],
            )
            adjusted_reset = actual_reset + 2
            result["requests_left"] = 0
            result["reset_time"] = adjusted_reset
            raise NoRequestsError(
                f"No requests remaining for sensor {sensor_id} (rate limit exceeded). "
                f"Setting requests_left=0 and reset_time={adjusted_reset} (actual + 2).",
                requests_left=0,
                reset_time=adjusted_reset,
            ) from exc

        if isinstance(exc, (TypeError, ValueError)) or status_code == 422:
            raise MissingRequiredParameterError(
                f"Missing or invalid parameters for sensor {sensor_id}: {exc}"
            ) from exc

        raise SensorDataError(
            f"Failed to fetch hourly measurements for sensor {sensor_id}: {exc}"
        ) from exc

    requests_left, reset_time = extract_rate_limit_headers(
        response, default_reset_time=result["reset_time"]
    )
    if requests_left == 0:
        result["requests_left"] = 0
        result["reset_time"] = reset_time + JITTER

    result["requests_left"] = requests_left
    result["reset_time"] = reset_time

    records: list[list[Any]] = []
    cols = [
        "DatetimeFromUTC",
        "DatetimeToUTC",
        "Interval",
        "Value",
        "ParameterName",
        "Unit",
    ]

    for measurement in getattr(response, "results", []) or []:
        period = getattr(measurement, "period", None)
        dt_from_obj = getattr(period, "datetime_from", None)
        dt_to_obj = getattr(period, "datetime_to", None)
        param_obj = getattr(measurement, "parameter", None)

        start = getattr(dt_from_obj, "utc", None)
        end = getattr(dt_to_obj, "utc", None)
        interval = getattr(period, "interval", None)
        value = getattr(measurement, "value", None)
        name = getattr(param_obj, "name", None)
        unit = getattr(param_obj, "units", None)

        records.append([start, end, interval, value, name, unit])

    df = pd.DataFrame(data=records, columns=cols)
    
    if not df.empty:
        df["DatetimeFromUTC"] = pd.to_datetime(df["DatetimeFromUTC"])
        df["DatetimeToUTC"] = pd.to_datetime(df["DatetimeToUTC"])
        
        result["results_from_datetime"] = df["DatetimeFromUTC"].min()
        result["results_to_datetime"] = df["DatetimeToUTC"].max()

    result["results"] = df
    return result