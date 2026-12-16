#!/usr/bin/env python3
"""Download only the font files listed in a filtered Photopea font manifest.

在原有实现（urllib、线程池、重试、安全路径检查）基础上：
- 上游已不存在的字体（HTTP 404）只警告并跳过，不再让整个构建失败；
  filter_fonts.py --drop-missing 会把它们从索引里去掉。缺失超过 5% 才终止（通常说明上游目录结构变了）。
- 其余错误重试后仍失败则终止构建，绝不悄悄漏字体。
- 校验 Content-Length，处理 IncompleteRead 等 http.client 异常（可重试）。
- 日志按进度汇总，不再每个字体一行。
"""
from __future__ import annotations

import argparse
import http.client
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
MAX_MISSING_RATIO = 0.05


def safe_relative_path(value: str) -> PurePosixPath:
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError(f"Unsafe font URL path: {value!r}")
    if ":" in path.parts[0]:
        raise ValueError(f"Invalid font URL path: {value!r}")
    return path


def download_one(item: str, root: Path, base_url: str, timeout: int, retries: int) -> tuple[str, str, int]:
    """返回 (路径, 状态, 字节数)，状态为 cached / ok / missing；失败抛 RuntimeError。"""
    relative = safe_relative_path(item)
    destination = root.joinpath(*relative.parts)
    destination.parent.mkdir(parents=True, exist_ok=True)
    url = urljoin(base_url, quote(relative.as_posix(), safe="/"))

    if destination.is_file() and destination.stat().st_size > 0:
        return item, "cached", destination.stat().st_size

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        temp_name = None
        try:
            request = Request(url, headers={"User-Agent": "Photopea-font-mirror/1.0", "Accept": "*/*"})
            with urlopen(request, timeout=timeout) as response:
                expected = response.headers.get("Content-Length")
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
                if expected and expected.isdigit() and int(expected) != size:
                    raise IOError(f"Truncated download for {url}: {size} of {expected} bytes")
                os.chmod(temp_name, 0o644)  # mkstemp 默认 0600，运行时的非 root 用户读不到
                os.replace(temp_name, destination)
                temp_name = None
                return item, "ok", size
        except HTTPError as exc:
            last_error = exc
            if exc.code == 404:
                return item, "missing", 0
            if attempt < retries:
                time.sleep(min(2 ** attempt + random.random(), 10))
        except (URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            last_error = exc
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

    print(f"Downloading {len(urls)} retained fonts with {args.workers} workers", flush=True)
    started = time.time()
    stats = {"ok": 0, "cached": 0, "missing": 0}
    total_bytes = 0
    missing: list[str] = []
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
                _, status, size = future.result()
                stats[status] += 1
                total_bytes += size
                if status == "missing":
                    missing.append(item)
                    print(f"MISSING (HTTP 404) {item}", flush=True)
            except Exception as exc:
                failures.append(f"{item}: {exc}")
                print(f"FAILED {item}: {exc}", flush=True)
            if completed % 100 == 0 or completed == len(urls):
                print(f"  [{completed}/{len(urls)}] {time.time() - started:.0f}s", flush=True)

    print(f"Completed: {stats['ok']} downloaded, {stats['cached']} already present, "
          f"{stats['missing']} missing upstream (404), {len(failures)} failed; "
          f"{total_bytes / (1024 * 1024):.2f} MiB in {time.time() - started:.0f}s")
    if failures:
        raise RuntimeError(f"{len(failures)} font downloads failed:\n" + "\n".join(failures))
    if len(missing) > max(2, int(len(urls) * MAX_MISSING_RATIO)):
        raise RuntimeError(
            f"{len(missing)} of {len(urls)} fonts are missing upstream (>{MAX_MISSING_RATIO:.0%}); "
            "the upstream font layout may have changed. Refusing to publish an image without those fonts."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
