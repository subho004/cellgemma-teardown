"""Download selected scPerturb h5ad files (Zenodo 7041849, CC BY 4.0); run once for Phase 3 data prep.

Resumable HTTP Range downloads into *.part, md5 verified against the Zenodo API,
then renamed. Idempotent: files already present with the right size are skipped.
Stops if free disk drops below MIN_FREE_GB.
"""

import hashlib
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

import requests  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
RECORD_URL: str = "https://zenodo.org/api/records/7041849"
DEST_DIR: Path = ROOT_DIR / "data" / "scperturb"
FILES: tuple[str, ...] = (
    "AdamsonWeissman2016_GSM2406675_10X001.h5ad",
    "AdamsonWeissman2016_GSM2406677_10X005.h5ad",
    "AdamsonWeissman2016_GSM2406681_10X010.h5ad",
    "NormanWeissman2019_filtered.h5ad",
    "ReplogleWeissman2022_K562_essential.h5ad",
)
MIN_FREE_GB: float = 12.0  # stop if free disk is below this before a download
CHUNK_BYTES: int = 256 * 1024
TIMEOUT_S: int = 60
MAX_RETRIES: int = 200
WORKERS: int = 4  # files downloaded in parallel

logger = get_logger(__name__)


def free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 1e9


def md5_of(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as fh:
        while block := fh.read(CHUNK_BYTES):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, part: Path, size: int) -> None:
    """Resume into ``part`` using Range requests until ``size`` bytes are present."""
    retries = 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        if have >= size:
            return
        try:
            with requests.get(
                url, headers={"Range": f"bytes={have}-"}, stream=True, timeout=TIMEOUT_S
            ) as resp:
                if resp.status_code == 200 and have:
                    part.unlink()  # server ignored Range; restart
                    continue
                resp.raise_for_status()
                with part.open("ab") as fh:
                    for block in resp.iter_content(CHUNK_BYTES):
                        fh.write(block)
                        fh.flush()
        except requests.RequestException as exc:
            retries += 1
            log_event(
                logger,
                "scperturb.fetch",
                "error",
                reason="http",
                retry=retries,
                target=part.name,
                err=type(exc).__name__,
            )
            if retries > MAX_RETRIES:
                raise
            time.sleep(min(5 * retries, 60))


def fetch_one(entry: dict[str, object]) -> str:
    name = str(entry["key"])
    size = int(str(entry["size"]))
    expected = str(entry["checksum"]).removeprefix("md5:")
    target = DEST_DIR / name
    if target.exists() and target.stat().st_size == size:
        return "skipped"
    if free_gb(DEST_DIR) < MIN_FREE_GB:
        raise RuntimeError(f"free disk below {MIN_FREE_GB} GB, stopping")
    part = target.with_name(name + ".part")
    download(str(entry["links"]["self"]), part, size)  # type: ignore[index]
    actual = md5_of(part)
    if actual != expected:
        part.unlink()
        raise RuntimeError(f"md5 mismatch for {name}")
    part.rename(target)
    return "downloaded"


def main() -> None:
    start = time.perf_counter()
    DEST_DIR.mkdir(parents=True, exist_ok=True)
    record = requests.get(RECORD_URL, timeout=TIMEOUT_S).json()
    entries = {f["key"]: f for f in record["files"]}
    log_event(
        logger,
        "scperturb.fetch",
        "ok",
        step="start",
        files=len(FILES),
        free_gb=round(free_gb(DEST_DIR), 1),
    )

    def run(name: str) -> None:
        t0 = time.perf_counter()
        status = fetch_one(entries[name])
        log_event(
            logger,
            "scperturb.fetch",
            "ok",
            target=name,
            status=status,
            free_gb=round(free_gb(DEST_DIR), 1),
            dur_ms=int((time.perf_counter() - t0) * 1000),
        )

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for future in [pool.submit(run, name) for name in FILES]:
            future.result()
    log_event(
        logger,
        "scperturb.fetch",
        "ok",
        dur_ms=int((time.perf_counter() - start) * 1000),
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("scperturb.fetch outcome=error")
        sys.exit(1)
