# MusicOne-Themes

MusicOne 播放页与主页主题包（`.mscs`）公开仓库。

## 目录结构

```text
MusicOne-Themes/
├─ index.json          # 主题市场总索引
└─ themes/
   └─ <theme-id>/
      └─ package.mscs           # 主题包，单文件上限 20 MB
```

## 基本约定

- 仅存放播放页（`player`）与未来主页（`home`）的 `.mscs` 主题包。
- 单个 `.mscs` 文件大小不超过 **20 MB**。
- 与 `MusicOne` 主代码及公开镜像仓库完全隔离。

## index.json

客户端只认索引里的字段，不自行拼接路径；不认识的字段一律忽略。

| 字段 | 说明 |
| --- | --- |
| `schemaVersion` | 索引格式版本 |
| `id` | 与包内清单 `id` 一致，用于判断是否已安装 |
| `type` | `player`（播放页），预留 `home` |
| `name` / `author` / `description` / `version` | 展示信息 |
| `github` | 作者的 GitHub 账号，用作头像与主页链接；模型作品填厂商官方账号 |
| `forms` | 支持的形态：`phonePortrait`、`phoneLandscape`、`phoneLandscapeReverse`、`tabletPortrait`、`tabletLandscape` |
| `size` / `sha256` | 包大小与校验值，sha256 变化即视为有更新 |
| `url` | 包的相对路径 |
| `minAppVersion` / `updatedAt` | 最低应用版本与更新日期 |
| `releaseSha256` | 与包哈希相同时，可下载 themes 发布页中的 `<id>--<sha256>.mscs` |
| `downloads` | 同一 ID 各版附件的累计下载次数，缺失表示尚未统计 |

合入 main 后自动发布并每小时刷新统计。保留旧附件以延续计数。试用和更新也会下载，代理缓存命中与原仓库直链不计入附件下载量。
