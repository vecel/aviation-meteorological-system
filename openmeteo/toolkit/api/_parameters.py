import os
from typing import Tuple


def _parse_limits(
    pair_env_var: str,
    min_env_var: str,
    max_env_var: str,
    default_limits: Tuple[float, float],
) -> Tuple[float, float]:
    min_raw = os.getenv(min_env_var)
    max_raw = os.getenv(max_env_var)

    if min_raw is not None and max_raw is not None:
        min_val = float(min_raw.strip())
        max_val = float(max_raw.strip())
    else:
        pair_raw = os.getenv(pair_env_var)
        if not pair_raw:
            return default_limits
        normalized = pair_raw.strip().strip("()[]").replace(";", ",")
        parts = [part.strip() for part in normalized.split(",") if part.strip()]
        if len(parts) != 2:
            raise ValueError(f"Invalid '{pair_env_var}' value: '{pair_raw}'.")
        min_val = float(parts[0])
        max_val = float(parts[1])

    if min_val > max_val:
        raise ValueError(f"Invalid bounds for '{pair_env_var}': {min_val} > {max_val}.")

    return (min_val, max_val)


LATITUDE_LIMITS: Tuple[float, float] = _parse_limits(
    pair_env_var="LATITUDE_LIMITS",
    min_env_var="LATITUDE_MIN",
    max_env_var="LATITUDE_MAX",
    default_limits=(35.5, 64.0),
)

LONGITUDE_LIMITS: Tuple[float, float] = _parse_limits(
    pair_env_var="LONGITUDE_LIMITS",
    min_env_var="LONGITUDE_MIN",
    max_env_var="LONGITUDE_MAX",
    default_limits=(-10.0, 30.0),
)

LAND_GRID_STEP: float = float(os.getenv("LAND_GRID_STEP", "1.3"))
SEA_GRID_STEP: float = float(os.getenv("SEA_GRID_STEP", "4.0"))
BATCH_SIZE: int = int(os.getenv("BATCH_SIZE", "50"))
POLL_INTERVAL_SECONDS: int = int(os.getenv("POLL_INTERVAL_SECONDS", "3600"))
INITIAL_PAST_DAYS: int = int(os.getenv("INITIAL_PAST_DAYS", "2"))

KAFKA_BOOTSTRAP_SERVERS: str = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
KAFKA_TOPIC: str = os.getenv("KAFKA_TOPIC", "openmeteo-raw")
KAFKA_DELIVERY_TIMEOUT_SECONDS: int = int(os.getenv("KAFKA_DELIVERY_TIMEOUT_SECONDS", "60"))
