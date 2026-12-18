# 语雀复制助手（Chrome 扩展）

在语雀知识库中选中文字后，自动在鼠标旁弹出「复制」按钮，点击即可复制到剪贴板，绕过语雀的「管理员已开启禁止复制功能」提示。

> 定位：个人阅读摘录辅助工具。请在你有合法阅读/引用权限的内容上使用，不要用于绕过付费、保密、DRM 或版权限制。

## 工作原理

- 语雀正文是普通 DOM 文本，所以你能选中它，`window.getSelection()` 也能拿到文字。
- 语雀的「禁止复制」是通过监听浏览器 `copy` 事件并 `preventDefault()` 实现的。
- 本工具**不触发 `copy` 事件**，而是直接调用 `navigator.clipboard.writeText()` 写入剪贴板，因此不会命中语雀的拦截。

## 目录结构

```
extension/
├── manifest.json   # MV3 清单，声明权限与注入规则
├── content.js      # 注入到语雀页面的脚本
└── README.md
```

## 安装步骤

1. 打开 Chrome，地址栏输入 `chrome://extensions`。
2. 打开右上角「开发者模式」开关。
3. 点击「加载已解压的扩展程序」。
4. 选择本目录：`web-copy-assistant/extension`。
5. 打开任意语雀知识库文档，选中一段文字即可看到「复制」按钮。

## 使用说明

- 选中文字后，按钮出现在鼠标附近，显示字数。
- 点击「复制」→ 状态变为「已复制」，1.2 秒后自动消失。
- 点击「×」、按 `Esc`、点击空白处、或滚动页面，按钮都会隐藏。
- 在输入框 / 文本域内选中文字不会触发（避免干扰正常编辑）。

## 权限说明

- `clipboardWrite`：写入剪贴板。
- `host_permissions: *://*.yuque.com/*`：只在语雀域名下注入脚本，未申请全站权限。

## 已知边界

- 若知识库正文在跨域 iframe 中，主页面脚本可能拿不到选中文字，需要额外配置 `all_frames`。
- 若内容被渲染成图片 / Canvas，`window.getSelection()` 无法取到文字，需要换 OCR 等方案。
- `document.execCommand('copy')` 仅作为 `navigator.clipboard` 不可用时的兜底，在语雀上可能仍被拦截。
