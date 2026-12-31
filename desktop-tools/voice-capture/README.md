# VoiceCapture 悬浮球

桌面悬浮录音球。单击开始录音，再单击停止。录完产出 `.m4a` 音频文件，可一键复制转写命令交给 Agent 处理。

## 解决什么问题

导师口头讲需求 / 技术点时，脑子记不全。录下来，事后转成文字笔记。

## 环境要求

- **Windows 10/11**
- **Python 3.12+**
- **ffmpeg**（通过 winget 安装）

## 安装

### 1. 安装 ffmpeg

```powershell
winget install Gyan.FFmpeg
```

安装后**关闭并重新打开终端**（刷新 PATH），或直接重启本程序——程序会自动探测 ffmpeg 路径。

### 2. 创建虚拟环境并安装依赖

```powershell
cd desktop-tools\voice-capture
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 3. 启动

双击 `start.bat`，或：

```powershell
python ball.py
```

## 使用

| 操作 | 动作 |
|------|------|
| 单击球 | 开始 / 停止录制（停止时弹二次确认） |
| `Ctrl+Alt+R` | 全局快捷键：开始 / 停止 |
| `Ctrl+Alt+M` | 全局快捷键：打标记点（弹输入框，回车保存关键词，Esc 只记时间戳） |
| 双击球 | 打开录音目录 |
| 右键球 | 菜单：设备选择 / 打开目录 / 退出 |
| 拖拽球 | 移动位置（自动记忆） |

### 录制中

- 球变红 + 实时计时
- 底部电平条跳动（证明麦克风在收声）
- 磁盘剩余 <500MB 自动停止

### 录制结束

弹卡片显示文件名、时长，可：
- 填标题（会重命名会话目录）
- 打开目录
- **复制转写命令**（`/voice-capture "<路径>"`），粘贴到 Agent 即可转写

## 产物

每次录制建一个会话目录（默认在系统「文档」下的 `VoiceCapture\`）：

```
VoiceCapture/
└── 2026-12-31_1832_权限方案/
    ├── 2026-12-31_1832.m4a          ← 音频文件
    └── 2026-12-31_1832.marks.json   ← 标记点（如有）
```

转写后还会生成 `.srt`、`.txt`、`纪要.md`（由 `voice-capture` 技能产出）。

## 数据安全

- 每 60 秒分段落盘，崩溃最多丢最后 1 分钟
- 合并成功才清理分段
- 启动时自动扫描未完成录音，提示恢复
- 录音文件 <100KB 弹静音告警
- 日志：`%APPDATA%\VoiceCapture\ball.log`
- 配置：`%APPDATA%\VoiceCapture\config.json`

## 已知局限

- 不录屏、不录系统声音（只录麦克风）
- 不做设备预检（靠电平条 + 结束告警兜底）
- 不开机自启（双击 `start.bat` 启动）
- 电平条为近似指示（基于文件写入活动，非精确 RMS）
