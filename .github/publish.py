"""遍历 themes/ 生成 index.json，并把主题包发布为不可变附件、统计同一主题所有版本的下载量。

python publish.py --check   本地离线校验所有目录，并对比现有索引，不改文件
python publish.py           生成索引并发布附件，需要 gh，不提交
python publish.py --push    仅供 Actions 使用：每次都从最新 main 生成并推送

包来自投稿人：只在内存里读取需要的 JSON，不解压到磁盘，不执行任何内容。
"""
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

INDEX, THEMES, TAG = Path("index.json"), Path("themes"), "themes"
HISTORY = Path("downloads.json")   # 每天第一次统计时的累计下载量，用来算近 7 天
ACTIONS = os.environ.get("GITHUB_ACTIONS") == "true"
MB = 1024 * 1024
MAX_PACKAGE, MAX_TOTAL, MAX_ENTRIES, MAX_ASSET = 20 * MB, 64 * MB, 512, 4 * MB
MAX_MANIFEST, MAX_LAYOUT, MAX_META = MB, 256 * 1024, 256 * 1024
MAX_ENTRY, MAX_INDEX = 8 * 1024, MB   # 客户端最多下载 1 MB 索引，单个主题不能用超长文字撑爆它
FORMS = ("phonePortrait", "phoneLandscape", "phoneLandscapeReverse", "tabletPortrait", "tabletLandscape")
ONLINE = ("releaseSha256", "downloads", "weeklyDownloads")
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
VERSION = re.compile(r"[0-9]{1,4}(?:\.[0-9]{1,4}){2}")
LAYOUT = re.compile(r"layouts/[A-Za-z0-9][A-Za-z0-9._-]*\.json")
ATTEMPTS = 5


class Invalid(Exception):
    """主题不合格。说明只写固定文字，不带包里的内容。"""


def need(ok, reason):
    if not ok:
        raise Invalid(reason)


def warn(name, reason):
    """目录名也来自投稿人，去掉换行等字符并转义，防止伪造工作流命令。"""
    text = "".join(c if c.isprintable() else "?" for c in f"{name[:80]}：{reason}")
    print("::warning::" + text.replace("%", "%25") if ACTIONS else "警告：" + text, flush=True)


# ---- 读取单个主题 ----

def load_json(data, label):
    def unique(pairs):
        value = dict(pairs)
        need(len(value) == len(pairs), f"{label} 有重复字段")
        return value

    def constant(_):
        raise ValueError
    try:
        value = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=constant)
    except (ValueError, RecursionError):
        raise Invalid(f"{label} 不是有效的 JSON") from None
    need(isinstance(value, dict), f"{label} 顶层不是对象")
    return value


def read_file(path, limit):
    need(path.is_file() and not path.is_symlink(), f"缺少 {path.name}")
    need(path.stat().st_size <= limit, f"{path.name} 过大")
    return path.read_bytes()


def digest_of(key):
    """仓库里现有包的哈希；没有、过大或是链接时返回 None。"""
    try:
        return hashlib.sha256(read_file(THEMES / key / "package.mscs", MAX_PACKAGE)).hexdigest()
    except (Invalid, OSError):
        return None


def read_package(data):
    """返回 (清单, 支持的形态)。只取清单和它引用的布局。"""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except Exception:
        raise Invalid("主题包不是有效的 ZIP") from None
    rows = archive.infolist()
    need(len(rows) <= MAX_ENTRIES, "主题包条目过多")
    need(len({row.filename.lower() for row in rows}) == len(rows), "主题包有重复条目")
    need(all(row.file_size <= MAX_ASSET for row in rows), "主题包有条目过大")
    need(sum(row.file_size for row in rows) <= MAX_TOTAL, "主题包解压后过大")
    entries = {row.filename: row for row in rows}

    def read(name, label, limit):
        row = entries.get(name)
        need(row is not None, f"{label} 不存在")
        need(row.file_size <= limit, f"{label} 过大")
        need(not row.flag_bits & 1 and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED), f"{label} 的压缩方式不支持")
        try:
            with archive.open(row) as stream:
                body = stream.read(limit + 1)
        except Exception:
            raise Invalid(f"{label} 已损坏") from None
        need(len(body) == row.file_size, f"{label} 大小不符")
        return load_json(body, label)

    manifest = read("manifest.json", "manifest.json", MAX_MANIFEST)
    layouts = manifest.get("layouts")
    need(isinstance(layouts, dict), "清单缺少 layouts")
    forms = [form for form in FORMS if layouts.get(form) is not None]
    need(forms, "清单没有支持的布局形态")
    for form in forms:
        layout = layouts[form]
        if isinstance(layout, str):   # 布局也可以写成 layouts/*.json
            need(LAYOUT.fullmatch(layout), f"{form} 的布局路径不对")
            read(layout, f"{form} 的布局文件", MAX_LAYOUT)
        else:
            need(isinstance(layout, dict), f"{form} 的布局格式不对")
    return manifest, forms


def number(version):
    return tuple(int(part) for part in version.split("."))


def min_app_version(declared, schema):
    """取 theme.json 声明与清单格式下限中较高的一个。"""
    need(type(schema) in (int, float) and schema == schema // 1 and schema >= 0, "清单 schemaVersion 不对")
    return max(declared, "0.4.3" if schema <= 2 else "0.5.0", key=number)


def pages(manifest):
    """主题包含的页面。MSCS V3 主页的包格式还没定，定下后只改这里。"""
    return ["player"]


def read_theme(key):
    """由目录生成索引条目，不含更新日期、附件和下载量。"""
    need(SAFE_ID.fullmatch(key), "目录名不是合法的主题 id")
    folder = THEMES / key
    need(not folder.is_symlink(), "主题目录不能是链接")
    meta = load_json(read_file(folder / "theme.json", MAX_META), "theme.json")
    need(set(meta) == {"github", "githubId", "minAppVersion"}, "theme.json 必须恰好包含 github、githubId、minAppVersion")
    need(isinstance(meta["github"], str) and LOGIN.fullmatch(meta["github"]), "theme.json 的 github 不对")
    need(type(meta["githubId"]) is int and meta["githubId"] > 0, "theme.json 的 githubId 不对")
    need(isinstance(meta["minAppVersion"], str) and VERSION.fullmatch(meta["minAppVersion"]), "theme.json 的 minAppVersion 不对")

    path = folder / "package.mscs"
    data = read_file(path, MAX_PACKAGE)
    manifest, forms = read_package(data)
    need(manifest.get("format") == "musicone-player", "清单 format 不对")
    need(manifest.get("id") == key, "清单 id 与目录名不一致")
    text = {}
    for field, default in (("name", ""), ("author", ""), ("description", ""), ("version", "1")):
        value = manifest.get(field)
        need(value is None or isinstance(value, str), f"清单 {field} 不是文字")
        text[field] = default if value is None else value
    need(text["name"].strip(), "清单没有名称")
    entry = {
        "id": key, "type": "player", "name": text["name"], "author": text["author"], "github": meta["github"],
        "description": text["description"], "version": text["version"], "forms": forms, "pages": pages(manifest),
        "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "url": path.as_posix(),
        "minAppVersion": min_app_version(meta["minAppVersion"], manifest.get("schemaVersion", 1)),
    }
    try:
        size = len(json.dumps(entry, ensure_ascii=False).encode("utf-8"))
    except UnicodeEncodeError:
        raise Invalid("清单含有无效字符") from None
    need(size <= MAX_ENTRY, "清单里的名称、简介等文字过长")
    return entry


# ---- 生成索引 ----

def beijing_today():
    return datetime.now(timezone(timedelta(hours=8))).date()


def generate(index):
    """返回 (条目列表, 坏目录数)。原有主题保持顺序，新主题排在末尾，目录已删除的不再出现。

    坏目录原来就在索引里时先保留原条目，能否继续发布由 update 按附件决定。
    """
    ids = load_json(read_file(Path("secondary.json"), MAX_META), "secondary.json").get("ids")
    need(isinstance(ids, list) and all(isinstance(key, str) and SAFE_ID.fullmatch(key) for key in ids),
         "secondary.json 的 ids 必须是主题 id 数组")
    secondary = set(ids)
    old = {theme["id"]: theme for theme in index["themes"]}
    found = sorted(path.name for path in THEMES.iterdir() if path.is_dir())
    today = beijing_today().isoformat()
    themes, taken, broken = [], set(), 0
    for key in [*(k for k in old if k in found), *(k for k in found if k not in old)]:
        before = old.get(key, {})
        try:
            need(key.lower() not in taken, "id 与另一个主题只差大小写")
            entry = read_theme(key)
        except Exception as error:   # 一个坏包不能影响其他主题
            broken += 1
            reason = str(error) if isinstance(error, Invalid) else f"读取失败（{type(error).__name__}）"
            warn(key, reason + ("" if before else "，已跳过"))
            if not before:
                continue
            entry = {**before, "pages": before.get("pages", ["player"])}
        else:
            same = before.get("sha256") == entry["sha256"]
            entry["updatedAt"] = before.get("updatedAt", today) if same else today
            entry.update({name: before[name] for name in ONLINE if name in before})
        # 回退到旧条目时也以当前名单为准。
        entry.pop("secondary", None)
        if key in secondary:
            entry["secondary"] = True
        taken.add(key.lower())
        themes.append(entry)
    return themes, broken


def load_index():
    return json.loads(INDEX.read_text(encoding="utf8"))


def check():
    index = load_index()
    themes, broken = generate(index)

    def offline(rows):
        return {row["id"]: {k: v for k, v in row.items() if k not in ONLINE} for row in rows}
    old, new = offline(index["themes"]), offline(themes)
    changes = [f"{key}：{'、'.join(k for k in {**old.get(key, {}), **new.get(key, {})} if old.get(key, {}).get(k) != new.get(key, {}).get(k))}"
               for key in {**old, **new} if old.get(key) != new.get(key)]
    if not changes and list(old) != list(new):
        changes.append("顺序不同")
    for change in changes:
        print("与 index.json 不一致：" + change)
    print(f"共 {len(themes)} 个主题，{broken} 个目录有问题，{len(changes)} 处与索引不一致")
    if changes:
        print("索引由 Actions 在合并后生成，新增或更新主题时不一致是正常的")
    return 1 if broken or changes else 0


# ---- 附件与下载量 ----

def gh(*args):
    return subprocess.check_output(["gh", *args], text=True, encoding="utf8")


def assets(release):
    listing = gh("api", "--paginate", "--slurp",
                 f"repos/{{owner}}/{{repo}}/releases/{release}/assets?per_page=100")
    return {item["name"]: item for page in json.loads(listing) for item in page}


def asset_name(theme):
    return f"{theme['id']}--{theme['sha256']}.mscs"


def upload(themes, current):
    """补传缺少的附件，已传好的附件从不覆盖。单个失败不影响其他主题。"""
    with tempfile.TemporaryDirectory() as folder:
        for theme in themes:
            name = asset_name(theme)
            try:
                file = shutil.copyfile(THEMES / theme["id"] / "package.mscs", Path(folder) / name)
                # 上次传到一半的附件没有内容，只有这种情况才重传。
                gh("release", "upload", TAG, str(file), *(["--clobber"] if name in current else []))
            except (OSError, subprocess.CalledProcessError):
                warn(theme["id"], "附件上传失败，下一轮重试")


def weekly_baseline(totals):
    """记下今天第一次统计的累计量，返回 7 天窗口（含今天）开始时的累计量。

    历史不足 7 天就从最早的一天算起；文件丢失或损坏时从今天重新积累，只会少算，不会把累计当成本周。
    """
    today = beijing_today()
    try:
        days = {day: dict(counts) for day, counts in json.loads(HISTORY.read_text(encoding="utf8"))["days"].items()
                if datetime.strptime(day, "%Y-%m-%d")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        warn(HISTORY.name, "读不出下载历史，从今天重新积累")
        days = {}
    days.setdefault(today.isoformat(), totals)
    start = (today - timedelta(days=6)).isoformat()
    base = max((day for day in days if day <= start), default=min(days))
    days = {day: days[day] for day in sorted(days) if day >= base}
    HISTORY.write_text(json.dumps({"days": days}, ensure_ascii=False, indent=1) + "\n", encoding="utf8", newline="\n")
    return days[base]


def update():
    """生成索引、发布附件并统计下载量，写回 index.json。"""
    index = load_index()
    themes, _ = generate(index)
    if index["themes"] and not themes:
        raise SystemExit("没有任何可用主题，保留原索引")
    tags = json.loads(gh("release", "list", "--json", "tagName", "--limit", "100"))
    if not any(row["tagName"] == TAG for row in tags):
        gh("release", "create", TAG, "--title", "MusicOne 主题包",
           "--notes", "由主题市场自动发布，文件名包含主题标识及 SHA-256。")
    release = gh("api", "repos/{owner}/{repo}/releases/tags/themes", "--jq", ".id").strip()
    current = assets(release)
    intact = {theme["id"] for theme in themes if digest_of(theme["id"]) == theme["sha256"]}
    missing = [theme for theme in themes if theme["id"] in intact
               and current.get(asset_name(theme), {}).get("state") != "uploaded"]
    if missing:
        upload(missing, current)
        current = assets(release)

    totals = {}
    for name, asset in current.items():
        key, _, suffix = name.rpartition("--")
        if asset["state"] == "uploaded" and re.fullmatch(r"[0-9a-f]{64}\.mscs", suffix):
            totals[key] = totals.get(key, 0) + asset["download_count"]
    baseline = weekly_baseline(totals)
    published = []
    for theme in themes:
        key, asset = theme["id"], current.get(asset_name(theme), {})
        verified = asset.get("state") == "uploaded" and asset.get("digest") == "sha256:" + theme["sha256"]
        if not verified and key not in intact:
            # 仓库里的包已换成坏包，旧附件也没有，留着只会下载失败。
            warn(key, "旧版没有可用附件，已从索引移除，修好后会重新出现")
            continue
        if not verified:
            warn(key, "附件校验失败，暂时只能从仓库直接下载")
        elif key not in intact:
            warn(key, "继续提供旧版附件")
        theme.pop("releaseSha256", None)
        downloads = totals.get(key, theme.pop("downloads", None))
        theme.pop("downloads", None)
        theme.pop("weeklyDownloads", None)
        if verified:
            theme["releaseSha256"] = theme["sha256"]
        if downloads is not None:
            theme["downloads"] = downloads
            theme["weeklyDownloads"] = max(0, downloads - baseline.get(key, 0))
        published.append(theme)
    text = json.dumps({**index, "themes": published}, ensure_ascii=False, indent=2) + "\n"
    if len(text.encode("utf8")) > MAX_INDEX:
        raise SystemExit("索引超过客户端的 1 MB 上限，保留原索引")
    INDEX.write_text(text, encoding="utf8", newline="\n")


# ---- 提交 ----

def git(*args, check=True):
    return subprocess.run(["git", *args], check=check).returncode


def push():
    """main 在生成期间前进时推送会被拒绝，改为从最新 main 重新生成，不合并也不强推。"""
    if not ACTIONS:
        raise SystemExit("--push 会丢弃工作区改动，只能在 Actions 里运行")
    for attempt in range(ATTEMPTS):
        if attempt:
            print(f"推送被拒绝，从最新 main 重新生成（第 {attempt + 1} 次）", flush=True)
            time.sleep(attempt * 3)
        git("fetch", "--depth=1", "origin", "main")
        git("reset", "--hard", "FETCH_HEAD")
        update()
        if git("diff", "--quiet", "--", str(INDEX), str(HISTORY), check=False) == 0:
            print("索引没有变化")
            return
        git("add", "--", str(INDEX), str(HISTORY))
        git("-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "commit", "-m", "同步主题索引与下载量", "--", str(INDEX), str(HISTORY))
        if git("push", "origin", "HEAD:refs/heads/main", check=False) == 0:
            return
    raise SystemExit(f"连续 {ATTEMPTS} 次推送失败")


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check())
    push() if "--push" in sys.argv else update()
