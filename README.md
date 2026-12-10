# Build in Public

<div align="center">

## 「持续公开的作品和思考，<br>才能证明你现在能做什么。」

**这是我建这个仓库的理由，也是这个仓库唯一的评价标准。**

</div>

---

**这个仓库里有什么**

| # | 章节 | 你可以直接跳到 |
|:-:|------|----------------|
| 1 | 我为什么要建这个仓库 | 动机 |
| 2 | 创作灵感 | 技能是怎么来的 |
| 3 | 完整链路 | 一图看懂全流程 |
| 4 | 三步跑起来 | **想直接上手的看这里** |
| 5 | 实战示例 | 三个真实用法（含生成效果图） |
| 6 | 仓库结构 | 文件都放在哪 |

---

## 1. 我为什么要建这个仓库

动态可以晒结果，标签可以随便贴，但**一个人现在到底能做什么，只有公开的作品和思考能证明**。

所以这个仓库不做收藏、不做笔记备份，只做一件事：

> 把我日常工作里**真实遇到的问题**，和我**真实做出来的解法**，公开地放在这里。

它对我有三个作用：

| 作用 | 说明 |
|------|------|
| 对外是能力证明 | 别人不用听我介绍，直接翻仓库就知道我在做什么、做到什么程度 |
| 对内是压力机制 | 公开了就必须收尾，不能写一半就烂掉 |
| 对未来是复利 | 今天踩的坑、写的脚本，明天可以直接再用自己的 |

仓库里的东西不多，但**每一件都是我自己每天在用的**。

---

## 2. 创作灵感：这两个技能不是「想」出来的，是「用」出来的

现在仓库里有两个 Agent Skill，它们都来自我的真实工作流，而不是为了凑项目：

- **我每天都在刷视频号**，看到有用的内容想留档、想改写成自己的东西。用 `res-downloader` 把视频导出成 `mp4` 之后，问题来了：**视频里的话怎么变成文字？** 手敲一遍太蠢，于是有了 `mp4-subtitle-extractor`。
- **我每天都在写 Markdown 文档**，写完想给人讲清楚结构，但一页页翻文字没人看得懂。**文档怎么变成一张能直接打开的思维导图？** 于是有了 `md-to-mindmap`。

一句话总结我的选题标准：

> **不做「看起来很酷」的技能，只做「我今天就要用第二次」的技能。**

---

## 3. 完整链路：从刷到视频，到拿到字幕 / 脑图

```
① 刷到视频号视频
        ↓
② res-downloader 导出 mp4        （拿到本地视频文件）
        ↓
③ 技能拷到 .claude/skills 目录    （一次性配置，装好长期生效）
        ↓
④ 在 CLI 里输入 /技能名 + 一句话   （Agent 自动读技能、跑脚本、出结果）
        ↓
   字幕 .srt   /   思维导图 .xmind
```

第 ④ 步是关键：**技能不是拿来读的，是拿来调用的。** 在 CLI 里用 `/skill-name` 的形式直接触发，剩下的流程由 Agent 自己按 `SKILL.md` 执行。

---

## 4. 三步跑起来（Windows / PowerShell）

开始前先确认环境，两条命令各跑一下，有版本号输出就没问题：

```powershell
python --version    # 两个技能都靠 Python 脚本执行，没装先去 python.org 装一个
git --version       # 用来 clone 本仓库
```

### 第 1 步：装 res-downloader（把视频号变成 mp4）

- 下载地址：<https://github.com/putyy/res-downloader/releases>
- 选自己系统的安装包，装好后按它的说明抓到视频，**导出为 `.mp4` 格式**，记下这个文件的本地路径（后面要用）。

### 第 2 步：把技能放进 Claude 技能目录

本仓库的 `skills/` 目录就是可以直接拷贝的源。把技能文件夹整个拷到：

```
C:\Users\{你的用户名}\.claude\skills\
```

PowerShell 里可以这样（`$env:USERPROFILE` 会自动等于 `C:\Users\{你的用户名}`，不用手敲用户名）：

```powershell
# 克隆本仓库
git clone https://github.com/hmyjyghh/build-in-public.git
cd build-in-public

# 技能目录不存在就先建一个（已存在不报错）
New-Item -ItemType Directory -Force -Path "$env:USERPROFILE\.claude\skills" | Out-Null

# 把两个技能拷进 skills 目录（在仓库根目录执行）
Copy-Item -Recurse -Force .\skills\* "$env:USERPROFILE\.claude\skills\"

# 确认拷成功了：能看到下面两个名字就说明装好了
Get-ChildItem "$env:USERPROFILE\.claude\skills" | Select-Object Name
```

拷完应该是这样：

```
C:\Users\{你的用户名}\.claude\skills\
├── md-to-mindmap\
│   ├── SKILL.md
│   ├── references\
│   └── scripts\
└── mp4-subtitle-extractor\
    ├── SKILL.md
    └── scripts\
```

> **我用的是 opencode**，在 Agent 对话里直接用 `/技能名` 触发。
> 用 **Claude Code** 或 **OpenClaw** 是同一个思路：这些工具都遵循同一套 Agent Skills 规范（`SKILL.md` + 附属 `scripts/`、`references/`），只是各自的技能目录名不同。找不到技能时，按你所用工具的文档确认一下目录位置即可。

### 第 3 步：在 CLI 里调用

在 Agent 对话框里输入 `/`，能看到已安装的技能名，选中它，然后用自然语言把需求说清楚就行。

---

## 5. 实战示例

### 示例一：Markdown 文案 → Xmind 思维导图

**技能：`md-to-mindmap`**
**解决的问题：** 写完一份文档，想让人一眼看懂结构，而不是从头读到尾。

在 CLI 里这样输入：

```
/md-to-mindmap 将该 md 文案转为 xmind 思维导图形式

# 项目开发规范文档
## 一、代码规范
### 命名约定
### 目录结构
## 二、协作流程
### 分支策略
### 提交与评审
## 三、发布与回滚
### 灰度发布
### 回滚预案
```

> 说明：实际输入时，长文本前面 CLI 通常会显示成 `[Pasted ~10 lines]` 这样的占位符——**它不是你打出来的字，是工具把你粘贴的多行内容折叠起来显示的提示**，意思是「这里贴了约 10 行文本」。你只管正常粘贴，Agent 拿到的是完整内容。

**Agent 会做的事：**
1. 判断输入类型（Markdown 标题层级 / 缩进大纲 / 箭头调用树都能吃）；
2. 解析成一棵统一的节点树；
3. 调用脚本 `scripts/md_to_mindmap.py` 转换，**这一步不消耗模型 token，命中即产出**；
4. 输出文件并告诉你每个产物的路径和节点数。

**你会得到：**

| 产物 | 用途 |
|------|------|
| `xxx.xmind` | Xmind 原生格式，**双击直接打开** |
| `xxx.mm` | FreeMind 格式，Xmind 也能导入 |
| `xxx.opml` | 通用大纲格式，可导入各类笔记 / 大纲工具 |

**适合的场景：** 需求文档转脑图、会议纪要转结构图、把一段代码调用树画成图、写周报月报前先搭骨架。

---

### 示例二：一段技术结论 → 思维导图（真实案例，含效果图）

**技能：`md-to-mindmap`**
**解决的问题：** 从 Agent 里拿到一段带编号、带术语的长结论，直接贴进文档没人看得完；转成脑图就能一眼讲清楚。

这个例子是我实际在查 Google **ADK（Agent Development Kit）** 时留下的结论——`transfer_to_agent` 到底是不是框架内置工具。原文 20 多行，我直接丢给技能：

```
/md-to-mindmap 将该 md 文案转为 xmind 思维导图形式

（下面接粘贴的 ADK 结论文案，完整内容见 examples/transfer_to_agent.md）
```

<details>
<summary>点击展开：这次喂给技能的完整文案</summary>

```markdown
# transfer_to_agent 是 ADK 的内置工具
## 结论依据
- ADK 源码解读 + 官方文档材料
## 1. 框架自动注入
- ADK（如 Go 版 2.x）内部由 AgentTransferRequestProcessor 自动为每个 Agent 注入
- 开发者无需手动定义该工具的函数声明或执行逻辑
## 2. 内置实现机制
- 对应框架内部的 TransferToAgentTool 结构体
- 运行时仅将目标 Agent 名称写入 Actions.TransferToAgent 字段
- 后续由框架请求处理器完成控制权移交与上下文共享
## 3. 参数动态生成
- 工具内置，但可选目标 Agent 列表（enum 参数）由框架自动生成
- 生成依据：当前 Agent 的 sub_agents、父代理、兄弟代理关系
- 目的：确保 LLM 只能转移到合法的关联 Agent
## 4. 区别于自定义工具
- 不同于用户代码定义的普通 Function Tool
- 属于 ADK 多智能体协作体系中的原生控制流原语
- 用于实现「控制权移交」模式（相对于「Agent-as-Tool」的函数调用模式）
## 补充说明
- 上述结论主要基于 ADK 2.x（Go/Python）版本
- 极早期版本或其他语言的非官方移植版，内部类名可能略有差异
- transfer_to_agent 作为内置多智能体转接工具的设计在 ADK 体系中是一致的
```

</details>

**生成效果：**

![transfer_to_agent 思维导图效果图](examples/transfer_to_agent.png)

根节点是那句结论「transfer_to_agent 是 ADK 的内置工具」，往下分成结论依据、框架自动注入、内置实现机制、参数动态生成、区别于自定义工具、补充说明六个分支，每条论据挂在对应分支下。**原本要读两分钟的段落，现在几秒看完骨架。**

**这次的实际产物已经放在仓库里，可以直接下载打开：**

| 文件 | 说明 |
|------|------|
| [`examples/transfer_to_agent.md`](examples/transfer_to_agent.md) | 整理后喂给技能的输入 |
| [`examples/transfer_to_agent.xmind`](examples/transfer_to_agent.xmind) | Xmind 原生，双击打开 |
| [`examples/transfer_to_agent.mm`](examples/transfer_to_agent.mm) | FreeMind 格式 |
| [`examples/transfer_to_agent.opml`](examples/transfer_to_agent.opml) | 通用大纲格式 |
| [`examples/transfer_to_agent.png`](examples/transfer_to_agent.png) | 上面这张效果图 |

**和示例一的区别：** 示例一本身就是规整的 `#/##/###` 标题层级，直接贴即可；示例二原始形态是「1. 2. 3. 4. 编号段落 + 加粗小标题」，
我只做了一步很轻的整理——**把每条小标题提成 `##`，把它的解释句拆成 `-` 子节点**，30 秒的事。
这样层级关系是明确的，生成的脑图才不会把所有内容堆在根节点上。

> 我在本地重跑了一遍做校验：脚本输出 `root: transfer_to_agent 是 ADK 的内置工具 | nodes: 22`，
> 22 个节点、一次成型。整理完输入之后，**转换这一步完全由脚本执行，模型不参与画图，也不额外消耗 token**。

**这类场景最值得用：** 技术调研结论、源码分析笔记、排查记录、会议纪要——凡是「结论有层次、依据要挂证据」的文本，转成脑图后都比原文档好沟通。

---

### 示例三：MP4 视频 → 完整字幕文件

**技能：`mp4-subtitle-extractor`**
**解决的问题：** 视频里的内容我想变成文字，但视频本身没有可复制的字幕。

在 CLI 里这样输入：

```
/mp4-subtitle-extractor 从 agent-error-hf.mp4 文件中，完整提取字幕
```

（把 `agent-error-hf.mp4` 换成你在「第 4 节 第 1 步」用 res-downloader 导出的那个视频路径即可。）

**Agent 会做的事：**
1. 确认文件路径存在；
2. 确保 `ffmpeg` / `ffmpeg-python` 可用；
3. **优先提取视频内嵌的软字幕**（SRT / ASS / SSA / WebVTT），原样保留，不做改写；
4. 如果视频**没有内嵌字幕**，自动降级用 Whisper 做语音转文字，生成字幕；
5. 输出标准 `.srt`，默认放在视频同目录。

**你会得到：** 一个带时间轴的 `.srt` 字幕文件，可以直接拿去：
- 改写成自己的图文 / 短视频脚本；
- 喂给 Agent 做内容总结、要点提炼；
- 作为视频素材的检索文本。

> 注意：这个技能区分两种情况——**内嵌软字幕**（直接抽取，100% 原样）和**画面烧录的硬字幕**（需要 OCR）。示例三处理的是前者。

---

## 6. 仓库结构

```
build-in-public/
├── README.md                          ← 你在看的这个文件
├── examples/                          ← 示例的真实输入与产物（可直接下载打开）
│   ├── transfer_to_agent.md           ← 示例二的输入（整理后的 md）
│   ├── transfer_to_agent.png          ← 示例二的思维导图效果图
│   ├── transfer_to_agent.xmind        ← 同一次生成的 Xmind 产物
│   ├── transfer_to_agent.mm           ← 同一次生成的 FreeMind 产物
│   └── transfer_to_agent.opml         ← 同一次生成的通用大纲产物
└── skills/
    ├── md-to-mindmap/                 ← Markdown / 大纲 / 调用树 → 思维导图
    │   ├── SKILL.md                   ← 技能主文件（触发条件 + 工作流程）
    │   ├── references/                ← 深度规范：节点树 schema、输出格式兼容性
    │   ├── scripts/                   ← 可执行代码：md_to_mindmap.py
    │   └── examples/                  ← 现成产物：项目开发规范文档 .xmind / .mm / .opml
    └── mp4-subtitle-extractor/        ← MP4 → SRT 字幕
        ├── SKILL.md
        ├── scripts/                   ← extract_subtitles.py、learning_manager.py
        └── state/                     ← 技能自身的运行状态记录
```

两个技能都按 **Claude Agent Skills 三层渐进式披露**结构写的：

- **Level 1**（`SKILL.md` 顶部 frontmatter）常驻，只几十 token，负责「什么时候该用我」；
- **Level 2**（`SKILL.md` 正文）被触发才加载，负责流程编排；
- **Level 3**（`scripts/`、`references/`）按需读取或执行，承载具体规范和可运行代码。

这样做的目的是：**技能装得再多，也不会把上下文塞爆。**

---

## 7. 接下来公开什么

这个仓库会持续往里加东西，规则很简单：

- 只放**我自己每天在用**的，不放「收藏了但没打开过」的；
- 每个技能都配一个**真实场景示例**，看得懂就能直接跑；
- 做得不对、踩了坑，**改动过程一起留在提交记录里**，不删不藏。

如果你也在做类似的事，欢迎开你自己的 build-in-public 仓库——

> **不用等到做得足够好才公开，公开本身就是让它变好的方式。**