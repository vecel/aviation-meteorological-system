from pathlib import Path
from time import monotonic, sleep
from typing import List

from confluent_kafka import Producer
from global_land_mask import globe
import numpy as np
import pandas as pd
import requests

from toolkit import build_logger, write_csv_safely
from toolkit.api._parameters import (
    BATCH_SIZE,
    INITIAL_PAST_DAYS,
    KAFKA_BOOTSTRAP_SERVERS,
    KAFKA_DELIVERY_TIMEOUT_SECONDS,
    KAFKA_TOPIC,
    LAND_GRID_STEP,
    LATITUDE_LIMITS,
    LONGITUDE_LIMITS,
    POLL_INTERVAL_SECONDS,
    SEA_GRID_STEP,
)

DATA_FOLDER_PATH = Path("/app/data")
GRID_CSV = DATA_FOLDER_PATH / "grid_points.csv"
STATE_CSV = DATA_FOLDER_PATH / "grid_state.csv"
APP_LOG_PATH = Path("/app/logs/weather_app.log")

OPENMETEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARIABLES = [
    "temperature_2m",
    "precipitation",
    "cloud_cover",
    "visibility",
    "surface_pressure",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "weather_code",
]


def _create_producer(
    bootstrap_servers: str = KAFKA_BOOTSTRAP_SERVERS,
    delivery_timeout_s: int = KAFKA_DELIVERY_TIMEOUT_SECONDS,
) -> Producer:
    """Create a producer that waits for all replicas and does not duplicate on its own retries."""
    return Producer({
        "bootstrap.servers": bootstrap_servers,
        "acks": "all",
        "enable.idempotence": True,
        "message.timeout.ms": delivery_timeout_s * 1000,
    })


def _publish_batch(
    producer: Producer,
    df: pd.DataFrame,
    topic: str = KAFKA_TOPIC,
    delivery_timeout_s: int = KAFKA_DELIVERY_TIMEOUT_SECONDS,
) -> int:
    """Send one CSV message (header included) per point and wait for every delivery.

    Raises RuntimeError when any message is not confirmed, so the caller does not
    advance the state. Messages delivered before the failure are sent again on the
    next attempt, so consumers should drop duplicates by (PointKey, time).
    """
    errors: list = []

    def on_delivery(err, _msg) -> None:
        if err is not None:
            errors.append(err)

    sent = 0
    for point_key, point_df in df.groupby("PointKey", sort=False):
        producer.produce(
            topic,
            key=str(point_key),
            value=point_df.to_csv(index=False, lineterminator="\n").encode("utf-8"),
            on_delivery=on_delivery,
        )
        producer.poll(0)
        sent += 1

    not_sent = producer.flush(delivery_timeout_s + 5)
    if not_sent or errors:
        raise RuntimeError(
            f"Kafka delivery failed: {not_sent} messages not sent, {len(errors)} errors"
            + (f", first: {errors[0]}" if errors else "")
        )
    return sent


def _north_africa_mask(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    """Return True for coordinates located in North Africa (Morocco, Algeria, Tunisia)."""
    morocco = (lat < 35.9) & (lon < 12.0)
    algeria_tunisia = (lat < 37.4) & (lon >= -5.3) & (lon < 12.0)
    return morocco | algeria_tunisia


def _build_adaptive_grid(logger) -> pd.DataFrame:
    """Generate dense grid over European land and coarse grid over sea."""
    lat_min, lat_max = LATITUDE_LIMITS
    lon_min, lon_max = LONGITUDE_LIMITS

    # 1. Gęsta siatka dla ldu (z wyczeniem Afryki Pónocnej)
    land_lats = np.arange(lat_min, lat_max + LAND_GRID_STEP / 2, LAND_GRID_STEP)
    land_lons = np.arange(lon_min, lon_max + LAND_GRID_STEP / 2, LAND_GRID_STEP)
    la_grid, lo_grid = np.meshgrid(land_lats, land_lons, indexing="ij")
    la_flat, lo_flat = la_grid.ravel(), lo_grid.ravel()
    land_mask = globe.is_land(la_flat, lo_flat) & (~_north_africa_mask(la_flat, lo_flat))

    land_df = pd.DataFrame({
        "Longitude": np.round(lo_flat[land_mask], 6),
        "Latitude": np.round(la_flat[land_mask], 6),
        "IsLand": True,
    })

    # 2. Rzadka siatka dla morza
    sea_lats = np.arange(lat_min, lat_max + SEA_GRID_STEP / 2, SEA_GRID_STEP)
    sea_lons = np.arange(lon_min, lon_max + SEA_GRID_STEP / 2, SEA_GRID_STEP)
    sla_grid, slo_grid = np.meshgrid(sea_lats, sea_lons, indexing="ij")
    sla_flat, slo_flat = sla_grid.ravel(), slo_grid.ravel()
    sea_mask = (~globe.is_land(sla_flat, slo_flat)) & (~_north_africa_mask(sla_flat, slo_flat))

    sea_df = pd.DataFrame({
        "Longitude": np.round(slo_flat[sea_mask], 6),
        "Latitude": np.round(sla_flat[sea_mask], 6),
        "IsLand": False,
    })

    grid_df = pd.concat([land_df, sea_df], ignore_index=True)
    grid_df.insert(0, "PointKey", np.arange(1, len(grid_df) + 1))

    logger.info(
        "Built adaptive grid: %d land points (step=%.2f) + %d sea points (step=%.2f) = %d total",
        len(land_df),
        LAND_GRID_STEP,
        len(sea_df),
        SEA_GRID_STEP,
        len(grid_df),
    )
    write_csv_safely(df=grid_df, target_path=GRID_CSV, logger=logger)
    return grid_df


def _load_or_init_state(logger) -> pd.DataFrame:
    if STATE_CSV.is_file():
        state_df = pd.read_csv(STATE_CSV)
        logger.info("Loaded existing grid state from %s (%d points)", STATE_CSV, len(state_df))
        return state_df

    grid_df = _build_adaptive_grid(logger)
    grid_df["LastTimestamp"] = pd.NA
    write_csv_safely(df=grid_df, target_path=STATE_CSV, logger=logger)
    return grid_df


def _resolve_past_days(batch_df: pd.DataFrame, now_utc: pd.Timestamp) -> int:
    if batch_df["LastTimestamp"].isna().any():
        return INITIAL_PAST_DAYS
    oldest_last = pd.to_datetime(batch_df["LastTimestamp"], utc=True).min()
    hours_behind = (now_utc - oldest_last).total_seconds() / 3600.0
    return 0 if hours_behind <= 18 else INITIAL_PAST_DAYS

REQUEST_ATTEMPTS = 3


def _get_with_retries(params: dict, logger) -> requests.Response:
    """GET with retries for 429, 5xx and network errors."""
    for attempt in range(1, REQUEST_ATTEMPTS + 1):
        try:
            resp = requests.get(OPENMETEO_URL, params=params, timeout=30)
        except (requests.ConnectionError, requests.Timeout) as exc:
            reason, wait_s = repr(exc), 5 * 2 ** (attempt - 1)
        else:
            if resp.status_code == 429:
                reason, wait_s = "rate limit (429)", 25 * attempt
            elif resp.status_code >= 500:
                reason, wait_s = f"server error ({resp.status_code})", 5 * 2 ** (attempt - 1)
            else:
                resp.raise_for_status()
                return resp

        if attempt == REQUEST_ATTEMPTS:
            raise RuntimeError(f"Open-Meteo failed after {attempt} attempts: {reason}")

        logger.warning("Open-Meteo %s; retry %d/%d in %ds", reason, attempt, REQUEST_ATTEMPTS - 1, wait_s)
        sleep(wait_s)

def _fetch_batch(batch_df: pd.DataFrame, logger) -> List[pd.DataFrame]:
    now_utc = pd.Timestamp.now(tz="UTC").floor("h")
    past_days = _resolve_past_days(batch_df, now_utc)

    params = {
        "latitude": ",".join(batch_df["Latitude"].astype(str)),
        "longitude": ",".join(batch_df["Longitude"].astype(str)),
        "hourly": ",".join(HOURLY_VARIABLES),
        "past_days": past_days,
        "forecast_days": 1,
        "timezone": "UTC",
    }

    payload = _get_with_retries(params, logger).json()
    if isinstance(payload, dict):
        payload = [payload]

    if len(payload) != len(batch_df):
        logger.warning(
            "Open-Meteo returned %d locations for %d requested points; skipping batch",
            len(payload), len(batch_df),
        )
        return []

    frames: List[pd.DataFrame] = []

    for (_, row), item in zip(batch_df.iterrows(), payload):
        hourly = item.get("hourly", {})
        if not hourly or "time" not in hourly:
            continue

        point_df = pd.DataFrame(hourly)
        point_df["time_dt"] = pd.to_datetime(point_df["time"], utc=True)
        point_df = point_df[point_df["time_dt"] <= now_utc]

        if pd.notna(row["LastTimestamp"]):
            last_dt = pd.to_datetime(row["LastTimestamp"], utc=True)
            point_df = point_df[point_df["time_dt"] > last_dt]

        if point_df.empty:
            continue

        point_df = point_df.drop(columns=["time_dt"])
        point_df.insert(0, "PointKey", int(row["PointKey"]))
        point_df.insert(1, "Longitude", float(row["Longitude"]))
        point_df.insert(2, "Latitude", float(row["Latitude"]))
        point_df.insert(3, "IsLand", bool(row["IsLand"]))
        frames.append(point_df)

    return frames

STATE_SAVE_EVERY = 10
def run_cycle(state_df: pd.DataFrame, producer: Producer, logger) -> pd.DataFrame:
    logger.info("Starting Open-Meteo ingestion cycle for %d points", len(state_df))
    unsaved = 0

    try:
        for start_idx in range(0, len(state_df), BATCH_SIZE):
            batch_df = state_df.iloc[start_idx : start_idx + BATCH_SIZE]
            try:
                frames = _fetch_batch(batch_df, logger)
            except Exception:
                logger.exception("Failed to fetch batch starting at index %d", start_idx)
                sleep(3.0)
                continue

            if frames:
                combined_df = pd.concat(frames, ignore_index=True)
                try:
                    _publish_batch(producer, combined_df)
                except Exception:
                    logger.exception("Failed to publish batch starting at index %d to Kafka", start_idx)
                    sleep(3.0)
                    continue

                max_times = combined_df.groupby("PointKey")["time"].max()
                mask = state_df["PointKey"].isin(max_times.index)
                state_df.loc[mask, "LastTimestamp"] = state_df.loc[mask, "PointKey"].map(max_times)

                unsaved += 1
                if unsaved >= STATE_SAVE_EVERY:
                    write_csv_safely(df=state_df, target_path=STATE_CSV, logger=logger)
                    unsaved = 0
                logger.info(
                    "Published %d rows (batch %d-%d) to Kafka topic %s",
                    len(combined_df),
                    start_idx,
                    start_idx + len(batch_df) - 1,
                    KAFKA_TOPIC,
                )

            sleep(2.5)

    finally:
        if unsaved:
            write_csv_safely(df=state_df, target_path=STATE_CSV, logger=logger)


    logger.info("Finished Open-Meteo ingestion cycle")
    return state_df


def main() -> None:
    logger = build_logger(name="openmeteo_ingestion", log_path=APP_LOG_PATH, verbose=False)
    state_df = _load_or_init_state(logger)
    producer = _create_producer()

    while True:
        cycle_start = monotonic()
        state_df = run_cycle(state_df, producer, logger)
        elapsed = monotonic() - cycle_start
        sleep_time = max(0.0, POLL_INTERVAL_SECONDS - elapsed)
        logger.info("Sleeping %.1fs until next cycle", sleep_time)
        sleep(sleep_time)


if __name__ == "__main__":
    main()