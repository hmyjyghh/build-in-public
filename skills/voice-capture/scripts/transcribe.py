#!/usr/bin/env python3
"""录音转写脚本 — faster-whisper 转写 .m4a → .srt + .txt

用法:
    python transcribe.py <m4a路径> [--model small] [--language zh] [--output <目录>]

产出:
    <basename>.srt  — 带时间戳字幕（标记点处插入锚点行）
    <basename>.txt  — 纯文本（标记点处插入分隔线）

纪要.md 由 Agent 读取 .txt 后按四段模板生成，脚本不调用 LLM。

如果同目录存在 <basename>.marks.json，标记点会作为锚点插入 srt 和 txt。
marks.json 格式: [{"t": 15, "note": "权限方案"}, {"t": 45, "note": ""}]
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import wave
import struct

# 技术术语 initial_prompt，引导 Whisper 识别中文技术词汇
INITIAL_PROMPT = (
    "以下是中文技术讨论的录音转写。"
    "常见术语包括：接口、需求、架构、模块、组件、服务、网关、"
    "鉴权、权限、幂等、熔断、降级、限流、埋点、监控、日志、"
    "缓存、队列、事务、索引、迁移、部署、灰度、回滚、DTO、VO、"
    "DAO、API、SDK、微服务、容器、编排。"
)

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def find_ffmpeg():
    """查找 ffmpeg 路径（shutil.which + WinGet 目录扫描 + imageio-ffmpeg 后备）。"""
    p = shutil.which("ffmpeg")
    if p:
        return p
    winget_base = os.path.join(
        os.environ.get("LOCALAPPDATA", ""),
        "Microsoft", "WinGet", "Packages",
    )
    if os.path.isdir(winget_base):
        for d in os.listdir(winget_base):
            if "FFmpeg" in d or "ffmpeg" in d:
                for root, _dirs, files in os.walk(os.path.join(winget_base, d)):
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


def ensure_faster_whisper():
    """确保 faster-whisper 可用，缺失时自动安装。"""
    try:
        from faster_whisper import WhisperModel
        return WhisperModel
    except ImportError:
        print("[INFO] faster-whisper 未安装，正在安装...", file=sys.stderr)
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "faster-whisper"],
            check=True, timeout=300,
            creationflags=CREATE_NO_WINDOW,
        )
        from faster_whisper import WhisperModel
        return WhisperModel


def load_wav_as_array(wav_path):
    """用 Python 内置 wave 模块读取 WAV 为 numpy float32 数组，绕过 av 依赖。

    faster-whisper 的 transcribe() 接受 numpy float32 数组（值域 [-1.0, 1.0]），
    直接传数组可完全跳过 av 音频解码，避免 av 版本不兼容问题。
    """
    import numpy as np
    with wave.open(wav_path, "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if sampwidth == 2:
        # 16-bit PCM → float32 [-1.0, 1.0]
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        # 32-bit PCM → float32
        data = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    elif sampwidth == 1:
        # 8-bit PCM (unsigned) → float32
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"不支持的采样宽度: {sampwidth} bytes")

    if n_channels > 1:
        data = data.reshape(-1, n_channels).mean(axis=1)

    return data


def format_srt_time(seconds):
    """秒 → SRT 时间格式 HH:MM:SS,mmm"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_txt_time(seconds):
    """秒 → 可读时间 MM:SS"""
    m = int(seconds // 60)
    s = int(seconds % 60)
    return f"{m:02d}:{s:02d}"


def load_marks(m4a_path):
    """加载同目录的 marks.json，返回 marks 列表。"""
    marks_file = os.path.splitext(m4a_path)[0] + ".marks.json"
    if os.path.isfile(marks_file):
        try:
            with open(marks_file, "r", encoding="utf-8") as f:
                marks = json.load(f)
            if isinstance(marks, list):
                print(f"[INFO] 加载 {len(marks)} 个标记点: {marks_file}")
                return marks
        except Exception as e:
            print(f"[WARN] 读取标记点失败: {e}", file=sys.stderr)
    return []


def transcribe(m4a_path, model_name="small", language="zh", output_dir=None):
    """转写主流程。返回 dict 或 None。"""
    if not os.path.isfile(m4a_path):
        print(f"[ERROR] 文件不存在: {m4a_path}", file=sys.stderr)
        return None

    basename = os.path.splitext(os.path.basename(m4a_path))[0]
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
    else:
        output_dir = os.path.dirname(m4a_path) or "."

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        print("[ERROR] 未找到 ffmpeg，请安装: winget install Gyan.FFmpeg", file=sys.stderr)
        return None

    # 1. 提取音频为 16kHz 单声道 WAV
    audio_wav = os.path.join(tempfile.gettempdir(), "_vc_whisper.wav")
    print("[INFO] 提取音频 (16kHz mono WAV)...")
    r = subprocess.run(
        [ffmpeg, "-y", "-i", m4a_path, "-vn",
         "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", audio_wav],
        capture_output=True, timeout=600,
        encoding="utf-8", errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    if r.returncode != 0:
        print(f"[ERROR] 音频提取失败: {r.stderr[-500:]}", file=sys.stderr)
        return None

    # 2. 加载模型并转写
    WhisperModel = ensure_faster_whisper()
    print(f"[INFO] 加载模型: {model_name} (device=cpu, compute_type=int8)")
    model = WhisperModel(model_name, device="cpu", compute_type="int8")

    # 读取 WAV 为 numpy 数组，绕过 av 依赖（避免 av 版本不兼容）
    print("[INFO] 读取音频为 numpy 数组...")
    audio_array = load_wav_as_array(audio_wav)

    kwargs = {"initial_prompt": INITIAL_PROMPT, "vad_filter": True}
    if language:
        kwargs["language"] = language

    print(f"[INFO] 开始转写（语言={language or '自动检测'}）...")
    segments_iter, info = model.transcribe(audio_array, **kwargs)
    detected_lang = getattr(info, "language", "unknown")
    print(f"[INFO] 检测语言: {detected_lang}")

    # 收集所有 segments（生成器只能遍历一次）
    all_segments = []
    for seg in segments_iter:
        text = seg.text.strip()
        if text:
            all_segments.append({
                "start": seg.start,
                "end": seg.end,
                "text": text,
            })

    if not all_segments:
        print("[WARN] 未识别到任何语音内容", file=sys.stderr)
        try:
            os.remove(audio_wav)
        except OSError:
            pass
        return None

    total_duration = all_segments[-1]["end"]
    print(f"[INFO] 转写完成: {len(all_segments)} 条, 总时长 {format_txt_time(total_duration)}")

    # 3. 加载标记点
    marks = load_marks(m4a_path)

    # 4. 写 SRT（标记点作为锚点行插入）
    srt_path = os.path.join(output_dir, f"{basename}.srt")
    _write_srt(srt_path, all_segments, marks)

    # 5. 写 TXT（标记点作为分隔线插入）
    txt_path = os.path.join(output_dir, f"{basename}.txt")
    _write_txt(txt_path, all_segments, marks)

    # 6. 清理临时音频
    try:
        os.remove(audio_wav)
    except OSError:
        pass

    # 7. 输出摘要
    print(f"\n{'='*50}")
    print(f"[DONE] 转写完成")
    print(f"  SRT:  {srt_path}")
    print(f"  TXT:  {txt_path}")
    print(f"  条数: {len(all_segments)}")
    print(f"  时长: {format_txt_time(total_duration)}")
    if marks:
        print(f"  标记: {len(marks)} 个")
        for i, m in enumerate(marks):
            note = m.get("note", "") or "(空)"
            print(f"    #{i+1} @ {format_txt_time(m['t'])} — {note}")
    print(f"  纪要.md: 由 Agent 读取 .txt 后按四段模板生成")
    print(f"{'='*50}")

    return {
        "srt": srt_path,
        "txt": txt_path,
        "segments": len(all_segments),
        "duration": total_duration,
        "marks": marks,
    }


def _write_srt(srt_path, segments, marks):
    """写 SRT 文件，标记点作为独立锚点行插入。"""
    idx = 1
    mark_idx = 0
    with open(srt_path, "w", encoding="utf-8") as f:
        for seg in segments:
            # 在当前 segment 前插入所有时间戳 <= seg.start 的标记点
            while mark_idx < len(marks) and marks[mark_idx]["t"] <= seg["start"] + 0.5:
                m = marks[mark_idx]
                note = m.get("note", "")
                label = f"【标记#{mark_idx+1}】"
                if note:
                    label += f" {note}"
                f.write(f"{idx}\n")
                f.write(f"{format_srt_time(m['t'])} --> {format_srt_time(seg['start'])}\n")
                f.write(f"{label}\n\n")
                idx += 1
                mark_idx += 1

            f.write(f"{idx}\n")
            f.write(f"{format_srt_time(seg['start'])} --> {format_srt_time(seg['end'])}\n")
            f.write(f"{seg['text']}\n\n")
            idx += 1

        # 尾部剩余标记点
        last_end = segments[-1]["end"] if segments else 0.0
        while mark_idx < len(marks):
            m = marks[mark_idx]
            note = m.get("note", "")
            label = f"【标记#{mark_idx+1}】"
            if note:
                label += f" {note}"
            f.write(f"{idx}\n")
            f.write(f"{format_srt_time(m['t'])} --> {format_srt_time(last_end)}\n")
            f.write(f"{label}\n\n")
            idx += 1
            mark_idx += 1


def _write_txt(txt_path, segments, marks):
    """写纯文本文件，标记点作为分隔线插入。"""
    sep = "=" * 50
    mark_idx = 0
    with open(txt_path, "w", encoding="utf-8") as f:
        for seg in segments:
            while mark_idx < len(marks) and marks[mark_idx]["t"] <= seg["start"] + 0.5:
                m = marks[mark_idx]
                note = m.get("note", "")
                ts = format_txt_time(m["t"])
                if note:
                    f.write(f"\n{sep}\n[标记#{mark_idx+1} @ {ts}] {note}\n{sep}\n\n")
                else:
                    f.write(f"\n{sep}\n[标记#{mark_idx+1} @ {ts}]\n{sep}\n\n")
                mark_idx += 1
            f.write(seg["text"] + "\n")

        while mark_idx < len(marks):
            m = marks[mark_idx]
            note = m.get("note", "")
            ts = format_txt_time(m["t"])
            if note:
                f.write(f"\n{sep}\n[标记#{mark_idx+1} @ {ts}] {note}\n{sep}\n\n")
            else:
                f.write(f"\n{sep}\n[标记#{mark_idx+1} @ {ts}]\n{sep}\n\n")
            mark_idx += 1


def main():
    parser = argparse.ArgumentParser(
        description="录音转写 (.m4a → .srt + .txt)，使用 faster-whisper"
    )
    parser.add_argument("m4a", help="录音文件路径（悬浮球产出的 .m4a）")
    parser.add_argument("--model", default="small",
                        help="faster-whisper 模型: tiny/base/small/medium/large (默认 small)")
    parser.add_argument("--language", default="zh",
                        help="语言代码: zh/en/ja 等 (默认 zh，设为 auto 自动检测)")
    parser.add_argument("--output", default=None,
                        help="输出目录 (默认与录音文件同目录)")
    args = parser.parse_args()

    lang = args.language if args.language != "auto" else None
    result = transcribe(args.m4a, args.model, lang, args.output)
    if result is None:
        sys.exit(1)


if __name__ == "__main__":
    main()