#!/usr/bin/env python3
"""MP4 字幕提取脚本

从 MP4 文件中提取字幕：
1. 优先提取内嵌软字幕流
2. 无内嵌字幕时使用 Whisper 语音转文字

输出 SRT 格式。
"""

import argparse
import json
import os
import re
import subprocess
import sys
import shutil
import tempfile


def find_ffmpeg() -> str | None:
    """查找 ffmpeg 绝对路径（Windows / Linux 通用）。"""
    p = shutil.which("ffmpeg")
    if p:
        return p
    # Windows 常见安装路径
    if sys.platform == "win32":
        candidates = [
            r"C:\ffmpeg\bin\ffmpeg.exe",
            r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
            r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe",
        ]
        # WinGet 安装路径（版本号会变，需扫描）
        localappdata = os.environ.get("LOCALAPPDATA", "")
        if localappdata:
            winget_base = os.path.join(
                localappdata, "Microsoft", "WinGet", "Packages"
            )
            if os.path.isdir(winget_base):
                for d in os.listdir(winget_base):
                    if "FFmpeg" in d or "ffmpeg" in d:
                        for root, dirs, files in os.walk(
                            os.path.join(winget_base, d)
                        ):
                            if "ffmpeg.exe" in files:
                                candidates.append(
                                    os.path.join(root, "ffmpeg.exe")
                                )
        for cand in candidates:
            if os.path.isfile(cand):
                return cand
    # 后备：imageio-ffmpeg 自带 ffmpeg 二进制
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    return None


def ensure_ffmpeg() -> bool:
    """确保 ffmpeg 可用。返回 ffmpeg 路径或 None。"""
    path = find_ffmpeg()
    if path:
        return path
    print("[ERROR] 未找到 ffmpeg。", file=sys.stderr)
    if sys.platform == "win32":
        print(
            "[INFO] Windows 安装方法：\n"
            "  winget install Gyan.FFmpeg\n"
            "安装后重开终端或重启程序。",
            file=sys.stderr,
        )
    else:
        print(
            "[INFO] Linux 安装方法：\n"
            "  apt-get install -y ffmpeg  (Debian/Ubuntu)\n"
            "  yum install -y ffmpeg      (CentOS/RHEL)",
            file=sys.stderr,
        )
    return None



def probe_streams(mp4_path: str, ffmpeg_path: str = None) -> dict:
    """用 ffprobe 获取 MP4 的流信息。"""
    ffprobe = "ffprobe"
    if ffmpeg_path:
        # ffmpeg 同目录下找 ffprobe
        probe_candidate = ffmpeg_path.replace("ffmpeg.exe", "ffprobe.exe").replace("ffmpeg", "ffprobe")
        if os.path.isfile(probe_candidate):
            ffprobe = probe_candidate
    cmd = [
        ffprobe, "-v", "quiet",
        "-print_format", "json",
        "-show_streams", "-show_format",
        mp4_path
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )

    if result.returncode != 0:
        raise RuntimeError(f"ffprobe 失败: {result.stderr}")
    return json.loads(result.stdout)


def get_subtitle_streams(probe_info: dict) -> list:
    """从 probe 信息中筛选字幕流。"""
    streams = probe_info.get("streams", [])
    subtitle_streams = []
    for s in streams:
        if s.get("codec_type") == "subtitle":
            subtitle_streams.append(s)
    return subtitle_streams


def get_audio_streams(probe_info: dict) -> list:
    """从 probe 信息中筛选音频流。"""
    streams = probe_info.get("streams", [])
    return [s for s in streams if s.get("codec_type") == "audio"]


def extract_embedded_subtitle(mp4_path: str, stream_index: int, output_path: str,
                              ffmpeg_path: str = None) -> bool:
    """从 MP4 中提取指定字幕流并转为 SRT。"""
    ff = ffmpeg_path or "ffmpeg"
    cmd = [
        ff, "-y", "-i", mp4_path,
        "-map", f"0:{stream_index}",
        "-c:s", "srt",
        output_path
    ]
    print(f"[INFO] 提取字幕流 (index={stream_index}) -> {output_path}")
    result = subprocess.run(
        cmd, capture_output=True, text=True, timeout=600,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )

    if result.returncode != 0:
        print(f"[ERROR] 字幕提取失败: {result.stderr}", file=sys.stderr)
        return False
    if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
        return True
    return False


# faster-whisper initial_prompt：通用技术术语，提升中文技术口述识别率
INITIAL_PROMPT = (
    "以下是中文技术讨论的录音转写。"
    "常见术语包括：接口、需求、架构、模块、组件、服务、网关、"
    "鉴权、权限、幂等、熔断、降级、限流、埋点、监控、日志、"
    "缓存、队列、事务、索引、迁移、部署、灰度、回滚、DTO、VO、"
    "DAO、API、SDK、微服务、容器、编排。"
)


def _ensure_faster_whisper():
    """确保 faster-whisper 可用，缺失时自动安装。"""
    try:
        from faster_whisper import WhisperModel
        return WhisperModel
    except ImportError:
        print("[INFO] faster-whisper 未安装，正在安装...", file=sys.stderr)
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "faster-whisper"],
            check=True, timeout=300,
        )
        from faster_whisper import WhisperModel
        return WhisperModel


def whisper_transcribe(mp4_path: str, output_dir: str, model_name: str,
                       language: str = None, ffmpeg_path: str = None) -> str | None:
    """使用 faster-whisper 对音频进行语音转文字，输出 SRT。

    使用 CTranslate2 后端，CPU 上比 openai-whisper 快 4~8 倍。
    默认 int8 量化，适合无独显环境。
    """
    print(f"[INFO] 使用 faster-whisper 模型 '{model_name}' (int8) 进行语音转录...")

    # 提取音频为 16kHz 单声道 WAV
    audio_path = os.path.join(tempfile.gettempdir(), "_whisper_audio.wav")
    ff = ffmpeg_path or "ffmpeg"
    extract_cmd = [
        ff, "-y", "-i", mp4_path,
        "-vn", "-acodec", "pcm_s16le",
        "-ar", "16000", "-ac", "1",
        audio_path
    ]
    print("[INFO] 提取音频...")
    result = subprocess.run(
        extract_cmd, capture_output=True, text=True, timeout=600,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    if result.returncode != 0:
        print(f"[ERROR] 音频提取失败: {result.stderr}", file=sys.stderr)
        return None

    WhisperModel = _ensure_faster_whisper()

    print(f"[INFO] 加载 faster-whisper 模型: {model_name} (compute_type=int8)")
    model = WhisperModel(model_name, device="cpu", compute_type="int8")

    transcribe_kwargs = {
        "initial_prompt": INITIAL_PROMPT,
        "vad_filter": True,
    }
    if language:
        transcribe_kwargs["language"] = language

    print("[INFO] 开始转录（CPU int8，速度取决于音频长度）...")
    segments_iter, info = model.transcribe(audio_path, **transcribe_kwargs)

    detected_lang = info.language if hasattr(info, "language") else "unknown"
    print(f"[INFO] 检测到的语言: {detected_lang}")

    srt_path = os.path.join(output_dir, "whisper_output.srt")
    seg_count = 0
    with open(srt_path, "w", encoding="utf-8") as f:
        for i, seg in enumerate(segments_iter, 1):
            start = format_srt_time(seg.start)
            end = format_srt_time(seg.end)
            text = seg.text.strip()
            f.write(f"{i}\n{start} --> {end}\n{text}\n\n")
            seg_count = i

    if seg_count == 0:
        print("[WARN] Whisper 未识别到任何语音内容")
        return None

    print(f"[INFO] 转录完成，共 {seg_count} 条字幕")

    try:
        os.remove(audio_path)
    except OSError:
        pass

    return srt_path



def format_srt_time(seconds: float) -> str:
    """将秒数转为 SRT 时间格式 HH:MM:SS,mmm。"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def count_srt_entries(srt_path: str) -> int:
    """统计 SRT 文件中的字幕条数。"""
    count = 0
    try:
        with open(srt_path, "r", encoding="utf-8") as f:
            for line in f:
                if re.match(r"^\d+$", line.strip()):
                    count += 1
    except Exception:
        pass
    return count


def main():
    parser = argparse.ArgumentParser(description="MP4 字幕提取工具")
    parser.add_argument("mp4_path", help="MP4 文件路径")
    parser.add_argument("--output", default=None, help="输出目录（默认与 MP4 同目录）")
    parser.add_argument("--whisper-model", default="small",
                        choices=["tiny", "base", "small", "medium", "large"],
                        help="Whisper 模型大小 (默认: small，CPU 友好)")

    parser.add_argument("--language", default=None,
                        help="指定音频语言代码 (如 zh, en, ja)，提升识别准确率")
    args = parser.parse_args()

    mp4_path = os.path.abspath(args.mp4_path)

    if not os.path.isfile(mp4_path):
        print(f"[ERROR] 文件不存在: {mp4_path}", file=sys.stderr)
        sys.exit(1)

    if not mp4_path.lower().endswith(".mp4"):
        print(f"[WARN] 文件不是 .mp4 格式，尝试继续处理...")

    ffmpeg_path = ensure_ffmpeg()
    if not ffmpeg_path:
        print("[ERROR] 无法找到 ffmpeg，请手动安装后重试", file=sys.stderr)
        sys.exit(1)


    output_dir = args.output or os.path.dirname(mp4_path)
    os.makedirs(output_dir, exist_ok=True)

    base_name = os.path.splitext(os.path.basename(mp4_path))[0]

    print(f"[INFO] 分析文件: {mp4_path}")
    try:
        probe_info = probe_streams(mp4_path, ffmpeg_path)

    except RuntimeError as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)

    fmt = probe_info.get("format", {})
    duration = float(fmt.get("duration", 0))
    print(f"[INFO] 时长: {duration:.1f} 秒 ({duration/60:.1f} 分钟)")

    sub_streams = get_subtitle_streams(probe_info)
    audio_streams = get_audio_streams(probe_info)

    print(f"[INFO] 发现 {len(sub_streams)} 条字幕流, {len(audio_streams)} 条音频流")

    for i, ss in enumerate(sub_streams):
        lang = ss.get("tags", {}).get("language", "未知")
        codec = ss.get("codec_name", "未知")
        title = ss.get("tags", {}).get("title", "")
        desc = f"  字幕流 #{i}: index={ss['index']}, codec={codec}, lang={lang}"
        if title:
            desc += f", title=\"{title}\""
        print(desc)

    if sub_streams:
        target = sub_streams[0]
        output_path = os.path.join(output_dir, f"{base_name}.srt")

        if extract_embedded_subtitle(mp4_path, target["index"], output_path, ffmpeg_path):

            count = count_srt_entries(output_path)
            lang = target.get("tags", {}).get("language", "未知")
            codec = target.get("codec_name", "未知")
            print(f"\n[RESULT]")
            print(f"source=embedded")
            print(f"output={output_path}")
            print(f"entries={count}")
            print(f"stream_index={target['index']}")
            print(f"codec={codec}")
            print(f"language={lang}")
            if len(sub_streams) > 1:
                print(f"note=共 {len(sub_streams)} 条字幕流，已提取第 1 条")
            sys.exit(0)
        else:
            print("[WARN] 内嵌字幕提取失败，尝试 Whisper 转录...")

    if not audio_streams:
        print("[ERROR] 文件中既没有字幕流也没有音频流，无法提取字幕", file=sys.stderr)
        sys.exit(1)

    print("[INFO] 无内嵌字幕，启用 Whisper 语音转录...")
    whisper_output = os.path.join(output_dir, f"{base_name}_whisper.srt")

    tmp_srt = whisper_transcribe(mp4_path, output_dir, args.whisper_model, args.language, ffmpeg_path)

    if tmp_srt and os.path.isfile(tmp_srt):
        if tmp_srt != whisper_output:
            shutil.move(tmp_srt, whisper_output)
        count = count_srt_entries(whisper_output)
        print(f"\n[RESULT]")
        print(f"source=whisper")
        print(f"output={whisper_output}")
        print(f"entries={count}")
        print(f"model={args.whisper_model}")
        if args.language:
            print(f"language={args.language}")
        sys.exit(0)
    else:
        print("[ERROR] Whisper 转录失败，未生成字幕", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()