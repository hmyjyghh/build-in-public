---
name: mp4-subtitle-extractor
description: 从 MP4 视频文件中完整提取字幕。支持提取内嵌软字幕（SRT/ASS/SSA/WebVTT），无内嵌字幕时自动使用 Whisper 语音转文字生成字幕。触发词：提取字幕、字幕提取、mp4字幕、视频字幕、提取mp4中的字幕、subtitle extract、字幕转文字。
---

# MP4 字幕提取

从用户提供的 MP4 文件中完整提取字幕，输出 SRT 格式。

## 触发条件

用户提供 MP4 文件路径（本地路径），并要求提取其中的字幕。

## 工作流程

### 第 1 步：确认输入

- 确认用户提供了 MP4 文件的本地路径
- 如果路径不存在，提示用户检查路径或重新上传

### 第 2 步：确保 ffmpeg 可用

脚本会自动探测 ffmpeg 路径（`shutil.which` + 常见安装路径 + imageio-ffmpeg 后备），无需手动配置 PATH。

如果系统未安装 ffmpeg，脚本会自动使用 `imageio-ffmpeg` 包自带的 ffmpeg 二进制（首次使用时自动 pip install）。

如需手动安装系统级 ffmpeg：

**Windows：**
```powershell
winget install Gyan.FFmpeg
```
安装后重开终端或重启程序。

**Linux：**
```bash
apt-get install -y ffmpeg   # Debian/Ubuntu
yum install -y ffmpeg       # CentOS/RHEL
```

同时确保 faster-whisper 已安装（脚本缺失时会自动 pip install）：

```bash
pip install -q faster-whisper
```


### 第 3 步：读取状态 & 判断复盘时机

执行前先读取学习状态：

```bash
python3 <skill_dir>/scripts/learning_manager.py read
```

根据返回的 `usage_count` 和 `last_reviewed_at` 判断本次使用后是否需要触发**周期性复盘**（见第 6 步）。

### 第 4 步：运行提取脚本

执行本技能目录下的 `scripts/extract_subtitles.py`：

```bash
python3 <skill_dir>/scripts/extract_subtitles.py "<mp4文件路径>" [--output <输出目录>] [--whisper-model <模型名>] [--language <语言代码>]
```

**参数说明：**

| 参数 | 默认值 | 说明 |
|------|--------|------|
| mp4路径 | 必填 | MP4 文件的绝对路径 |
| --output | 与 MP4 同目录 | 输出 SRT 文件目录 |
| --whisper-model | small | faster-whisper 模型：tiny/base/small/medium/large（CPU int8） |

| --language | 自动检测 | 指定语言代码如 zh/en/ja，提升识别准确率 |

**模型选择建议：**
- 短视频（<10分钟）或对速度要求高：用 `base` 或 `small`
- 一般用途：用 `medium`（默认，精度和速度平衡）
- 高精度需求或复杂口音：用 `large`

### 第 5 步：记录学习观察 & 交付结果

无论成功或失败，都在交付结果**之前**记录本次使用。

**5a. 成功时：**

```bash
python3 <skill_dir>/scripts/learning_manager.py record \
  --outcome success \
  --source embedded|whisper \
  --model <使用的whisper模型，仅whisper时> \
  --language <检测/指定的语言> \
  --entries <字幕条数> \
  --duration <视频时长秒>
```

然后使用 `MEDIA:` 协议将 SRT 文件交付给用户，并简要说明：
- 字幕来源（内嵌提取 or Whisper 转录）
- 字幕条数
- 如果有多个字幕流，说明提取了哪一条

**5b. 失败时（立即复盘）：**

```bash
python3 <skill_dir>/scripts/learning_manager.py record \
  --outcome failure \
  --error "<错误描述>" \
  --stage "<失败阶段：ffmpeg_install|probe|extract|whisper_load|whisper_transcribe>" \
  --source embedded|whisper
```

失败后立即分析原因，检查 `state/learning_state.json` 中的 `observed_failures` 是否有同类历史失败。如果有重复模式，在回复中向用户说明已知问题和可能的规避方案，并标记为 `candidate_improvement`。

**5c. 用户纠正时：**

当用户反馈字幕质量不佳、要求重新提取、纠正语言选择、或指出结果有误时：

```bash
python3 <skill_dir>/scripts/learning_manager.py correction \
  --description "<用户纠正的具体内容>" \
  --context "<触发纠正的场景描述>"
```

### 第 6 步：周期性复盘（每 5 次成功后触发）

当 `usage_count` 达到 5 的倍数时，执行批量复盘：

```bash
python3 <skill_dir>/scripts/learning_manager.py review
```

复盘时检查：
1. **失败模式**：`observed_failures` 中是否有可复现的重复错误 → 形成改进候选
2. **用户纠正**：`user_corrections` 中是否有共性需求 → 形成改进候选
3. **已有候选**：`candidate_improvements` 中是否有足够证据支持的改进 → 准备应用

**沉淀条件（全部满足才允许写入改进）：**
- 来自真实使用过程（非推测）
- 可复用，不是一次性上下文
- 触发条件、行动规则、适用边界均清楚
- 能通过示例任务或人工检查验证
- 不扩大原技能的职责范围

**禁止沉淀：**
- 临时路径、账号密钥、隐私信息
- 单次偶然失败
- 没证据的主观偏好
- 与本技能无关的经验
- 只适用于当前环境的不可迁移细节
- 明显增加复杂度但收益不清的抽象

通过复盘产生的改进建议，记录在 `candidate_improvements` 中。当积累到 3 条以上且经过验证时，提示用户是否要将这些改进应用到技能中。

## 状态文件

状态记录在 `state/learning_state.json`，结构如下：

```json
{
  "usage_count": 0,
  "success_count": 0,
  "failure_count": 0,
  "last_reviewed_at": null,
  "observed_failures": [],
  "user_corrections": [],
  "candidate_improvements": [],
  "applied_patches": [],
  "rejected_learning_items": []
}
```

每次使用后自动更新 `usage_count` 和时间戳。

## 上游新版迁移

如果本轮对话中提供了本技能的上游新版：
- 不直接覆盖，以上游新版为核心流程基准
- 保留本地 `state/learning_state.json`
- 只迁移仍符合新版职责的本地补丁
- 丢弃过时规则和不可复现的实验
- 冲突不自动合并，输出说明和建议
- 迁移后输出：迁移了什么、丢弃了什么、验证结果、回滚方法

## 边界

- 只处理 MP4 文件；其他格式（mkv/avi 等）不在本技能范围内
- 不做字幕翻译、不做时间轴调整
- Whisper 转录质量取决于音频清晰度和模型大小
- 硬字幕（烧录在画面中的文字）无法通过本技能提取，需要 OCR 方案
- 自学习逻辑只影响本技能，不修改其他技能，不写入全局规则