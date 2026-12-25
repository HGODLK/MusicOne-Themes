"""按主题 ID 和包哈希发布不可变附件，统计同一主题的所有版本。"""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

INDEX = Path("index.json")
TAG = "themes"


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True, encoding="utf8")


def assets(release):
    pages = gh("api", "--paginate", "--slurp",
               f"repos/{{owner}}/{{repo}}/releases/{release}/assets?per_page=100")
    return {item["name"]: item for page in json.loads(pages) for item in page}


def packages(index):
    files = {}
    for theme in index["themes"]:
        key = theme["id"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", key) or key in files:
            raise ValueError(key)
        path = Path("themes") / key / "package.mscs"
        if (path.as_posix() != theme["url"] or path.resolve() != path.absolute()
                or path.stat().st_size > 20 * 1024 * 1024):
            raise ValueError(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != theme["sha256"]:
            raise ValueError(f"{key} 的校验值不匹配")
        files[key] = (path, f"{key}--{digest}.mscs")
    return files


def main():
    index = json.loads(INDEX.read_text(encoding="utf8"))
    files = packages(index)
    if "--check" in sys.argv:
        print(f"已校验 {len(files)} 个主题")
        return
    tags = json.loads(gh("release", "list", "--json", "tagName", "--limit", "100"))
    if not any(row["tagName"] == TAG for row in tags):
        gh("release", "create", TAG, "--title", "MusicOne 主题包",
           "--notes", "由主题市场自动发布，文件名包含主题标识及 SHA-256。")
    release = gh("api", "repos/{owner}/{repo}/releases/tags/themes", "--jq", ".id").strip()
    current = assets(release)
    with tempfile.TemporaryDirectory() as folder:
        missing = [str(shutil.copyfile(path, Path(folder) / name))
                   for path, name in files.values() if name not in current]
        if missing:
            gh("release", "upload", TAG, *missing)
            current = assets(release)
    totals = {}
    for name, asset in current.items():
        key, _, suffix = name.rpartition("--")
        if asset["state"] == "uploaded" and re.fullmatch(r"[0-9a-f]{64}\.mscs", suffix):
            totals[key] = totals.get(key, 0) + asset["download_count"]
    for theme in index["themes"]:
        key = theme["id"]
        asset = current[files[key][1]]
        if asset["state"] != "uploaded" or asset["digest"] != "sha256:" + theme["sha256"]:
            raise ValueError(f"{key} 的附件校验失败")
        theme["releaseSha256"] = theme["sha256"]
        theme["downloads"] = totals[key]
    INDEX.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
