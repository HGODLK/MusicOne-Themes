# MusicOne-Themes

MusicOne 播放页与主页主题包（`.mscs`）公开仓库。

## 目录结构

```text
MusicOne-Themes/
├─ index.json              # 主题市场总索引，由 Actions 生成，不要手改
├─ downloads.json          # 近几天的累计下载量，由 Actions 生成，不要手改
└─ themes/
   └─ <主题 id>/           # 和包内清单的 id 一致
      ├─ package.mscs      # 主题包，单文件上限 20 MB
      ├─ theme.json        # 作者账号和最低应用版本
      └─ OFL.txt 等        # 包内带字体等素材时附上许可文件
```

## 基本约定

- 仅存放播放页（`player`）与未来主页（`home`）的 `.mscs` 主题包。
- 单个 `.mscs` 文件大小不超过 **20 MB**。
- 与 `MusicOne` 主代码及公开镜像仓库完全隔离。

## 投稿

现在需要手动提 PR，以后可以直接在 App 里投稿。

1. Fork 本仓库。
2. 新增或修改**一个** `themes/<主题 id>/` 目录，放入 `package.mscs` 和 `theme.json`。目录名要和包内清单的 `id` 一致，只能用字母、数字、`.`、`_`、`-`，以字母或数字开头，最多 64 个字符。
3. 包里带了字体等素材，就把许可文件用 `.txt` 格式放在同一目录。
4. 不要改 `index.json` 和其他文件，然后提 PR。

`theme.json` 只写这三项：

```json
{
  "github": "octocat",
  "githubId": 583231,
  "minAppVersion": "0.4.3"
}
```

- `github`、`githubId`：提 PR 的那个账号。打开 `https://api.github.com/users/<你的用户名>`，`id` 后面的数字就是 `githubId`。
- `minAppVersion`：主题需要的最低应用版本，不确定就写 `0.4.3`。

投稿前要知道：

- 自动审核大约 10 分钟跑一轮，结果会写在 PR 评论里，通过后由维护者合并。
- PR 一打开就是公开的，关闭后也没法彻底删除，别放不想公开的内容。
- 合并后，你的账号会公开列为 MusicOne 贡献者。
- 请确认你有权分享主题里用到的图片、字体等素材。

## index.json

由 `themes/` 下的目录自动生成：新增目录就上架，删除目录就下架。某个主题有问题时只跳过它，并在 Actions 里给出警告。如果它之前已上架，会继续提供能正常下载的旧版。

客户端只认索引里的字段，不自行拼接路径；不认识的字段一律忽略。

| 字段 | 说明 |
| --- | --- |
| `schemaVersion` | 索引格式版本 |
| `secondary` | 可选。维护者将主题 id 加入仓库根目录 `secondary.json` 的 `ids` 数组后，索引生成器写入 `true`，新版客户端仅在「全部主题」末尾的「更多主题」中展示该作品。移出数组即可恢复。 |
| `id` | 与包内清单 `id` 一致，用于判断是否已安装 |
| `type` | `player`（播放页），预留 `home` |
| `name` / `author` / `description` / `version` | 展示信息 |
| `github` | 作者的 GitHub 账号，取自 `theme.json`，用作头像与主页链接；模型作品填厂商官方账号 |
| `forms` | 支持的形态：`phonePortrait`、`phoneLandscape`、`phoneLandscapeReverse`、`tabletPortrait`、`tabletLandscape` |
| `pages` | 主题包含的页面，目前都是 `["player"]` |
| `size` / `sha256` | 包大小与校验值，sha256 变化即视为有更新 |
| `url` | 包的相对路径 |
| `minAppVersion` | 最低应用版本，取 `theme.json` 与包格式要求中较高的一个 |
| `updatedAt` | 包内容最近一次变化的日期 |
| `releaseSha256` | 与包哈希相同时，可下载 themes 发布页中的 `<id>--<sha256>.mscs` |
| `downloads` | 同一 ID 各版附件的累计下载次数，缺失表示尚未统计 |
| `weeklyDownloads` | 近 7 天（北京时间，含今天）的下载次数，由 `downloads.json` 里每天的累计量算出 |

合入 main 后自动发布并每小时刷新统计。保留旧附件以延续计数。试用和更新也会下载，代理缓存命中与原仓库直链不计入附件下载量。

本地检查：`python .github/publish.py --check`，不联网，也不改文件。新增或更新主题后提示与索引不一致是正常的，合并后会自动更新。
