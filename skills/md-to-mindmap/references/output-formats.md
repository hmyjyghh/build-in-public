# 输出格式与 Xmind 兼容性（Level 3: Resources）

| 格式 | 扩展名 | Xmind 打开方式 | 结构要点 |
|------|--------|----------------|----------|
| XMind 原生 | `.xmind` | 直接双击打开 | zip 包，内含 `content.json`(XMind Zen)、`metadata.json`、`manifest.json` |
| FreeMind | `.mm` | 文件→导入→FreeMind | XML `<map><node TEXT=...><node .../></node></map>` |
| OPML 大纲 | `.opml` | 文件→导入→OPML（或多数脑图工具） | XML `<opml><body><outline text=...>...` |

## `.xmind`（XMind Zen / 2020+）content.json 骨架
```json
[ { "id": "s1", "class": "sheet", "title": "Sheet 1",
    "rootTopic": { "id": "r", "title": "根",
        "children": { "attached": [ { "id": "c1", "title": "子", "children": {"attached":[]} } ] } } } ]
```
- `metadata.json`: `{"creator":{"name":"md-to-mindmap","version":"1.0"}}`
- `manifest.json`: `{"file-entries":{"content.json":{},"metadata.json":{}}}`

## 兼容性结论
- **最稳**：`.mm`——几乎所有 Xmind 版本都能"导入 FreeMind"打开，作为兜底。
- **首选**：`.xmind`——新版 Xmind 直接打开、无需导入。
- 默认三格式同时导出，任一打不开时用另两种。
