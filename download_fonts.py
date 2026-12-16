#!/usr/bin/env python3
"""Download only the font files listed in a filtered Photopea font manifest."""
from __future__ import annotations

import argparse
import json
import os
import random
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen

DEFAULT_BASE_URL = "https://www.photopea.com/rsrc/fonts/"


def safe_relative_path(value: str) -> PurePosixPath:
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError(f"Unsafe font URL path: {value!r}")
    if ":" in path.parts[0]:
        raise ValueError(f"Invalid font URL path: {value!r}")
    return path


def download_one(item: str, root: Path, base_url: str, timeout: int, retries: int) -> tuple[str, int]:
    relative = safe_relative_path(item)
    destination = root.joinpath(*relative.parts)
    destination.parent.mkdir(parents=True, exist_ok=True)
    url = urljoin(base_url, quote(relative.as_posix(), safe="/"))

    if destination.is_file() and destination.stat().st_size > 0:
        return item, destination.stat().st_size

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        temp_name = None
        try:
            request = Request(url, headers={"User-Agent": "Photopea-font-mirror/1.0", "Accept": "*/*"})
            with urlopen(request, timeout=timeout) as response:
                fd, temp_name = tempfile.mkstemp(prefix=destination.name + ".", dir=str(destination.parent))
                size = 0
                with os.fdopen(fd, "wb") as output:
                    while True:
                        chunk = response.read(1024 * 256)
                        if not chunk:
                            break
                        output.write(chunk)
                        size += len(chunk)
                if size == 0:
                    raise IOError(f"Empty response for {url}")
                os.replace(temp_name, destination)
                temp_name = None
                return item, size
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if isinstance(exc, HTTPError) and exc.code == 404:
                break
            if attempt < retries:
                time.sleep(min(2 ** attempt + random.random(), 10))
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)
    raise RuntimeError(f"Failed to download {item} from {url}: {last_error}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Download filtered Photopea fonts concurrently")
    parser.add_argument("--manifest", type=Path, default=Path("/tmp/photopea-fonts.json"))
    parser.add_argument("--output", type=Path, default=Path("www.photopea.com/rsrc/fonts"))
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--workers", type=int, default=int(os.environ.get("FONT_DOWNLOAD_WORKERS", "24")))
    parser.add_argument("--timeout", type=int, default=45)
    parser.add_argument("--retries", type=int, default=3)
    args = parser.parse_args()

    urls = json.loads(args.manifest.read_text(encoding="utf-8"))
    if not isinstance(urls, list) or not all(isinstance(x, str) for x in urls):
        raise ValueError("Manifest must be a JSON array of relative font URL strings")
    urls = sorted(set(urls))
    if not urls:
        raise RuntimeError("Filtered font manifest is empty; refusing to continue")
    if not 1 <= args.workers <= 128:
        raise ValueError("--workers must be between 1 and 128")

    print(f"Downloading {len(urls)} retained fonts with {args.workers} workers")
    total_bytes = 0
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(download_one, item, args.output, args.base_url, args.timeout, args.retries): item
            for item in urls
        }
        completed = 0
        for future in as_completed(futures):
            completed += 1
            item = futures[future]
            try:
                _, size = future.result()
                total_bytes += size
                print(f"[{completed}/{len(urls)}] OK {item} ({size:,} bytes)", flush=True)
            except Exception as exc:
                failures.append(f"{item}: {exc}")
                print(f"[{completed}/{len(urls)}] FAILED {item}: {exc}", flush=True)

    if failures:
        raise RuntimeError(f"{len(failures)} font downloads failed:\n" + "\n".join(failures))
    print(f"Completed: {len(urls)} fonts, {total_bytes / (1024 * 1024):.2f} MiB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
