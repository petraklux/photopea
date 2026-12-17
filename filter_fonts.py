#!/usr/bin/env python3
"""Conservatively filter Photopea font indexes and optionally remove unused fonts.

Dry-run is the default. Pass --apply to modify files. Database backups are created
before writing. The script aborts rather than deleting fonts if an index cannot be
parsed safely.

Typical build flow (fonts are downloaded only after deciding which to keep):
  1. filter_fonts.py --manifest-out m.json    # decide (dry-run), no fonts needed on disk
  2. download_fonts.py --manifest m.json      # download only those fonts
  3. filter_fonts.py --apply --yes --drop-missing --no-backup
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
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(os.environ.get("PHOTOPEA_ROOT", "www.photopea.com")).resolve()
FONTS_DIR = (ROOT / "rsrc" / "fonts").resolve()
FONT_EXT_RE = re.compile(r"\.(otf|ttc|ttf|woff2)$", re.IGNORECASE)
HERE = Path(__file__).resolve().parent
LATIN_LIST_FILE = Path(os.environ.get("LATIN_FONT_LIST", HERE / "latin-fonts.txt"))
ZH_LIST_FILE = Path(os.environ.get("ZH_FONT_LIST", HERE / "zh-fonts.txt"))
CJK_FLAG = 128  # FLG 的第 7 位：上游中文字体（Noto SC/TC、Source Han、ZCOOL、马善政等）都带这一位
THUMB_W, THUMB_H, THUMB_COLS = 120, 20, 16  # fonts.png: 每个字体一块 120x20，共 16 列，按列填充

# 运行时由命令行设置
LATIN_MODE = "list"          # list: 只保留 latin-fonts.txt 里的；all: 保留所有英文名字体
LATIN_FAMILIES: set[str] = set()
ZH_RULES: dict[str, set[str] | None] = {}   # 家族(规范化) -> 允许的字重(规范化)集合；None 表示全部字重
DROP_MISSING = False

# Match normalized family names or relative font paths. Keep this list conservative.
# 明确排除的非目标文字系统（在家族名或文件路径中出现即排除）。
EXCLUDE_KEYWORDS = (
    "notosansjp", "notoserifjp", "notosanskr", "notoserifkr",
    "sourcehansansjp", "sourcehanserifjp", "sourcehansanskr", "sourcehanserifkr", "arabic", "hebrew", "devanagari",
    "thai", "tamil", "bengali", "telugu", "kannada", "malayalam", "gujarati",
    "gurmukhi", "sinhala", "khmer", "myanmar", "georgian", "armenian", "ethiopic",
)


def normalized(value: str) -> str:
    return re.sub(r"[\s_-]+", "", value).casefold()


def load_latin_families(path: Path) -> set[str]:
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            names.add(normalized(line))
    return names


def load_zh_rules(path: Path) -> dict[str, set[str] | None]:
    """每行一个家族；"家族: 字重1, 字重2" 表示只保留这些字重（用于体积很大的 Source Han）。"""
    rules: dict[str, set[str] | None] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        family, _, styles = line.partition(":")
        wanted = {normalized(x) for x in styles.split(",") if x.strip()}
        rules[normalized(family)] = wanted or None
    return rules


def is_allowed_font(family: str, style: str, url: str) -> bool:
    family_n, url_n = normalized(family), normalized(url)
    combined = family_n + " " + url_n
    if any(keyword in combined for keyword in EXCLUDE_KEYWORDS):
        return False
    if family_n in ZH_RULES:
        styles = ZH_RULES[family_n]
        return styles is None or normalized(style) in styles
    if LATIN_MODE == "all":
        # Heuristic, not a guarantee of language coverage.
        return family.isascii() and Path(url).name.isascii()
    # 英文：家族名必须与 latin-fonts.txt 中的某一项完全一致（不再做前缀匹配，
    # 否则 "notosans" 会连带保留 Noto Sans Math/Symbols/Cuneiform 等几十个无关家族）。
    return family_n in LATIN_FAMILIES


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
        # mkstemp 创建的文件权限是 0600；保留原文件权限，否则非 root 运行用户读不到。
        shutil.copymode(path, temp_name)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


@dataclass
class DbResult:
    referenced: set[Path] = field(default_factory=set)
    before: int = 0
    after: int = 0
    kept_index: list[int] = field(default_factory=list)   # 保留项在原列表里的下标
    families: set[str] = field(default_factory=set)       # 索引里出现过的家族（规范化）
    cjk_all: set[str] = field(default_factory=set)        # 带 CJK 标志的家族（原名）
    cjk_kept: set[str] = field(default_factory=set)       # 其中被保留的


def process_database(path: Path, apply: bool, backup: bool = True) -> DbResult:
    source = path.read_text(encoding="utf-8")
    marker = re.search(r"\bvar\s+FNTS\s*=", source)
    if not marker:
        raise ValueError(f"No `var FNTS =` declaration found in {path}")
    start, end, obj = extract_json_object(source, marker)
    original = obj["list"]
    kept: list[str] = []
    res = DbResult(before=len(original))
    previous = ("", "", "0", "0")
    for idx, raw in enumerate(original):
        if not isinstance(raw, str):
            raise ValueError(f"Non-string font record in {path}")
        ff, fsf, psn, flg, cat, url = expand_entry(raw, previous)
        previous = (ff, fsf, flg, cat)
        res.families.add(normalized(ff))
        is_cjk = flg.isdigit() and int(flg) & CJK_FLAG != 0
        if is_cjk:
            res.cjk_all.add(ff)
        if is_allowed_font(ff, fsf, url):
            resolved = resolve_font_path(url)
            if DROP_MISSING and not resolved.is_file():
                continue
            kept.append(",".join((ff, fsf, psn, flg, cat, url)))
            res.kept_index.append(idx)
            res.referenced.add(resolved)
            if is_cjk:
                res.cjk_kept.add(ff)
    obj["list"] = kept
    res.after = len(kept)
    replacement = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    updated = source[:start] + replacement + source[end:]
    atomic_write(path, updated, apply, backup)
    return res


def rebuild_sprite(kept_index: list[int], total: int) -> None:
    """fonts.png 的缩略图顺序与 FNTS 一致；索引精简后必须同步重排，否则字体预览会错位。

    布局（官方文档）：每块 120x20，16 列，先填满第一列再填下一列，
    每列高度 = ceil(总数/16)。图片尺寸与预期不符时不动它并给出警告。
    """
    png = FONTS_DIR / "fonts.png"
    if not png.is_file():
        print("  WARNING: 没有 fonts.png，跳过缩略图重排")
        return
    try:
        from PIL import Image
    except ImportError:
        print("  WARNING: 未安装 Pillow，跳过缩略图重排（字体预览图会与列表错位）")
        return
    img = Image.open(png).convert("RGBA")
    h_old = -(-total // THUMB_COLS)
    cols_old = -(-total // h_old)
    if img.height < h_old * THUMB_H or img.width < cols_old * THUMB_W:
        print(f"  WARNING: fonts.png 尺寸 {img.size} 与预期不符（{total} 个字体），保持原样")
        return
    n = len(kept_index)
    h_new = max(1, -(-n // THUMB_COLS))
    out = Image.new("RGBA", (img.width, h_new * THUMB_H), (0, 0, 0, 0))
    for j, i in enumerate(kept_index):
        sx, sy = (i // h_old) * THUMB_W, (i % h_old) * THUMB_H
        dx, dy = (j // h_new) * THUMB_W, (j % h_new) * THUMB_H
        out.paste(img.crop((sx, sy, sx + THUMB_W, sy + THUMB_H)), (dx, dy))
    fd, tmp = tempfile.mkstemp(prefix="fonts.png.", dir=str(png.parent))
    os.close(fd)
    try:
        out.save(tmp, format="PNG", optimize=True)
        shutil.copymode(png, tmp)
        os.replace(tmp, png)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(f"  fonts.png: {img.size} -> {out.size}")


def active_dbs_files(dbs_files: list[Path]) -> list[Path]:
    """只处理 index.html 实际引用的字体索引。

    上游仓库自带过期的 DBS*.js 快照，其中的字体地址已失效（大量 404），
    不能参与保留清单。index.html 缺失或没有引用任何一个时，退回全部文件。
    """
    index = ROOT / "index.html"
    if not index.is_file():
        return dbs_files
    text = index.read_text(encoding="utf-8", errors="ignore")
    referenced = set(re.findall(r"code/dbs/(DBS[^/\"']+\.js)", text))
    active = [p for p in dbs_files if p.name in referenced]
    return active or dbs_files


def main() -> int:
    global LATIN_MODE, LATIN_FAMILIES, DROP_MISSING, ZH_RULES
    parser = argparse.ArgumentParser(description="Filter Photopea fonts safely")
    parser.add_argument("--apply", action="store_true", help="write indexes and delete unreferenced font files")
    parser.add_argument("--yes", action="store_true", help="skip interactive confirmation (for Docker builds)")
    parser.add_argument("--keep-files", action="store_true", help="filter indexes but do not delete font files")
    parser.add_argument("--no-backup", action="store_true", help="do not create .bak backups (for Docker builds, so backups do not ship in the image)")
    parser.add_argument("--latin", choices=("list", "all"), default="list",
                        help="list: only families in latin-fonts.txt (default); all: every ASCII-named font")
    parser.add_argument("--manifest-out", type=Path, help="write the retained font paths (relative to rsrc/fonts/) as a JSON array; works in dry-run too")
    parser.add_argument("--drop-missing", action="store_true", help="drop index entries whose font file is not on disk")
    args = parser.parse_args()

    LATIN_MODE = args.latin
    DROP_MISSING = args.drop_missing
    if LATIN_MODE == "list":
        LATIN_FAMILIES = load_latin_families(LATIN_LIST_FILE)
    ZH_RULES = load_zh_rules(ZH_LIST_FILE)

    if not ROOT.is_dir():
        raise FileNotFoundError(f"Photopea root does not exist: {ROOT}")
    all_dbs_files = sorted((ROOT / "code" / "dbs").glob("DBS*.js"))
    dbs_files = active_dbs_files(all_dbs_files)
    stale_dbs_files = [p for p in all_dbs_files if p not in dbs_files]
    for stale in stale_dbs_files:
        print(f"  Ignoring stale font index not referenced by index.html: {stale.name}")
    if not dbs_files:
        raise FileNotFoundError(f"No DBS*.js files found under {ROOT / 'code' / 'dbs'}")

    # Parse every matching database before changing any file; fail closed on unknown formats.
    plans: list[tuple[Path, DbResult]] = []
    all_kept: set[Path] = set()
    for db_path in dbs_files:
        db_text = db_path.read_text(encoding="utf-8")
        if not re.search(r"\bvar\s+FNTS\s*=", db_text):
            continue
        res = process_database(db_path, apply=False)
        plans.append((db_path, res))
        all_kept.update(res.referenced)
    if not plans:
        raise ValueError(f"No FNTS font index found in {ROOT / 'code' / 'dbs'}")

    if args.manifest_out:
        seen = set().union(*(r.families for _, r in plans))
        if LATIN_MODE == "list":
            missing_names = sorted(n for n in LATIN_FAMILIES if n not in seen)
            if missing_names:
                print(f"  提示: latin-fonts.txt 中有 {len(missing_names)} 个名字在字体库里没找到: " + ", ".join(missing_names))
        missing_zh = sorted(n for n in ZH_RULES if n not in seen)
        if missing_zh:
            print(f"  提示: zh-fonts.txt 中有 {len(missing_zh)} 个名字在字体库里没找到: " + ", ".join(missing_zh))
        cjk_all = set().union(*(r.cjk_all for _, r in plans))
        cjk_kept = set().union(*(r.cjk_kept for _, r in plans))
        print(f"  带中日韩标志（FLG 第 7 位）的字体家族共 {len(cjk_all)} 个，保留 {len(cjk_kept)} 个")
        print("  保留的 CJK 家族: " + (", ".join(sorted(cjk_kept)) or "（无）"))
        print("  未保留的 CJK 家族: " + (", ".join(sorted(cjk_all - cjk_kept)) or "（无）"))

    if args.manifest_out:
        rels = sorted(p.relative_to(FONTS_DIR).as_posix() for p in all_kept)
        args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
        args.manifest_out.write_text(json.dumps(rels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"  Wrote {len(rels)} retained font paths to {args.manifest_out}")

    font_files = [Path(p).resolve() for p in glob.glob(str(FONTS_DIR / "**" / "*"), recursive=True)
                  if os.path.isfile(p) and FONT_EXT_RE.search(p)]
    to_remove = [p for p in font_files if p not in all_kept]
    total_bytes = sum(p.stat().st_size for p in to_remove)

    print("Font filtering preview" if not args.apply else "Applying font filtering")
    for db_path, res in plans:
        print(f"  {db_path.name}: {res.before} -> {res.after} records")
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
    results = [process_database(db_path, apply=True, backup=not args.no_backup) for db_path, _ in plans]
    for stale in stale_dbs_files:
        stale.unlink()
        print(f"  Removed stale font index: {stale.name}")
    if len(results) == 1:
        try:
            rebuild_sprite(results[0].kept_index, results[0].before)
        except Exception as exc:  # 缩略图问题不应让构建失败
            print(f"  WARNING: 缩略图重排失败，保持原样: {exc}")
    else:
        print("  WARNING: 存在多个字体索引，跳过缩略图重排")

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
