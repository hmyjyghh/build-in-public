#!/usr/bin/env python3
"""学习状态管理脚本

为 mp4-subtitle-extractor 技能提供状态记录和学习观察功能。

用法:
  python3 learning_manager.py read              # 读取当前状态
  python3 learning_manager.py record [options]   # 记录一次使用结果
  python3 learning_manager.py correction [opts]  # 记录用户纠正
  python3 learning_manager.py review             # 触发周期复盘报告
  python3 learning_manager.py apply <desc>       # 记录已应用的改进
  python3 learning_manager.py reject <reason>    # 记录被拒绝的学习项
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone, timedelta

# 状态文件路径：技能目录下的 state/learning_state.json
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
STATE_DIR = os.path.join(SKILL_DIR, "state")
STATE_FILE = os.path.join(STATE_DIR, "learning_state.json")

REVIEW_INTERVAL = 5  # 每 5 次成功使用触发复盘

TZ_CST = timezone(timedelta(hours=8))


def now_iso():
    return datetime.now(TZ_CST).isoformat(timespec="seconds")


def load_state() -> dict:
    if not os.path.isfile(STATE_FILE):
        return {
            "usage_count": 0,
            "success_count": 0,
            "failure_count": 0,
            "last_reviewed_at": None,
            "observed_failures": [],
            "user_corrections": [],
            "candidate_improvements": [],
            "applied_patches": [],
            "rejected_learning_items": [],
        }
    with open(STATE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_state(state: dict):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def cmd_read(_args):
    state = load_state()
    print(json.dumps(state, ensure_ascii=False, indent=2))
    return 0


def cmd_record(args):
    state = load_state()
    state["usage_count"] += 1

    entry = {
        "timestamp": now_iso(),
        "outcome": args.outcome,
        "source": args.source,
    }

    if args.outcome == "success":
        state["success_count"] += 1
        if args.model:
            entry["model"] = args.model
        if args.language:
            entry["language"] = args.language
        if args.entries is not None:
            entry["entries"] = args.entries
        if args.duration is not None:
            entry["duration_sec"] = args.duration

    elif args.outcome == "failure":
        state["failure_count"] += 1
        entry["error"] = args.error or "未知错误"
        entry["stage"] = args.stage or "unknown"
        # 记录到 observed_failures
        failure_record = {
            "timestamp": now_iso(),
            "error": args.error or "未知错误",
            "stage": args.stage or "unknown",
            "source": args.source,
        }
        state["observed_failures"].append(failure_record)
        # 只保留最近 20 条失败记录
        state["observed_failures"] = state["observed_failures"][-20:]

    # 判断是否到达复盘节点
    review_due = (
        state["success_count"] > 0
        and state["success_count"] % REVIEW_INTERVAL == 0
    )

    save_state(state)

    result = {
        "action": "recorded",
        "entry": entry,
        "usage_count": state["usage_count"],
        "review_due": review_due,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))

    if review_due:
        print("\n[LEARNING] 已达到周期复盘节点，建议执行 review 命令", file=sys.stderr)

    return 0


def cmd_correction(args):
    state = load_state()
    record = {
        "timestamp": now_iso(),
        "description": args.description,
        "context": args.context or "",
    }
    state["user_corrections"].append(record)
    state["user_corrections"] = state["user_corrections"][-20:]
    save_state(state)

    result = {"action": "correction_recorded", "total_corrections": len(state["user_corrections"])}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_review(_args):
    state = load_state()

    # 分析失败模式
    failure_patterns = {}
    for f in state["observed_failures"]:
        key = f"{f.get('stage', 'unknown')}:{f.get('error', '')[:80]}"
        failure_patterns.setdefault(key, {"count": 0, "examples": []})
        failure_patterns[key]["count"] += 1
        if len(failure_patterns[key]["examples"]) < 3:
            failure_patterns[key]["examples"].append(f)

    # 分析用户纠正模式
    correction_themes = {}
    for c in state["user_corrections"]:
        desc = c.get("description", "")[:80]
        correction_themes.setdefault(desc, {"count": 0})
        correction_themes[desc]["count"] += 1

    # 生成报告
    report = {
        "review_timestamp": now_iso(),
        "usage_count": state["usage_count"],
        "success_count": state["success_count"],
        "failure_count": state["failure_count"],
        "success_rate": (
            round(state["success_count"] / state["usage_count"] * 100, 1)
            if state["usage_count"] > 0
            else 0
        ),
        "failure_patterns": failure_patterns,
        "correction_themes": correction_themes,
        "pending_candidates": len(state["candidate_improvements"]),
        "applied_patches": len(state["applied_patches"]),
    }

    state["last_reviewed_at"] = now_iso()
    save_state(state)

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_apply(args):
    state = load_state()
    record = {
        "timestamp": now_iso(),
        "description": args.description,
    }
    state["applied_patches"].append(record)
    save_state(state)
    print(json.dumps({"action": "patch_applied", "total": len(state["applied_patches"])}, ensure_ascii=False, indent=2))
    return 0


def cmd_reject(args):
    state = load_state()
    record = {
        "timestamp": now_iso(),
        "reason": args.reason,
    }
    state["rejected_learning_items"].append(record)
    save_state(state)
    print(json.dumps({"action": "item_rejected", "total": len(state["rejected_learning_items"])}, ensure_ascii=False, indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser(description="MP4 字幕提取 - 学习状态管理")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("read", help="读取当前学习状态")

    rec = sub.add_parser("record", help="记录一次使用结果")
    rec.add_argument("--outcome", required=True, choices=["success", "failure"])
    rec.add_argument("--source", default="embedded", choices=["embedded", "whisper"])
    rec.add_argument("--error", default=None, help="失败时的错误描述")
    rec.add_argument("--stage", default=None,
                     choices=["ffmpeg_install", "probe", "extract", "whisper_load", "whisper_transcribe"],
                     help="失败发生的阶段")
    rec.add_argument("--model", default=None, help="使用的 Whisper 模型")
    rec.add_argument("--language", default=None, help="语言代码")
    rec.add_argument("--entries", type=int, default=None, help="字幕条数")
    rec.add_argument("--duration", type=float, default=None, help="视频时长（秒）")

    cor = sub.add_parser("correction", help="记录用户纠正")
    cor.add_argument("--description", required=True, help="纠正内容描述")
    cor.add_argument("--context", default=None, help="触发纠正的场景")

    sub.add_parser("review", help="触发周期复盘报告")

    app = sub.add_parser("apply", help="记录已应用的改进")
    app.add_argument("description", help="改进描述")

    rej = sub.add_parser("reject", help="记录被拒绝的学习项")
    rej.add_argument("reason", help="拒绝原因")

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 1

    handlers = {
        "read": cmd_read,
        "record": cmd_record,
        "correction": cmd_correction,
        "review": cmd_review,
        "apply": cmd_apply,
        "reject": cmd_reject,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
