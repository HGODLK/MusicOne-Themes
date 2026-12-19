# MusicOne-Themes

MusicOne 播放页与主页主题包（`.mscs`）公开仓库。

## 目录结构

```text
MusicOne-Themes/
├─ index.json          # 主题市场总索引
└─ themes/
   └─ <theme-id>/
      ├─ package.mscs  # 主题包，单文件上限 20 MB
      └─ preview.webp  # 预览图（建议 ≤ 500 KB）
```

## 基本约定

- 仅存放播放页（`player`）与未来主页（`home`）的 `.mscs` 主题包及预览图。
- 单个 `.mscs` 文件大小不超过 **20 MB**。
- 与 `MusicOne` 主代码及公开镜像仓库完全隔离。
