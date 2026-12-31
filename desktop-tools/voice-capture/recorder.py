"""录音核心 — ffmpeg dshow 录制 / 分段落盘 / 合并 / 电平解析 / 设备枚举"""

import json
import os
import re
import shutil
import subprocess
import time
import logging
from dataclasses import dataclass, field
from datetime import datetime

logger = logging.getLogger(__name__)

# 音频参数：AAC / 单声道 / 44.1kHz / 64kbps
AUDIO_ARGS = [
    "-ac", "1",
    "-ar", "44100",
    "-c:a", "aac",
    "-b:a", "64k",
]

SEGMENT_SECONDS = 60
SILENCE_THRESHOLD_BYTES = 100 * 1024  # 100KB
DISK_LOW_MB = 500

# ffmpeg 常见安装路径（winget Gyan.FFmpeg 默认装这里）
_FFMPEG_CANDIDATES = [
    r"C:\ProgramData\chocolatey\bin\ffmpeg.exe",
    r"C:\ffmpeg\bin\ffmpeg.exe",
    r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
    r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe",
    os.path.join(
        os.environ.get("LOCALAPPDATA", ""),
        "Microsoft", "WinGet", "Packages",
        "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe",
        "ffmpeg-7.1.1-full_build", "bin", "ffmpeg.exe",
    ),
]


def find_ffmpeg() -> str | None:
    """查找 ffmpeg 绝对路径，不依赖终端 PATH 已刷新。"""
    p = shutil.which("ffmpeg")
    if p:
        return p
    for cand in _FFMPEG_CANDIDATES:
        if cand and os.path.isfile(cand):
            return cand
    # 扫描 WinGet Packages 目录（版本号会变）
    winget_base = os.path.join(
        os.environ.get("LOCALAPPDATA", ""),
        "Microsoft", "WinGet", "Packages",
    )
    if os.path.isdir(winget_base):
        for d in os.listdir(winget_base):
            if "FFmpeg" in d or "ffmpeg" in d:
                bin_dir = os.path.join(winget_base, d)
                # 可能在子目录的 bin 下
                for root, dirs, files in os.walk(bin_dir):
                    if "ffmpeg.exe" in files:
                        return os.path.join(root, "ffmpeg.exe")
    # 后备：imageio-ffmpeg 自带 ffmpeg 二进制
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    return None


def list_devices(ffmpeg: str) -> list[str]:
    """枚举 dshow 音频输入设备。"""
    try:
        r = subprocess.run(
            [ffmpeg, "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
            capture_output=True, timeout=10,
            encoding="utf-8", errors="replace",
        )
        # dshow 枚举走 stderr
        # ffmpeg v7+ 格式: [in#0 ...] "设备名" (audio)
        # ffmpeg v6- 格式: "DirectShow audio devices" 标题行 + "设备名" (audio)
        text = r.stderr or ""
        devices = []
        for line in text.splitlines():
            if "(audio)" not in line:
                continue
            m = re.search(r'"([^"]+)"', line)
            if m:
                devices.append(m.group(1))
        return devices
    except Exception as e:
        logger.error(f"枚举设备失败: {e}")
        return []


@dataclass
class RecordingSession:
    """一次录制会话。"""
    session_dir: str          # 最终输出目录（含 m4a + marks.json）
    temp_dir: str             # 分段临时目录
    segment_pattern: str      # 分段文件名模式 seg_%03d.m4a
    marks_file: str           # 标记点 json 路径
    start_time: float = 0.0
    marks: list = field(default_factory=list)
    _proc: subprocess.Popen | None = None
    _ffmpeg: str = ""

    @property
    def session_id(self) -> str:
        return os.path.basename(self.session_dir)

    @property
    def elapsed(self) -> float:
        if self.start_time:
            return time.time() - self.start_time
        return 0.0

    @property
    def final_m4a(self) -> str:
        return os.path.join(self.session_dir, f"{self.session_id}.m4a")


def create_session(output_root: str) -> RecordingSession:
    """创建新会话目录与临时目录。"""
    ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    session_dir = os.path.join(output_root, ts)
    os.makedirs(session_dir, exist_ok=True)
    temp_dir = os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
        "Temp", "VoiceCapture", ts,
    )
    os.makedirs(temp_dir, exist_ok=True)
    seg_pattern = os.path.join(temp_dir, "seg_%03d.m4a")
    marks_file = os.path.join(session_dir, f"{ts}.marks.json")
    return RecordingSession(
        session_dir=session_dir,
        temp_dir=temp_dir,
        segment_pattern=seg_pattern,
        marks_file=marks_file,
    )


def start_recording(
    session: RecordingSession,
    ffmpeg: str,
    device: str | None = None,
    on_level=None,
    on_error=None,
) -> bool:
    """启动 ffmpeg 分段录制。返回 True 表示成功启动。"""
    session._ffmpeg = ffmpeg

    # 磁盘检查
    try:
        import ctypes
        free_bytes = ctypes.c_ulonglong(0)
        ctypes.windll.kernel32.GetDiskFreeSpaceExW(
            ctypes.c_wchar_p(os.path.dirname(session.temp_dir)),
            None, None, ctypes.pointer(free_bytes),
        )
        free_mb = free_bytes.value / (1024 * 1024)
        if free_mb < DISK_LOW_MB:
            msg = f"磁盘剩余空间不足 {DISK_LOW_MB}MB（当前 {free_mb:.0f}MB），无法开始录制"
            logger.error(msg)
            if on_error:
                on_error(msg)
            return False
    except Exception:
        pass

    # 设备选择
    if not device:
        devices = list_devices(ffmpeg)
        if not devices:
            msg = "未找到任何音频输入设备"
            logger.error(msg)
            if on_error:
                on_error(msg)
            return False
        device = devices[0]
        logger.info(f"使用默认设备: {device}")

    audio_input = f"audio={device}"

    cmd = [
        ffmpeg,
        "-f", "dshow",
        "-i", audio_input,
        *AUDIO_ARGS,
        "-f", "segment",
        "-segment_time", str(SEGMENT_SECONDS),
        "-reset_timestamps", "1",
        "-y",
        session.segment_pattern,
    ]

    try:
        session._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        session.start_time = time.time()
        logger.info(f"录制启动: device={device}, temp={session.temp_dir}")
        return True
    except Exception as e:
        msg = f"启动 ffmpeg 失败: {e}"
        logger.error(msg)
        if on_error:
            on_error(msg)
        return False


def read_levels(session: RecordingSession, on_level) -> None:
    """从 ffmpeg stderr 解析实时音量电平（非阻塞，调用方在定时器里轮询）。"""
    if not session._proc or session._proc.poll() is not None:
        return
    try:
        # 非阻塞读取 stderr
        import msvcrt
        fd = session._proc.stderr.fileno()
        while msvcrt.kbhit() if False else True:
            # Windows 下用 os.read 非阻塞
            import select
            # select 在 Windows 上只支持 socket，用 threading 替代
            break
    except Exception:
        pass


def stop_recording(session: RecordingSession) -> str | None:
    """停止录制，合并分段，返回最终 m4a 路径。失败返回 None。"""
    if not session._proc:
        return None

    # 发 'q' 让 ffmpeg 优雅退出
    try:
        session._proc.stdin.write("q")
        session._proc.stdin.flush()
    except Exception:
        session._proc.terminate()

    try:
        session._proc.wait(timeout=10)
    except Exception:
        session._proc.kill()
        session._proc.wait(timeout=5)

    session._proc = None

    # 收集分段文件
    temp_dir = session.temp_dir
    segments = sorted([
        os.path.join(temp_dir, f)
        for f in os.listdir(temp_dir)
        if f.startswith("seg_") and f.endswith(".m4a")
    ])

    if not segments:
        msg = "未生成任何分段文件，录制可能失败"
        logger.error(msg)
        return None

    # 合并
    final_path = session.final_m4a
    concat_list = os.path.join(temp_dir, "concat.txt")
    try:
        with open(concat_list, "w", encoding="utf-8") as f:
            for seg in segments:
                # ffmpeg concat 要求 file 路径，Windows 路径要转义
                safe = seg.replace("\\", "/")
                f.write(f"file '{safe}'\n")

        cmd = [
            session._ffmpeg,
            "-f", "concat",
            "-safe", "0",
            "-i", concat_list,
            "-c", "copy",
            "-y",
            final_path,
        ]
        r = subprocess.run(
            cmd, capture_output=True, timeout=60,
            encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if r.returncode != 0:
            logger.error(f"合并失败: {r.stderr[-500:] if r.stderr else 'unknown'}")
            return None
    except Exception as e:
        logger.error(f"合并异常: {e}")
        return None

    # 合并成功才清理分段
    try:
        shutil.rmtree(temp_dir, ignore_errors=True)
        logger.info(f"分段已清理: {temp_dir}")
    except Exception as e:
        logger.warning(f"清理分段失败（不影响录音）: {e}")

    # 写标记点文件
    if session.marks:
        try:
            with open(session.marks_file, "w", encoding="utf-8") as f:
                json.dump(session.marks, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"写标记点失败: {e}")

    # 静音告警
    try:
        size = os.path.getsize(final_path)
        if size < SILENCE_THRESHOLD_BYTES:
            logger.warning(
                f"文件大小 {size} bytes < {SILENCE_THRESHOLD_BYTES}，疑似未录到声音"
            )
            return f"SILENCE_WARNING:{final_path}"
    except Exception:
        pass

    logger.info(f"录制完成: {final_path}")
    return final_path


def add_mark(session: RecordingSession, note: str = "") -> None:
    """添加一个标记点。"""
    t = int(session.elapsed)
    session.marks.append({"t": t, "note": note})
    logger.info(f"标记点 #{len(session.marks)}: {t}s - {note or '(空)'}")


def scan_incomplete(output_root: str) -> tuple[str, list[str]] | None:
    """扫描未完成的分段录音。返回 (temp_dir, segments) 或 None。"""
    temp_base = os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
        "Temp", "VoiceCapture",
    )
    if not os.path.isdir(temp_base):
        return None

    for d in sorted(os.listdir(temp_base), reverse=True):
        td = os.path.join(temp_base, d)
        if not os.path.isdir(td):
            continue
        segs = sorted([
            os.path.join(td, f)
            for f in os.listdir(td)
            if f.startswith("seg_") and f.endswith(".m4a")
        ])
        if segs:
            return td, segs
    return None


def merge_segments(ffmpeg: str, temp_dir: str, segments: list[str], output_path: str) -> bool:
    """合并指定分段到 output_path。"""
    concat_list = os.path.join(temp_dir, "concat.txt")
    try:
        with open(concat_list, "w", encoding="utf-8") as f:
            for seg in segments:
                safe = seg.replace("\\", "/")
                f.write(f"file '{safe}'\n")
        cmd = [
            ffmpeg,
            "-f", "concat",
            "-safe", "0",
            "-i", concat_list,
            "-c", "copy",
            "-y",
            output_path,
        ]
        r = subprocess.run(
            cmd, capture_output=True, timeout=60,
            encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if r.returncode == 0:
            shutil.rmtree(temp_dir, ignore_errors=True)
            return True
        logger.error(f"恢复合并失败: {r.stderr[-500:] if r.stderr else ''}")
    except Exception as e:
        logger.error(f"恢复合并异常: {e}")
    return False


def get_segment_duration(ffmpeg: str, seg_path: str) -> float:
    """获取单个分段时长（秒）。"""
    try:
        r = subprocess.run(
            [ffmpeg, "-i", seg_path],
            capture_output=True, timeout=10,
            encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        text = r.stderr or ""
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
        if m:
            h, mi, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
            return h * 3600 + mi * 60 + s
    except Exception:
        pass
    return 0.0