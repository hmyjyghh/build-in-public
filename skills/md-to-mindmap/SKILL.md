---
name: md-to-mindmap
description: >-
  将任意 Markdown 文案、大纲文本、代码结构（如调用树、缩进式树、箭头流程）
  自动解析为节点树，并导出可直接用 Xmind 打开的思维导图文件
  （XMind 原生 .xmind、FreeMind .mm、通用 .opml，三选一/全导出）。
  当用户提供一段结构化文本并要求"转成思维导图/脑图/Xmind/可导入 XMind 的图"时使用。
metadata:
  version: 1.0.0
  progressive-disclosure: three-level
  trigger: user supplies md/outline/code-text AND wants a mind map
---

# Markdown / 任意结构 → 思维导图（Xmind）

> 本技能遵循 Claude Agent Skills 三层渐进式披露架构。
> **Level 1（本文件顶部 frontmatter）常驻，仅约 80 token，供路由匹配。**
> **Level 2（本节以下正文）在被触发时才加载，负责流程编排，<5000 token。**
> **Level 3（references/ 与 scripts/）按需读取/执行，承载深度规范与可运行代码，几乎无上限。**

## 何时使用（When to use）
- 输入是一段 Markdown（`#`/`##`/`###` 标题层级）文本；
- 输入是缩进式大纲 / 代码结构 / 箭头调用树（如 `A → B → C`、`root ├─ child`）；
- 用户要求"转成思维导图 / 脑图 / Xmind 可打开的文件"。

> 若用户只要"看个结构图、不用文件"，可直接渲染 ASCII 树作答，无需调用 Level 3 脚本。

## 工作流（Workflow，Level 2 编排）
1. **判定输入类型**：Markdown 标题层级？缩进大纲？箭头/制表符调用树？——三类的解析规则见 `references/tree-schema.md`（Level 3）。
2. **构建节点树**：把输入解析为一个统一的中间树 `{title, children[], note}`；规则、字段、边界见 `references/tree-schema.md`（Level 3）。
3. **选择输出格式**：Xmind 打开兼容性矩阵、各格式规范见 `references/output-formats.md`（Level 3）。默认三格式全导出。
4. **执行转换**：调用 `scripts/md_to_mindmap.py`（Level 3 可运行代码）：
   `python3 scripts/md_to_mindmap.py --input <文本> --outdir <目录> [--root-title <根节点名>]`
   该脚本零 LLM、命中即产出 `.xmind` / `.mm` / `.opml`。
5. **校验交付**：脚本结束打印每个产物路径与节点数；确认 `.xmind` 能被 Xmind 打开（导入 `.mm` 亦可）。

## 快速上手（Quick start）
```bash
python3 scripts/md_to_mindmap.py \
    --input ./文档.md \
    --outdir ./out \
    --root-title 项目开发规范文档
```
产物：`out/文档.xmind`（Xmind 原生，直接双击打开）、`out/文档.mm`（FreeMind，Xmind 导入）、`out/文档.opml`（通用大纲）。

## Level 3 资源索引（loaded as needed）
| 资源 | 路径 | 何时读取 |
|------|------|----------|
| 节点树解析规范 | `references/tree-schema.md` | 步骤 1–2，需要解析规则/字段时 |
| 输出格式与兼容性 | `references/output-formats.md` | 步骤 3，需要格式细节时 |
| 转换执行代码 | `scripts/md_to_mindmap.py` | 步骤 4，实际运行 |
