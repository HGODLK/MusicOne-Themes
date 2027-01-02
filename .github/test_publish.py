"""发布脚本的离线测试：python .github/test_publish.py。只用临时目录、假的 gh 和本地 git 仓库。"""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish


class FakeGh:
    """只实现脚本用到的几条命令，附件保存在内存里。"""

    def __init__(self):
        self.assets, self.fail, self.before_upload = {}, set(), None

    def add(self, name, count=0, state="uploaded", digest=None):
        self.assets[name] = {"name": name, "state": state, "download_count": count,
                             "digest": digest or "sha256:" + name.rpartition("--")[2][:64]}

    def __call__(self, *args):
        if args[:2] == ("release", "list"):
            return '[{"tagName": "themes"}]'
        if args[:2] == ("release", "upload"):
            path = Path(args[3])
            if path.name in self.fail or (path.name in self.assets and "--clobber" not in args):
                raise subprocess.CalledProcessError(1, "gh")
            self.add(path.name, digest="sha256:" + hashlib.sha256(path.read_bytes()).hexdigest())
            return ""
        if args[0] == "api" and args[-1] == ".id":
            return "1\n"
        if args[0] == "api":
            return json.dumps([list(self.assets.values())])
        raise AssertionError(args)


def package(key, files=None, **change):
    manifest = {"format": "musicone-player", "schemaVersion": 1, "id": key, "name": key,
                "layouts": {"phonePortrait": {}}, **change}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        for name, body in (files or {}).items():
            archive.writestr(name, body)
    return out.getvalue()


def put(key, data=None, meta=None, root="."):
    folder = Path(root) / "themes" / key
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "package.mscs").write_bytes(package(key) if data is None else data)
    meta = {"github": "someone", "githubId": 1, "minAppVersion": "0.4.3"} if meta is None else meta
    (folder / "theme.json").write_text(json.dumps(meta), encoding="utf8")


class PublishTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)
        Path("secondary.json").write_text('{"ids":[]}', encoding="utf8")
        self.gh = FakeGh()
        for name, value in (("gh", self.gh), ("ACTIONS", True)):
            patch = mock.patch.object(publish, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for key in ("b", "a"):
            put(key)
        Path("index.json").write_text('{"schemaVersion": 1, "themes": []}', encoding="utf8")
        self.run_update()
        index = publish.load_index()
        index["themes"].reverse()   # 现有顺序是 b、a
        for theme in index["themes"]:
            theme["updatedAt"] = "2020-01-01"
        Path("index.json").write_text(json.dumps(index), encoding="utf8")
        self.old = {t["id"]: t["sha256"] for t in index["themes"]}

    def run_update(self, action=publish.update):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            action()
        self.log = out.getvalue()
        index = json.loads(Path("index.json").read_text(encoding="utf8"))
        self.assertEqual(1, index["schemaVersion"])
        return {t["id"]: t for t in index["themes"]}

    def test_secondary(self):
        path = Path("secondary.json")
        path.write_text('{"ids":["a"]}', encoding="utf8")
        themes = self.run_update()
        self.assertIs(themes["a"]["secondary"], True)
        self.assertNotIn("secondary", themes["b"])
        self.assertEqual(self.old["a"], themes["a"]["sha256"])
        self.assertEqual("2020-01-01", themes["a"]["updatedAt"])
        path.write_text('{"ids":[]}', encoding="utf8")
        self.assertNotIn("secondary", self.run_update()["a"])

    def test_add_update_remove(self):
        self.gh.assets[f"a--{self.old['a']}.mscs"]["download_count"] = 7
        put("0new", package("0new", {"layouts/x.json": "{}"}, schemaVersion=3, author="甲", version="2",
                            layouts={"tabletLandscape": {}, "phoneLandscapeReverse": "layouts/x.json", "phonePortrait": {}}))
        put("a", package("a", name="新版"), {"github": "someone", "githubId": 1, "minAppVersion": "0.10.0"})
        themes = self.run_update()
        self.assertEqual(["b", "a", "0new"], list(themes))
        self.assertEqual("2020-01-01", themes["b"]["updatedAt"])
        self.assertNotEqual("2020-01-01", themes["a"]["updatedAt"])
        self.assertEqual(7, themes["a"]["downloads"])   # 换包后延续旧附件的下载量
        self.assertEqual("0.10.0", themes["a"]["minAppVersion"])
        self.assertEqual("1", themes["a"]["version"])
        new = themes["0new"]
        self.assertEqual(["phonePortrait", "phoneLandscapeReverse", "tabletLandscape"], new["forms"])
        self.assertEqual(("0.5.0", "2", "甲", ["player"], 0),
                         (new["minAppVersion"], new["version"], new["author"], new["pages"], new["downloads"]))
        self.assertEqual(new["sha256"], new["releaseSha256"])
        self.assertEqual("", self.log)
        for file in Path("themes/b").iterdir():
            file.unlink()
        Path("themes/b").rmdir()
        self.assertEqual(["a", "0new"], list(self.run_update()))

    def test_weekly_downloads(self):
        def counts(a, b):
            for key, value in (("a", a), ("b", b)):
                self.gh.assets[f"{key}--{self.old[key]}.mscs"]["download_count"] = value
        day = publish.beijing_today()
        def ago(n):
            return (day - publish.timedelta(days=n)).isoformat()
        Path("downloads.json").write_text(json.dumps({"days": {ago(9): {"a": 1}, ago(7): {"a": 5}, ago(3): {"a": 8, "b": 2}}}))
        counts(20, 6)
        themes = self.run_update()
        # 第 6 天前没有记录时取更早的最近一天；那天还没有的主题从 0 算。
        self.assertEqual((15, 6), (themes["a"]["weeklyDownloads"], themes["b"]["weeklyDownloads"]))
        days = json.loads(Path("downloads.json").read_text(encoding="utf8"))["days"]
        self.assertEqual([ago(7), ago(3), ago(0)], list(days))
        counts(25, 6)
        self.assertEqual(20, self.run_update()["a"]["weeklyDownloads"])
        self.assertEqual(days, json.loads(Path("downloads.json").read_text(encoding="utf8"))["days"])   # 同一天只记第一次
        Path("downloads.json").write_text("{", encoding="utf8")
        self.assertEqual(0, self.run_update()["a"]["weeklyDownloads"])
        self.assertIn("从今天重新积累", self.log)

    def test_broken_themes_are_isolated(self):
        bad = {
            "zip": b"PK\3\4broken", "id": package("other"), "format": package("format", format="x"),
            "count": package("count", {f"f{i}": "" for i in range(600)}),
            "big": package("big", {"x.png": bytes(5 * publish.MB)}),
            "total": package("total", {f"{i}.png": bytes(4 * publish.MB) for i in range(17)}),
            "layout": package("layout", layouts={"phonePortrait": "layouts/none.json"}),
            "layoutbig": package("layoutbig", {"layouts/x.json": " " * 300000 + "{}"}, layouts={"phonePortrait": "layouts/x.json"}),
            "deep": package("deep", {"layouts/x.json": "[" * 200000}, layouts={"phonePortrait": "layouts/x.json"}),
            "long": package("long", description="长" * 9000), "surrogate": package("surrogate", name="\ud800"),
            "forms": package("forms", layouts={"home": {}}), "huge": bytes(publish.MAX_PACKAGE + 1),
            "schema": package("schema", schemaVersion=1e999), "A": package("A"),
        }
        if os.name == "nt":   # Windows 目录不分大小写
            del bad["A"]
        for key, data in bad.items():
            put(key, data)
        put("extra", meta={"github": "x", "githubId": 1, "minAppVersion": "0.4.3", "more": 1})
        put("bool", meta={"github": "x", "githubId": True, "minAppVersion": "0.4.3"})
        put("nometa")
        Path("themes/nometa/theme.json").unlink()
        put("good")
        self.assertEqual(["b", "a", "good"], list(self.run_update()))
        self.assertEqual(len(bad) + 3, self.log.count("::warning::"))
        self.assertEqual(len(bad) + 3, len(self.log.splitlines()))

    def test_warning_cannot_forge_commands(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            publish.warn("x\n::set-env name=A::b\r%0A::error::c", "坏")
        self.assertEqual(1, len(out.getvalue().splitlines()))
        self.assertIn("%250A", out.getvalue())

    def test_broken_update_keeps_old_only_while_downloadable(self):
        for key in ("a", "b"):
            put(key, b"broken")
        del self.gh.assets[f"b--{self.old['b']}.mscs"]
        self.gh.assets[f"a--{self.old['a']}.mscs"]["download_count"] = 3
        themes = self.run_update()
        self.assertEqual(["a"], list(themes))
        self.assertEqual((self.old["a"], self.old["a"], 3, "2020-01-01"),
                         tuple(themes["a"][k] for k in ("sha256", "releaseSha256", "downloads", "updatedAt")))
        # 包没变、只是 theme.json 坏了：原包仍可用，附件会补上。
        put("a")
        Path("themes/a/theme.json").write_text("{", encoding="utf8")
        del self.gh.assets[f"a--{self.old['a']}.mscs"]
        self.assertEqual(self.old["a"], self.run_update()["a"]["releaseSha256"])

    def test_upload_failure_falls_back_to_repository(self):
        put("c")
        name = f"c--{publish.digest_of('c')}.mscs"
        self.gh.fail.add(name)
        self.assertNotIn("releaseSha256", self.run_update()["c"])
        self.gh.fail.clear()
        self.gh.add(name, state="starter")   # 传到一半的附件下一轮重传
        self.assertIn("releaseSha256", self.run_update()["c"])

    def test_no_theme_left_keeps_index(self):
        before = Path("index.json").read_bytes()
        with mock.patch.object(publish, "THEMES", Path("empty")):
            Path("empty").mkdir()
            with self.assertRaises(SystemExit):
                publish.update()
        self.assertEqual(before, Path("index.json").read_bytes())

    def test_push_retries_from_latest_main(self):
        def git(*args, cwd="."):
            return subprocess.check_output(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                                           cwd=cwd, text=True, encoding="utf8", stderr=subprocess.STDOUT)
        git("init", "-q", "-b", "main")
        git("config", "core.autocrlf", "false")
        git("add", ".")
        git("commit", "-qm", "起点")
        git("init", "-q", "--bare", "-b", "main", "remote.git")
        git("remote", "add", "origin", Path("remote.git").absolute().as_uri())
        git("push", "-q", "origin", "main")
        git("clone", "-q", "remote.git", "other")
        update, rounds = publish.update, []

        def racing():   # 第一次生成期间恰好又合并了一个投稿
            update()
            rounds.append(1)
            if len(rounds) == 1:
                put("merged", root="other")
                git("add", ".", cwd="other")
                git("commit", "-qm", "投稿", cwd="other")
                git("push", "-q", "origin", "main", cwd="other")
        with mock.patch.object(publish, "update", racing), mock.patch.object(publish.time, "sleep"):
            themes = self.run_update(publish.push)
        self.assertEqual((2, ["b", "a", "merged"]), (len(rounds), list(themes)))
        git("fetch", "-q", "origin")
        self.assertEqual(3, len(git("log", "--format=%s", "main", cwd="remote.git").splitlines()))
        self.assertEqual("index.json", git("diff", "--name-only", "origin/main~1", "origin/main").strip())
        self.assertIn("merged", json.loads(git("show", "origin/main:index.json"))["themes"][2]["id"])
        # 没有变化时不产生提交；一直推不上去时报错，不强推。
        self.run_update(publish.push)
        self.assertEqual(3, len(git("log", "--format=%s", "main", cwd="remote.git").splitlines()))
        put("late", root="other")
        for args in (("pull", "-q"), ("add", "."), ("commit", "-qm", "投稿二"), ("push", "-q", "origin", "main")):
            git(*args, cwd="other")
        hook = Path("remote.git/hooks/pre-receive")
        hook.write_text("#!/bin/sh\nexit 1\n", newline="\n")
        hook.chmod(0o755)
        with mock.patch.object(publish.time, "sleep"), self.assertRaises(SystemExit):
            self.run_update(publish.push)


if __name__ == "__main__":
    unittest.main()
