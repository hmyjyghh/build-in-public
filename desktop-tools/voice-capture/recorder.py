"""录音核心 — ffmpeg dshow 录制 / 分段落盘 / 合并 / 电平解析 / 设备枚举"""

import json
import os
import re
import shutil
import subprocess
import threading
import time
import logging
from collections import deque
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

# 实时电平：让 ffmpeg 把 RMS 电平打到 stdout（由消费线程解析）
LEVEL_FILTER = (
  "astats=metadata=1:reset=1,"
  "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-"
)

_RE_TIME = re.compile(r"time=(\d+):(\d{2}):(\d{2}(?:\.\d+)?)")
_RE_RMS = re.compile(r"RMS_level=(-?\d+(?:\.\d+)?|-?inf)")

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
    _drainers: tuple = ()
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _ffmpeg_time: float = 0.0     # ffmpeg 自报已写入时长（秒）
    _level: float = 0.0           # 实时电平 0.0 ~ 1.0
    _tail: deque = field(default_factory=lambda: deque(maxlen=40))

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
        "-af", LEVEL_FILTER,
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
        # 关键：立刻开始消费管道，否则缓冲区写满会让 ffmpeg 卡死
        start_level_drain(session)
        logger.info(f"录制启动: device={device}, temp={session.temp_dir}")
        return True
    except Exception as e:
        msg = f"启动 ffmpeg 失败: {e}"
        logger.error(msg)
        if on_error:
            on_error(msg)
        return False


def _pump(stream, session: RecordingSession, is_stdout: bool) -> None:
    """逐行消费 ffmpeg 输出管道。

    必须持续读取：Windows 匿名管道缓冲区约 4KB，一旦写满，ffmpeg
    会阻塞在写入上 —— 既收不到 'q' 停止指令，也没机会写 mp4 索引
    （moov atom），导致分段损坏。
    """
    try:
        for line in stream:
            if not line:
                continue
            session._tail.append(line.rstrip())
            if is_stdout:
                m = _RE_RMS.search(line)
                if m:
                    raw = m.group(1)
                    if "inf" in raw:
                        level = 0.0
                    else:
                        db = float(raw)
                        # -60dB → 0.0，0dB → 1.0
                        level = max(0.0, min(1.0, (db + 60.0) / 60.0))
                    with session._lock:
                        session._level = level
            else:
                m = _RE_TIME.search(line)
                if m:
                    h, mi, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
                    with session._lock:
                        session._ffmpeg_time = h * 3600 + mi * 60 + s
    except Exception:
        pass
    finally:
        try:
            stream.close()
        except Exception:
            pass


def start_level_drain(session: RecordingSession) -> None:
    """启动 stdout / stderr 消费线程（daemon，随进程退出）。

    必须各用一个线程：两个管道都会阻塞，串行读取会让后读的那个
    永远得不到消费（先读的管道在 ffmpeg 存活期间不会 EOF）。
    """
    if session._proc is None:
        return

    out, err = session._proc.stdout, session._proc.stderr

    def pump_out():
        _pump(out, session, is_stdout=True)

    def pump_err():
        _pump(err, session, is_stdout=False)

    t1 = threading.Thread(target=pump_out, name="ffmpeg-stdout", daemon=True)
    t2 = threading.Thread(target=pump_err, name="ffmpeg-stderr", daemon=True)
    t1.start()
    t2.start()
    session._drainers = (t1, t2)


def get_level(session: RecordingSession) -> float:
    """读取 ffmpeg 上报的实时电平（0.0 ~ 1.0）。"""
    with session._lock:
        return session._level


def get_recorded_time(session: RecordingSession) -> float:
    """ffmpeg 自报的已写入音频时长（秒），比墙钟更贴近真实录音长度。"""
    with session._lock:
        return session._ffmpeg_time


def stop_recording(session: RecordingSession) -> str | None:
    """停止录制，合并分段，返回最终 m4a 路径。失败返回 None。"""
    if not session._proc:
        return None

    # 发 'q' 让 ffmpeg 优雅退出（会补写 moov 索引）
    graceful = False
    try:
        session._proc.stdin.write("q")
        session._proc.stdin.flush()
        graceful = True
    except Exception:
        session._proc.terminate()

    try:
        session._proc.wait(timeout=10)
    except Exception:
        session._proc.kill()
        try:
            session._proc.wait(timeout=5)
        except Exception:
            pass
        logger.error("ffmpeg 未在 10s 内退出，已强制结束（分段可能缺少索引）")

    # 等消费线程收尾，确保管道内容全部读完
    for t in session._drainers:
        if t.is_alive():
            t.join(timeout=3)

    session._proc = None
    session._drainers = ()

    if not graceful:
        logger.warning("未能向 ffmpeg 发送停止指令")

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
            # 保留分段，让 UI 告知用户手工恢复路径
            return f"MERGE_FAILED:{temp_dir}"
    except Exception as e:
        logger.error(f"合并异常: {e}")
        return f"MERGE_FAILED:{temp_dir}"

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