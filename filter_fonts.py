#!/usr/bin/env python3
import glob
import json
import os
import re
ROOT = "www.photopea.com"
FONTS_DIR = os.path.join(ROOT, "rsrc/fonts")
FONT_EXT_RE = re.compile(r".(otf|ttc|ttf|woff2)$", re.IGNORECASE)
少量常用中文字体白名单（匹配字体家族名 ff 或文件路径，全部小写无空格）
ZH_KEEP_KEYWORDS = (
"notosanssc",
"notoserifsc",
"sourcehansans",
"sourcehanserif",
"zcool",
"mashanzheng",
"longcang",
"liujianmaocao",
"pingfang",
"yahei",
"simsun",
"simhei",
"kaiti",
"wenquanyi",
)
排除明显属于日/韩/繁中及其他非拉丁语种的大字库
EXCLUDE_KEYWORDS = (
"notosansjp",
"notoserifjp",
"notosanskr",
"notoserifkr",
"notosanstc",
"notoseriftc",
"notosanshk",
"arabic",
"hebrew",
"devanagari",
"thai",
"tamil",
"bengali",
"telugu",
"kannada",
"malayalam",
"gujarati",
"gurmukhi",
"sinhala",
"khmer",
"myanmar",
"georgian",
"armenian",
"ethiopic",
)
def is_allowed_font(ff: str, url: str) -> bool:
norm_ff = re.sub(r"[\s-]+", "", ff).lower()
norm_url = re.sub(r"[\s-]+", "", url).lower()
combined = f"{norm_ff} {norm_url}"
if any(k in combined for k in EXCLUDE_KEYWORDS):
    return False

if any(k in combined for k in ZH_KEEP_KEYWORDS):
    return True

# 其余仅保留纯 ASCII 命名（通常为英文/拉丁字体）
return ff.isascii() and os.path.basename(url).isascii()
def filter_dbs_and_collect_urls() -> set[str]:
dbs_files = glob.glob(os.path.join(ROOT, "code/dbs/DBS*.js"))
if not dbs_files:
raise FileNotFoundError("未找到 DBS*.js 文件")
dbs_path = dbs_files[0]
with open(dbs_path, "r", encoding="utf-8") as f:
    content = f.read()

match = re.search(r"(var\s+FNTS\s*=\s*)(\{[\w\W]+?\n\s*\})(\s*;)", content)
if not match:
    raise ValueError("无法在 DBS*.js 中解析 FNTS 对象")

fnts_obj = json.loads(match.group(2))
raw_list = fnts_obj.get("list", [])

kept_entries = []
kept_urls = set()

prev_ff, prev_fsf, prev_flg, prev_cat = "", "", "0", "0"
for item in raw_list:
    ff, fsf, psn, flg, cat, url = item.split(",")
    cur_ff = ff or prev_ff
    cur_fsf = fsf or prev_fsf
    cur_flg = flg or prev_flg
    cur_cat = cat or prev_cat

    cur_psn = psn
    if not cur_psn:
        cur_psn = (cur_ff + "-" + cur_fsf).replace(" ", "")
    elif cur_psn == "a":
        cur_psn = cur_ff.replace(" ", "")

    cur_url = url
    if not cur_url:
        cur_url = "fs/" + cur_psn + ".otf"
    elif cur_url == "a":
        cur_url = "gf/" + cur_psn + ".otf"

    if is_allowed_font(cur_ff, cur_url):
        # 重新展开为完整字段，避免前一条记录被删后继承链断裂
        kept_entries.append(f"{cur_ff},{cur_fsf},{cur_psn},{cur_flg},{cur_cat},{cur_url}")
        kept_urls.add(os.path.normpath(os.path.join(FONTS_DIR, cur_url)))

    prev_ff, prev_fsf, prev_flg, prev_cat = cur_ff, cur_fsf, cur_flg, cur_cat

fnts_obj["list"] = kept_entries
new_fnts_js = match.group(1) + json.dumps(fnts_obj, separators=(",", ":")) + match.group(3)
new_content = content[: match.start()] + new_fnts_js + content[match.end() :]

with open(dbs_path, "w", encoding="utf-8") as f:
    f.write(new_content)

print(f"DBS 字体索引已精简：{len(raw_list)} -> {len(kept_entries)} 条")
return kept_urls
def clean_font_files(kept_urls: set[str]) -> None:
removed = 0
freed = 0
for path in glob.glob(os.path.join(FONTS_DIR, "**/*"), recursive=True):
if not os.path.isfile(path) or not FONT_EXT_RE.search(path):
continue
norm_p = os.path.normpath(path)
if norm_p not in kept_urls:
freed += os.path.getsize(path)
os.remove(path)
removed += 1
for root_dir, dirs, _ in os.walk(FONTS_DIR, topdown=False):
    for d in dirs:
        dp = os.path.join(root_dir, d)
        if not os.listdir(dp):
            os.rmdir(dp)

print(f"已删除多余字体文件 {removed} 个，释放空间 {freed / (1024 * 1024):.2f} MB")
if name == "main":
allowed_paths = filter_dbs_and_collect_urls()
clean_font_files(allowed_paths)
