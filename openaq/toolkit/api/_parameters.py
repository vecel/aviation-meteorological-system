import os
from pathlib import Path
from typing import Tuple


def _load_secret(
    env_var: str,
    default_secret_path: str,
    required: bool = False,
) -> str:
    """Load a secret from a file path (Docker secret / *_FILE) or environment variable."""
    file_path = os.getenv(f"{env_var}_FILE") or default_secret_path
    secret_file = Path(file_path)

    if secret_file.is_file():
        value = secret_file.read_text(encoding="utf-8").strip()
        if value:
            return value

    env_value = os.getenv(env_var, "").strip()
    if env_value:
        return env_value

    if required:
        raise RuntimeError(
            f"Missing required secret '{env_var}'. Expected file at '{secret_file}' "
            f"or environment variable '{env_var}'."
        )
    return ""


def _parse_limits(
    pair_env_var: str,
    min_env_var: str,
    max_env_var: str,
    default_limits: Tuple[float, float],
) -> Tuple[float, float]:
    """Parse (min, max) geographic limits from environment variables."""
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
            raise ValueError(
                f"Invalid '{pair_env_var}' value: '{pair_raw}'. Expected two numbers, e.g. '35, 65'."
            )
        min_val = float(parts[0])
        max_val = float(parts[1])

    if min_val > max_val:
        raise ValueError(
            f"Invalid bounds for '{pair_env_var}': min ({min_val}) is greater than max ({max_val})."
        )

    return (min_val, max_val)


API_KEY: str = _load_secret(
    env_var="OPENAQ_API_KEY",
    default_secret_path="/run/secrets/openaq_api_key",
    required=True,
)

LATITUDE_LIMITS: Tuple[float, float] = _parse_limits(
    pair_env_var="LATITUDE_LIMITS",
    min_env_var="LATITUDE_MIN",
    max_env_var="LATITUDE_MAX",
    default_limits=(35.0, 65.0),
)

LONGITUDE_LIMITS: Tuple[float, float] = _parse_limits(
    pair_env_var="LONGITUDE_LIMITS",
    min_env_var="LONGITUDE_MIN",
    max_env_var="LONGITUDE_MAX",
    default_limits=(-10.0, 30.0),
)

__all__ = [
    "API_KEY",
    "LATITUDE_LIMITS",
    "LONGITUDE_LIMITS",
]