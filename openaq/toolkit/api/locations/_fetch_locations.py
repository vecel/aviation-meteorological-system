from openaq import OpenAQ
from openaq.core.responses import Location, Sensor
from pathlib import Path
from typing import List, Optional

from ..._build_logger import build_logger
from .._parameters import API_KEY

__all__ = ["fetch_locations"]


def fetch_locations(
    api_key: str = API_KEY,
    log_path: Optional[Path] = None,
    verbose: bool = False
) -> List[Location]:
    """Fetch all available locations from the OpenAQ API across paginated responses.

    Logs progress and errors to ``stdout`` and optionally appends them to
    ``log_path``, making it suitable for containerized execution such as Docker.

    Args:
        api_key: OpenAQ API key used to authenticate requests.
        log_path: Optional path to a log file where log records are appended.
        verbose: When ``True``, enables ``DEBUG``-level logging details.

    Returns:
        List of ``Location`` objects retrieved from OpenAQ.
    """
    logger = build_logger(
        name="openaq.fetch_locations",
        log_path=log_path,
        verbose=verbose,
    )

    limit = 1_000
    if limit <= 0:
        logger.error("Invalid page limit (%d); must be greater than 0.", limit)
        return []

    logger.info("Started sensors detection procedure.")
    logger.info("Scanning available locations...")
    if log_path is not None:
        logger.debug("Logging to file: %s", Path(log_path))

    locations: List[Location] = []
    page = 1
    total = 0

    try:
        with OpenAQ(api_key=api_key) as client:
            while True:
                logger.debug("Fetching locations page %d (limit=%d).", page, limit)

                try:
                    resp = client.locations.list(page=page, limit=limit)
                except Exception as exc:
                    logger.error("Failed to fetch locations on page %d: %s", page, exc)
                    break

                results = getattr(resp, "results", None) or []
                if not results:
                    logger.debug("No more results on page %d.", page)
                    break

                n_items = len(results)
                total += n_items
                locations.extend(results)

                logger.debug("Page %5d: got %d items (total: %d).", page, n_items, total)
                page += 1

    except Exception as exc:
        logger.error("Client initialization or session error: %s", exc)

    logger.info("Finished scanning locations. Total collected: %d.", total)
    return locations