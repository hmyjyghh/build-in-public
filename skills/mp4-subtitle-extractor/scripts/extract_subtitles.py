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


def ensure_ffmpeg():
    """确保 ffmpeg 已安装。"""
    if shutil.which("ffmpeg"):
        return True
    print("[INFO] ffmpeg 未安装，正在安装...")
    try:
        subprocess.run(
            ["apt-get", "update", "-qq"],
            check=True, capture_output=True, timeout=120
        )
        subprocess.run(
            ["apt-get", "install", "-y", "-qq", "ffmpeg"],
            check=True, capture_output=True, timeout=300
        )
        print("[INFO] ffmpeg 安装完成")
        return True
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] ffmpeg 安装失败: {e}", file=sys.stderr)
        return False


def probe_streams(mp4_path: str) -> dict:
    """用 ffprobe 获取 MP4 的流信息。"""
    cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_streams", "-show_format",
        mp4_path
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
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


def extract_embedded_subtitle(mp4_path: str, stream_index: int, output_path: str) -> bool:
    """从 MP4 中提取指定字幕流并转为 SRT。"""
    cmd = [
        "ffmpeg", "-y", "-i", mp4_path,
        "-map", f"0:{stream_index}",
        "-c:s", "srt",
        output_path
    ]
    print(f"[INFO] 提取字幕流 (index={stream_index}) -> {output_path}")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        print(f"[ERROR] 字幕提取失败: {result.stderr}", file=sys.stderr)
        return False
    if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
        return True
    return False


def whisper_transcribe(mp4_path: str, output_dir: str, model_name: str, language: str = None) -> str | None:
    """使用 Whisper 对 MP4 音频进行语音转文字，输出 SRT。"""
    print(f"[INFO] 使用 Whisper 模型 '{model_name}' 进行语音转录...")

    audio_path = os.path.join(tempfile.gettempdir(), "_whisper_audio.wav")
    extract_cmd = [
        "ffmpeg", "-y", "-i", mp4_path,
        "-vn", "-acodec", "pcm_s16le",
        "-ar", "16000", "-ac", "1",
        audio_path
    ]
    print("[INFO] 提取音频...")
    result = subprocess.run(extract_cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        print(f"[ERROR] 音频提取失败: {result.stderr}", file=sys.stderr)
        return None

    try:
        import whisper
    except ImportError:
        print("[ERROR] openai-whisper 未安装，正在安装...", file=sys.stderr)
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "openai-whisper"],
            check=True, timeout=300
        )
        import whisper

    print(f"[INFO] 加载 Whisper 模型: {model_name}")
    model = whisper.load_model(model_name)

    transcribe_kwargs = {}
    if language:
        transcribe_kwargs["language"] = language

    print("[INFO] 开始转录（可能需要几分钟，取决于视频长度和模型大小）...")
    result = model.transcribe(audio_path, **transcribe_kwargs)

    detected_lang = result.get("language", "unknown")
    print(f"[INFO] 检测到的语言: {detected_lang}")

    segments = result.get("segments", [])
    if not segments:
        print("[WARN] Whisper 未识别到任何语音内容")
        return None

    srt_path = os.path.join(output_dir, "whisper_output.srt")
    with open(srt_path, "w", encoding="utf-8") as f:
        for i, seg in enumerate(segments, 1):
            start = format_srt_time(seg["start"])
            end = format_srt_time(seg["end"])
            text = seg["text"].strip()
            f.write(f"{i}\n{start} --> {end}\n{text}\n\n")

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
    parser.add_argument("--whisper-model", default="medium",
                        choices=["tiny", "base", "small", "medium", "large"],
                        help="Whisper 模型大小 (默认: medium)")
    parser.add_argument("--language", default=None,
                        help="指定音频语言代码 (如 zh, en, ja)，提升识别准确率")
    args = parser.parse_args()

    mp4_path = os.path.abspath(args.mp4_path)

    if not os.path.isfile(mp4_path):
        print(f"[ERROR] 文件不存在: {mp4_path}", file=sys.stderr)
        sys.exit(1)

    if not mp4_path.lower().endswith(".mp4"):
        print(f"[WARN] 文件不是 .mp4 格式，尝试继续处理...")

    if not ensure_ffmpeg():
        print("[ERROR] 无法安装 ffmpeg，请手动安装后重试", file=sys.stderr)
        sys.exit(1)

    output_dir = args.output or os.path.dirname(mp4_path)
    os.makedirs(output_dir, exist_ok=True)

    base_name = os.path.splitext(os.path.basename(mp4_path))[0]

    print(f"[INFO] 分析文件: {mp4_path}")
    try:
        probe_info = probe_streams(mp4_path)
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

        if extract_embedded_subtitle(mp4_path, target["index"], output_path):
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

    tmp_srt = whisper_transcribe(mp4_path, output_dir, args.whisper_model, args.language)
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
