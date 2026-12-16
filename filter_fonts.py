#!/usr/bin/env python3
"""Conservatively filter Photopea font indexes and optionally remove unused fonts.

Dry-run is the default. Pass --apply to modify files. Database backups are created
before writing. The script aborts rather than deleting fonts if an index cannot be
parsed safely.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ.get("PHOTOPEA_ROOT", "www.photopea.com")).resolve()
FONTS_DIR = (ROOT / "rsrc" / "fonts").resolve()
FONT_EXT_RE = re.compile(r"\.(otf|ttc|ttf|woff2)$", re.IGNORECASE)

# Match normalized family names or relative font paths. Keep this list conservative.
ZH_KEEP_KEYWORDS = (
    "notosanssc", "notoserifsc", "sourcehansans", "sourcehanserif",
    "zcool", "mashanzheng", "longcang", "liujianmaocao", "pingfang",
    "yahei", "simsun", "simhei", "kaiti", "wenquanyi",
)
EXCLUDE_KEYWORDS = (
    "notosansjp", "notoserifjp", "notosanskr", "notoserifkr",
    "notosanstc", "notoseriftc", "notosanshk", "arabic", "hebrew",
    "devanagari", "thai", "tamil", "bengali", "telugu", "kannada",
    "malayalam", "gujarati", "gurmukhi", "sinhala", "khmer", "myanmar",
    "georgian", "armenian", "ethiopic",
)


def normalized(value: str) -> str:
    return re.sub(r"[\s_-]+", "", value).casefold()


def is_allowed_font(family: str, url: str) -> bool:
    family_n, url_n = normalized(family), normalized(url)
    combined = family_n + " " + url_n
    if any(keyword in combined for keyword in EXCLUDE_KEYWORDS):
        return False
    if any(keyword in combined for keyword in ZH_KEEP_KEYWORDS):
        return True
    # Heuristic, not a guarantee of language coverage.
    return family.isascii() and Path(url).name.isascii()


def extract_json_object(source: str, marker: re.Match[str]) -> tuple[int, int, dict]:
    """Extract a JSON object after `var FNTS =`, respecting quoted braces."""
    start = source.find("{", marker.end())
    if start < 0:
        raise ValueError("FNTS assignment has no opening brace")
    depth = 0
    in_string = False
    escaped = False
    quote = ""
    end = -1
    for i in range(start, len(source)):
        ch = source[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                in_string = False
            continue
        if ch in ('"', "'"):
            # JSON only permits double quotes; single quotes will fail json.loads.
            in_string, quote = True, ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end < 0:
        raise ValueError("Unbalanced FNTS object")
    obj = json.loads(source[start:end])
    if not isinstance(obj, dict) or not isinstance(obj.get("list"), list):
        raise ValueError("FNTS must be a JSON object containing a list array")
    return start, end, obj


def resolve_font_path(url: str) -> Path:
    candidate = (FONTS_DIR / url).resolve()
    if candidate != FONTS_DIR and FONTS_DIR not in candidate.parents:
        raise ValueError(f"Font path escapes fonts directory: {url!r}")
    return candidate


def expand_entry(item: str, previous: tuple[str, str, str, str]) -> tuple[str, str, str, str, str, str]:
    fields = item.split(",")
    if len(fields) != 6:
        raise ValueError(f"Expected 6 comma-separated fields, got {len(fields)}: {item!r}")
    ff, fsf, psn, flg, cat, url = fields
    prev_ff, prev_fsf, prev_flg, prev_cat = previous
    ff = ff or prev_ff
    fsf = fsf or prev_fsf
    flg = flg or prev_flg
    cat = cat or prev_cat
    if not ff:
        raise ValueError(f"Font family could not be resolved: {item!r}")
    if not psn:
        psn = (ff + "-" + fsf).replace(" ", "")
    elif psn == "a":
        psn = ff.replace(" ", "")
    if not url:
        url = "fs/" + psn + ".otf"
    elif url == "a":
        url = "gf/" + psn + ".otf"
    return ff, fsf, psn, flg, cat, url


def atomic_write(path: Path, content: str, apply: bool, backup: bool = True) -> None:
    if not apply:
        return
    if backup:
        backup_path = path.with_suffix(path.suffix + ".bak")
        if not backup_path.exists():
            shutil.copy2(path, backup_path)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def process_database(path: Path, apply: bool, backup: bool = True) -> tuple[set[Path], int, int]:
    source = path.read_text(encoding="utf-8")
    marker = re.search(r"\bvar\s+FNTS\s*=", source)
    if not marker:
        raise ValueError(f"No `var FNTS =` declaration found in {path}")
    start, end, obj = extract_json_object(source, marker)
    original = obj["list"]
    kept: list[str] = []
    referenced: set[Path] = set()
    previous = ("", "", "0", "0")
    for raw in original:
        if not isinstance(raw, str):
            raise ValueError(f"Non-string font record in {path}")
        ff, fsf, psn, flg, cat, url = expand_entry(raw, previous)
        previous = (ff, fsf, flg, cat)
        if is_allowed_font(ff, url):
            resolved = resolve_font_path(url)
            kept.append(",".join((ff, fsf, psn, flg, cat, url)))
            referenced.add(resolved)
    obj["list"] = kept
    replacement = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    updated = source[:start] + replacement + source[end:]
    atomic_write(path, updated, apply, backup)
    return referenced, len(original), len(kept)


def main() -> int:
    parser = argparse.ArgumentParser(description="Filter Photopea fonts safely")
    parser.add_argument("--apply", action="store_true", help="write indexes and delete unreferenced font files")
    parser.add_argument("--yes", action="store_true", help="skip interactive confirmation (for Docker builds)")
    parser.add_argument("--keep-files", action="store_true", help="filter indexes but do not delete font files")
    parser.add_argument("--no-backup", action="store_true", help="do not create .bak backups (for Docker builds, so backups do not ship in the image)")
    args = parser.parse_args()

    if not ROOT.is_dir():
        raise FileNotFoundError(f"Photopea root does not exist: {ROOT}")
    dbs_files = sorted((ROOT / "code" / "dbs").glob("DBS*.js"))
    if not dbs_files:
        raise FileNotFoundError(f"No DBS*.js files found under {ROOT / 'code' / 'dbs'}")

    # Parse every matching database before changing any file; fail closed on unknown formats.
    plans = []
    all_kept: set[Path] = set()
    for db_path in dbs_files:
        db_text = db_path.read_text(encoding="utf-8")
        if not re.search(r"\bvar\s+FNTS\s*=", db_text):
            continue
        refs, before, after = process_database(db_path, apply=False)
        plans.append((db_path, before, after))
        all_kept.update(refs)
    if not plans:
        raise ValueError(f"No FNTS font index found in {ROOT / 'code' / 'dbs'}")

    font_files = [Path(p).resolve() for p in glob.glob(str(FONTS_DIR / "**" / "*"), recursive=True)
                  if os.path.isfile(p) and FONT_EXT_RE.search(p)]
    to_remove = [p for p in font_files if p not in all_kept]
    total_bytes = sum(p.stat().st_size for p in to_remove)

    print("Font filtering preview" if not args.apply else "Applying font filtering")
    for db_path, before, after in plans:
        print(f"  {db_path.name}: {before} -> {after} records")
    print(f"  Font files: {len(font_files)} total, {len(all_kept)} referenced, {len(to_remove)} candidates for removal")
    print(f"  Potential space reclaimed: {total_bytes / (1024 * 1024):.2f} MiB")
    if to_remove:
        print("  Candidate files:")
        for candidate in to_remove:
            print(f"    - {candidate.relative_to(FONTS_DIR)}")

    if not args.apply:
        print("Dry-run only. Re-run with --apply to modify files.")
        return 0
    if not args.yes and not args.keep_files and sys.stdin.isatty():
        answer = input("Delete unreferenced font files? Type DELETE to continue: ")
        if answer != "DELETE":
            print("Cancelled; no changes made.")
            return 0

    # Re-parse and write only after every database passed validation.
    for db_path, _, _ in plans:
        process_database(db_path, apply=True, backup=not args.no_backup)

    removed = 0
    if not args.keep_files:
        for path in to_remove:
            # Re-check containment immediately before deletion.
            if FONTS_DIR not in path.parents:
                raise ValueError(f"Refusing to delete path outside fonts directory: {path}")
            path.unlink()
            removed += 1
        for directory, dirs, _ in os.walk(FONTS_DIR, topdown=False):
            for name in dirs:
                child = Path(directory) / name
                try:
                    child.rmdir()
                except OSError:
                    pass
    print(f"Done. Removed {removed} font files." + ("" if args.no_backup else " Database backups use the .js.bak suffix."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
