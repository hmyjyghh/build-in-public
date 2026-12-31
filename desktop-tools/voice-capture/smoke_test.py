#!/usr/bin/env python3
"""voice-capture 冒烟测试 — 验证录音→转写全链路

流程:
  1. Windows SAPI 生成中文语音 WAV
  2. ffmpeg 转 m4a
  3. 创建 marks.json
  4. 运行 transcribe.py
  5. 验证 srt/txt 产出

用法:
  python smoke_test.py
"""

import json
import os
import subprocess
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TRANSCRIBE_SCRIPT = os.path.join(
    PROJECT_ROOT, "skills", "voice-capture", "scripts", "transcribe.py"
)
TEST_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_smoke_test")
PYTHON = sys.executable

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def get_ffmpeg():
    """通过 imageio-ffmpeg 获取 ffmpeg 路径。"""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception as e:
        print(f"  [ERROR] imageio-ffmpeg 不可用: {e}")
    return None


def gen_sapi_wav(wav_path):
    """用 Windows SAPI 语音合成生成中文 WAV。"""
    # PowerShell 脚本：调用 System.Speech 生成中文语音
    ps_script = (
        f"Add-Type -AssemblyName System.Speech;"
        f"$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$synth.Rate = 0; $synth.Volume = 100;"
        f"$synth.SetOutputToWaveFile('{wav_path}');"
        f"$synth.Speak("
        f"'大家好，今天我们来讨论一下系统架构设计。"
        f"首先是微服务拆分方案，建议按照业务域进行划分。"
        f"其次是缓存策略，推荐使用多级缓存架构。"
        f"最后是监控方案，需要覆盖全链路埋点。'"
        f");"
        f"$synth.Dispose()"
    )
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True, text=True, timeout=30,
        creationflags=CREATE_NO_WINDOW,
    )
    if r.returncode != 0:
        print(f"  [ERROR] SAPI 失败: {r.stderr}")
        return False
    return os.path.isfile(wav_path)


def main():
    print("=" * 60)
    print("  voice-capture 冒烟测试")
    print("=" * 60)

    # 清理旧测试
    import shutil
    if os.path.isdir(TEST_DIR):
        shutil.rmtree(TEST_DIR, ignore_errors=True)
    os.makedirs(TEST_DIR, exist_ok=True)

    # --- Step 1: SAPI 生成中文语音 WAV ---
    print("\n[1/5] 生成中文测试语音 (SAPI)...")
    wav_path = os.path.join(TEST_DIR, "test_input.wav")
    if not gen_sapi_wav(wav_path):
        print("[FAIL] SAPI 语音生成失败")
        sys.exit(1)
    wav_size = os.path.getsize(wav_path)
    print(f"[OK] WAV: {wav_path} ({wav_size:,} bytes)")

    # --- Step 2: ffmpeg 转 m4a ---
    print("\n[2/5] 转换 WAV -> m4a (ffmpeg)...")
    ffmpeg = get_ffmpeg()
    if not ffmpeg:
        print("[FAIL] 未找到 ffmpeg")
        sys.exit(1)
    print(f"  ffmpeg: {ffmpeg}")
    m4a_path = os.path.join(TEST_DIR, "test_input.m4a")
    r = subprocess.run(
        [ffmpeg, "-y", "-i", wav_path, "-ac", "1", "-ar", "44100",
         "-c:a", "aac", "-b:a", "64k", m4a_path],
        capture_output=True, text=True, timeout=30,
        creationflags=CREATE_NO_WINDOW,
    )
    if r.returncode != 0 or not os.path.isfile(m4a_path):
        print(f"[FAIL] m4a 转换失败: {r.stderr[-300:]}")
        sys.exit(1)
    m4a_size = os.path.getsize(m4a_path)
    print(f"[OK] m4a: {m4a_path} ({m4a_size:,} bytes)")

    # --- Step 3: 创建 marks.json ---
    print("\n[3/5] 创建 marks.json...")
    marks_path = os.path.join(TEST_DIR, "test_input.marks.json")
    marks = [
        {"t": 3, "note": "微服务拆分"},
        {"t": 8, "note": "缓存策略"},
        {"t": 12, "note": ""},
    ]
    with open(marks_path, "w", encoding="utf-8") as f:
        json.dump(marks, f, ensure_ascii=False, indent=2)
    print(f"[OK] marks.json: {marks_path} ({len(marks)} 个标记点)")

    # --- Step 4: 运行 transcribe.py ---
    print("\n[4/5] 运行 transcribe.py...")
    print(f"  python:  {PYTHON}")
    print(f"  script:  {TRANSCRIBE_SCRIPT}")
    print(f"  input:   {m4a_path}")
    print(f"  model:   tiny (快速测试)")
    print()
    r = subprocess.run(
        [PYTHON, TRANSCRIBE_SCRIPT, m4a_path,
         "--model", "tiny", "--language", "zh", "--output", TEST_DIR],
        timeout=300,
    )
    transcribe_exit = r.returncode
    print(f"\n  exit code: {transcribe_exit}")

    # --- Step 5: 验证产出 ---
    print("\n[5/5] 验证产出文件...")
    srt_path = os.path.join(TEST_DIR, "test_input.srt")
    txt_path = os.path.join(TEST_DIR, "test_input.txt")
    all_ok = True

    # SRT
    if os.path.isfile(srt_path):
        with open(srt_path, "r", encoding="utf-8") as f:
            srt_content = f.read()
        srt_lines = len(srt_content.splitlines())
        print(f"[OK] SRT: {srt_path} ({srt_lines} 行)")
        # 检查 SRT 格式
        if srt_content.strip().startswith("1\n") and "-->" in srt_content:
            print("  [OK] SRT 格式正确（序号 + 时间戳）")
        else:
            print("  [WARN] SRT 格式可能异常")
        # 检查标记点
        if "【标记" in srt_content:
            print("  [OK] SRT 包含标记点锚点行")
        else:
            print("  [WARN] SRT 未包含标记点")
    else:
        print(f"[FAIL] SRT 不存在: {srt_path}")
        all_ok = False

    # TXT
    if os.path.isfile(txt_path):
        with open(txt_path, "r", encoding="utf-8") as f:
            txt_content = f.read()
        txt_lines = len(txt_content.splitlines())
        print(f"[OK] TXT: {txt_path} ({txt_lines} 行)")
        if "[标记#" in txt_content:
            print("  [OK] TXT 包含标记点分隔线")
        else:
            print("  [WARN] TXT 未包含标记点分隔线")
        # 预览
        print("  --- TXT 预览（前 15 行）---")
        for line in txt_content.splitlines()[:15]:
            print(f"  | {line}")
    else:
        print(f"[FAIL] TXT 不存在: {txt_path}")
        all_ok = False

    # 总结
    print(f"\n{'=' * 60}")
    if all_ok and transcribe_exit == 0:
        print("[PASS] 冒烟测试通过！")
    else:
        print(f"[FAIL] 冒烟测试未通过 (exit={transcribe_exit}, allOk={all_ok})")
    print(f"测试目录: {TEST_DIR}")
    print("=" * 60)


if __name__ == "__main__":
    main()
