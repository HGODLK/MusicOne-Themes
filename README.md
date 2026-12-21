# MusicOne-Themes

MusicOne 播放页与主页主题包（`.mscs`）公开仓库。

## 目录结构

```text
MusicOne-Themes/
├─ index.json          # 主题市场总索引
└─ themes/
   └─ <theme-id>/
      ├─ package.mscs           # 主题包，单文件上限 20 MB
      └─ preview-<form>.webp    # 各形态预览图（可选，建议 ≤ 500 KB）
```

## 基本约定

- 仅存放播放页（`player`）与未来主页（`home`）的 `.mscs` 主题包及预览图。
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
| `forms` | 支持的形态：`phonePortrait`、`phoneLandscape`、`phoneLandscapeReverse`、`tabletPortrait`、`tabletLandscape` |
| `size` / `sha256` | 包大小与校验值，sha256 变化即视为有更新 |
| `url` | 包的相对路径 |
| `previews` | 形态 → 预览图相对路径 |
| `minAppVersion` / `updatedAt` | 最低应用版本与更新日期 |
