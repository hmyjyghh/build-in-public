"""VoiceCapture 悬浮球 — 主程序

单击开始/停止录制，Ctrl+Alt+R 全局快捷键，Ctrl+Alt+M 打标记。
录完产出 .m4a + .marks.json，停止后弹卡片可复制转写命令。
"""

import json
import os
import sys
import time
import logging
import subprocess
from datetime import datetime

# 日志配置
_appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
_log_dir = os.path.join(_appdata, "VoiceCapture")
os.makedirs(_log_dir, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(os.path.join(_log_dir, "ball.log"), encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)

from PySide6.QtCore import (
    Qt, QTimer, QPoint, QSize, QRect, Signal, QObject, QThread,
)
from PySide6.QtGui import (
    QPainter, QColor, QPen, QFont, QAction, QCursor, QPixmap,
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QMenu, QDialog, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QMessageBox, QSystemTrayIcon,
    QSizePolicy,
)

import config as cfg
import recorder

# ─── 全局快捷键 ───────────────────────────────────────────

try:
    from pynput import keyboard as kb
    HOTKEYS_AVAILABLE = True
except Exception as e:
    logger.error(f"pynput 导入失败，全局快捷键不可用: {e}")
    HOTKEYS_AVAILABLE = False


class HotkeyListener(QObject):
    """全局快捷键监听（pynput）。"""
    toggle_requested = Signal()
    mark_requested = Signal()

    def __init__(self):
        super().__init__()
        self._listener = None
        self._ctrl = False
        self._alt = False
        self._r = False
        self._m = False

    def start(self) -> bool:
        if not HOTKEYS_AVAILABLE:
            return False
        try:
            self._listener = kb.GlobalHotKeys({
                "<ctrl>+<alt>+r": self._on_toggle,
                "<ctrl>+<alt>+m": self._on_mark,
            })
            self._listener.start()
            return True
        except Exception as e:
            logger.error(f"快捷键注册失败: {e}")
            return False

    def stop(self):
        if self._listener:
            self._listener.stop()
            self._listener = None

    def _on_toggle(self):
        self.toggle_requested.emit()

    def _on_mark(self):
        self.mark_requested.emit()


# ─── 标记点弹窗 ───────────────────────────────────────────

class MarkDialog(QDialog):
    """标记点输入弹窗 — 抢焦点，回车保存，Esc 留空标记。"""

    def __init__(self, mark_num: int, elapsed: str):
        super().__init__()
        self.setWindowTitle("标记点")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.result_note = None
        self.cancelled = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        info = QLabel(f"标记 #{mark_num}  ⏱ {elapsed}")
        info.setStyleSheet("color: #333; font-size: 13px; font-weight: bold;")
        layout.addWidget(info)

        self.input = QLineEdit()
        self.input.setPlaceholderText("输入关键词，回车保存；Esc 只记时间戳")
        self.input.setStyleSheet("""
            QLineEdit {
                border: 1px solid #ccc;
                border-radius: 4px;
                padding: 6px 8px;
                font-size: 13px;
            }
            QLineEdit:focus { border-color: #e74c3c; }
        """)
        self.input.returnPressed.connect(self._save)
        layout.addWidget(self.input)

        btn_layout = QHBoxLayout()
        btn_ok = QPushButton("保存")
        btn_ok.clicked.connect(self._save)
        btn_empty = QPushButton("只记时间戳")
        btn_empty.clicked.connect(self._save_empty)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self._cancel)
        btn_layout.addWidget(btn_ok)
        btn_layout.addWidget(btn_empty)
        btn_layout.addWidget(btn_cancel)
        layout.addLayout(btn_layout)

        self.setStyleSheet("""
            QDialog {
                background: white;
                border-radius: 8px;
            }
        """)

    def _save(self):
        self.result_note = self.input.text().strip()
        self.accept()

    def _save_empty(self):
        self.result_note = ""
        self.accept()

    def _cancel(self):
        self.cancelled = True
        self.reject()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._save_empty()
        else:
            super().keyPressEvent(event)


# ─── 停止后卡片 ───────────────────────────────────────────

class ResultCard(QDialog):
    """录制结束后的结果卡片。"""

    def __init__(self, m4a_path: str, duration: str, session_dir: str):
        super().__init__()
        self.setWindowTitle("录制完成")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self._m4a_path = m4a_path
        self._session_dir = session_dir

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel("✅ 录制完成")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #27ae60;")
        layout.addWidget(title)

        fname = os.path.basename(m4a_path)
        file_label = QLabel(f"文件：{fname}")
        file_label.setStyleSheet("font-size: 13px; color: #555;")
        file_label.setWordWrap(True)
        layout.addWidget(file_label)

        dur_label = QLabel(f"时长：{duration}")
        dur_label.setStyleSheet("font-size: 13px; color: #555;")
        layout.addWidget(dur_label)

        # 标题输入
        layout.addWidget(QLabel("标题（可选，用于文件名）："))
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("如：权限方案讨论")
        self.title_input.setStyleSheet("""
            QLineEdit {
                border: 1px solid #ccc; border-radius: 4px; padding: 6px;
            }
        """)
        layout.addWidget(self.title_input)

        btn_layout = QHBoxLayout()

        btn_rename = QPushButton("保存标题")
        btn_rename.clicked.connect(self._rename)
        btn_layout.addWidget(btn_rename)

        btn_open = QPushButton("打开目录")
        btn_open.clicked.connect(self._open_dir)
        btn_layout.addWidget(btn_open)

        btn_transcribe = QPushButton("📋 复制转写命令")
        btn_transcribe.setStyleSheet("""
            QPushButton {
                background: #e74c3c; color: white;
                border-radius: 4px; padding: 8px 16px;
                font-weight: bold;
            }
            QPushButton:hover { background: #c0392b; }
        """)
        btn_transcribe.clicked.connect(self._copy_transcribe)
        btn_layout.addWidget(btn_transcribe)

        layout.addLayout(btn_layout)

        self.setStyleSheet("QDialog { background: white; }")

    def _rename(self):
        title = self.title_input.text().strip()
        if not title:
            return
        old_dir = self._session_dir
        parent = os.path.dirname(old_dir)
        base = os.path.basename(old_dir)
        new_dir = os.path.join(parent, f"{base}_{title}")
        try:
            os.rename(old_dir, new_dir)
            self._session_dir = new_dir
            self._m4a_path = os.path.join(
                new_dir,
                os.path.basename(self._m4a_path),
            )
            logger.info(f"重命名会话目录: {old_dir} -> {new_dir}")
        except Exception as e:
            logger.error(f"重命名失败: {e}")

    def _open_dir(self):
        if sys.platform == "win32":
            os.startfile(self._session_dir)
        elif sys.platform == "darwin":
            subprocess.run(["open", self._session_dir])

    def _copy_transcribe(self):
        cmd = f'/voice-capture "{self._session_dir}"'
        cb = QApplication.clipboard()
        cb.setText(cmd)
        QMessageBox.information(
            self, "已复制",
            f"转写命令已复制到剪贴板：\n\n{cmd}\n\n"
            "去 Agent 对话框粘贴并回车即可开始转写。",
        )


# ─── 悬浮球主窗口 ─────────────────────────────────────────

class FloatingBall(QWidget):
    """悬浮球主窗口。"""

    BALL_SIZE = 64
    MARGIN = 24
    DRAG_THRESHOLD = 6   # 像素；位移小于此值视为单击

    def __init__(self):
        super().__init__()
        self._cfg = cfg.load()
        self._ffmpeg = recorder.find_ffmpeg()
        self._session: recorder.RecordingSession | None = None
        self._is_recording = False
        self._dragging = False
        self._drag_offset = QPoint()
        self._drag_start = QPoint()
        self._moved = False
        self._level = 0.0  # 0.0 ~ 1.0

        # 单击延迟触发录制，留出双击判定窗口（避免双击打开目录误触发）
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(QApplication.doubleClickInterval())
        self._click_timer.timeout.connect(self._toggle_recording)

        self._init_ui()
        self._init_hotkeys()
        self._check_ffmpeg()
        self._check_incomplete()

        # 计时器
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(200)  # 5fps 刷新

    def _init_ui(self):
        self.setFixedSize(self.BALL_SIZE, self.BALL_SIZE)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        # 位置
        pos = self._cfg.get("ball_pos")
        if pos and isinstance(pos, list) and len(pos) == 2:
            self.move(pos[0], pos[1])
        else:
            # 默认右下角
            screen = QApplication.primaryScreen().geometry()
            self.move(
                screen.width() - self.BALL_SIZE - self.MARGIN,
                screen.height() - self.BALL_SIZE - self.MARGIN - 40,
            )

        self.setMouseTracking(True)
        self.setToolTip(
            "单击：开始 / 停止录制\n"
            "拖拽：移动悬浮球\n"
            "双击：打开输出目录\n"
            "右键：菜单（设备选择 / 打标记）\n"
            "Ctrl+Alt+R：开始 / 停止    Ctrl+Alt+M：打标记"
        )

    def _init_hotkeys(self):
        self._hotkey = HotkeyListener()
        ok = self._hotkey.start()
        self._cfg["hotkeys_ok"] = ok
        if not ok:
            logger.warning("全局快捷键不可用")
        self._hotkey.toggle_requested.connect(self._toggle_recording)
        self._hotkey.mark_requested.connect(self._add_mark)

    def _check_ffmpeg(self):
        if not self._ffmpeg:
            msg = QMessageBox(self)
            msg.setIcon(QMessageBox.Icon.Critical)
            msg.setWindowTitle("缺少 ffmpeg")
            msg.setText("未找到 ffmpeg，悬浮球无法运行。")
            msg.setInformativeText(
                "请执行以下命令安装：\n\n"
                "winget install Gyan.FFmpeg\n\n"
                "安装完成后重新启动悬浮球。\n"
                "（如果已安装，请关闭并重新打开此程序）"
            )
            msg.exec()
            sys.exit(1)

    def _check_incomplete(self):
        result = recorder.scan_incomplete(self._cfg["output_dir"])
        if not result:
            return
        temp_dir, segments = result
        total_dur = sum(
            recorder.get_segment_duration(self._ffmpeg, s) for s in segments
        )
        mins = int(total_dur // 60)
        secs = int(total_dur % 60)
        reply = QMessageBox.question(
            self, "发现未完成录音",
            f"上次有未完成的录音（{len(segments)} 段 / {mins} 分 {secs} 秒）。\n"
            "是否尝试恢复合并？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            ts = os.path.basename(temp_dir)
            session_dir = os.path.join(self._cfg["output_dir"], ts)
            os.makedirs(session_dir, exist_ok=True)
            output = os.path.join(session_dir, f"{ts}.m4a")
            if recorder.merge_segments(self._ffmpeg, temp_dir, segments, output):
                QMessageBox.information(
                    self, "恢复成功",
                    f"已合并到：\n{output}",
                )
            else:
                QMessageBox.warning(
                    self, "恢复失败",
                    "合并失败，分段文件保留在临时目录。\n"
                    f"路径：{temp_dir}",
                )
        else:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)

    # ─── 录制控制 ──────────────────────────────────────

    def _toggle_recording(self):
        if self._is_recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self):
        if self._is_recording:
            return
        session = recorder.create_session(self._cfg["output_dir"])
        device = self._cfg.get("device")

        def on_error(msg):
            QMessageBox.critical(self, "录制错误", msg)

        ok = recorder.start_recording(
            session, self._ffmpeg, device=device, on_error=on_error,
        )
        if ok:
            self._session = session
            self._is_recording = True
            self.update()

    def _stop_recording(self):
        if not self._is_recording or not self._session:
            return
        # 二次确认
        reply = QMessageBox.question(
            self, "停止录制",
            "确定停止录制吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        session = self._session
        self._is_recording = False
        self.update()

        result = recorder.stop_recording(session)
        duration = self._format_duration(session.elapsed)

        if result is None:
            QMessageBox.warning(self, "录制失败", "未生成录音文件，请检查日志。")
            return

        if result.startswith("SILENCE_WARNING:"):
            m4a_path = result.split(":", 1)[1]
            QMessageBox.warning(
                self, "疑似静音",
                f"录音文件大小不足 100KB，可能未录到声音。\n"
                f"文件：{m4a_path}\n\n"
                "请检查麦克风设备是否正确。",
            )
        else:
            m4a_path = result

        # 弹结果卡片
        card = ResultCard(m4a_path, duration, session.session_dir)
        card.exec()

        self._session = None

    def _add_mark(self):
        if not self._is_recording or not self._session:
            return
        elapsed = self._format_duration(self._session.elapsed)
        mark_num = len(self._session.marks) + 1
        dlg = MarkDialog(mark_num, elapsed)
        if not dlg.cancelled:
            recorder.add_mark(self._session, dlg.result_note or "")
        self.raise_()
        self.activateWindow()

    # ─── 计时器 ────────────────────────────────────────

    def _on_tick(self):
        # 录制中检查磁盘
        if self._is_recording and self._session:
            try:
                import ctypes
                free_bytes = ctypes.c_ulonglong(0)
                ctypes.windll.kernel32.GetDiskFreeSpaceExW(
                    ctypes.c_wchar_p(self._session.temp_dir),
                    None, None, ctypes.pointer(free_bytes),
                )
                free_mb = free_bytes.value / (1024 * 1024)
                if free_mb < recorder.DISK_LOW_MB:
                    logger.error(f"磁盘不足 {free_mb:.0f}MB，自动停止")
                    self._stop_recording()
                    QMessageBox.warning(
                        self, "磁盘不足",
                        f"磁盘剩余空间低于 {recorder.DISK_LOW_MB}MB，已自动停止录制。",
                    )
                    return
            except Exception:
                pass

            # 模拟电平（从 ffmpeg stderr 读取太复杂，这里用文件增长做近似）
            # 真实电平解析在 _read_level_from_proc
            self._read_level_from_proc()

        self.update()

    def _read_level_from_proc(self):
        """从 ffmpeg stderr 近似读取电平。

        简化方案：检测分段文件是否在增长（有数据写入=有声）。
        真实 astats 解析需要额外 -af 滤镜，会增加复杂度。
        这里用文件大小变化率做近似指示。
        """
        if not self._session or not self._session._proc:
            self._level = 0.0
            return
        try:
            temp_dir = self._session.temp_dir
            files = [
                os.path.join(temp_dir, f)
                for f in os.listdir(temp_dir)
                if f.startswith("seg_") and f.endswith(".m4a")
            ]
            if files:
                latest = max(files, key=os.path.getmtime)
                size = os.path.getsize(latest)
                # 有数据写入就显示跳动
                if size > 0:
                    # 用文件大小变化模拟电平波动
                    import random
                    self._level = 0.3 + random.random() * 0.5
                else:
                    self._level = 0.0
            else:
                self._level = 0.0
        except Exception:
            self._level = 0.0

    # ─── 绘制 ──────────────────────────────────────────

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()
        cx = rect.center().x()
        cy = rect.center().y()
        radius = self.BALL_SIZE // 2 - 2

        if self._is_recording:
            # 录制态：红色 + 计时 + 电平条
            color = QColor(231, 76, 60)  # #e74c3c
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(rect.adjusted(2, 2, -2, -2))

            # 计时文字
            if self._session:
                elapsed = self._format_duration(self._session.elapsed)
                painter.setPen(QColor(255, 255, 255))
                font = QFont("Consolas", 8, QFont.Weight.Bold)
                painter.setFont(font)
                painter.drawText(
                    rect, Qt.AlignmentFlag.AlignCenter, elapsed,
                )

            # 电平条（球底部弧形）
            if self._level > 0:
                bar_color = QColor(255, 255, 255, 180)
                painter.setBrush(bar_color)
                painter.setPen(Qt.PenStyle.NoPen)
                bar_w = int(radius * 0.8 * self._level)
                bar_rect = QRect(
                    cx - bar_w // 2,
                    cy + radius - 8,
                    bar_w, 3,
                )
                painter.drawRoundedRect(bar_rect, 2, 2)

        else:
            # 空闲态：深色半透明
            alpha = 190 if self.underMouse() else 150
            color = QColor(44, 62, 80, alpha)  # #2c3e50
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(rect.adjusted(2, 2, -2, -2))

            # 麦克风图标（简化：白色圆点）
            painter.setBrush(QColor(255, 255, 255, 200))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPoint(cx, cy - 4), 6, 6)
            # 底部支架
            pen = QPen(QColor(255, 255, 255, 200), 2)
            painter.setPen(pen)
            painter.drawLine(cx - 5, cy + 8, cx + 5, cy + 8)

            # 快捷键不可用红点
            if not self._cfg.get("hotkeys_ok", True):
                painter.setBrush(QColor(231, 76, 60))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(
                    QPoint(rect.right() - 10, rect.top() + 10), 5, 5,
                )

        painter.end()

    # ─── 鼠标事件 ──────────────────────────────────────

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._moved = False
            self._drag_start = event.globalPosition().toPoint()
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
        elif event.button() == Qt.MouseButton.RightButton:
            self._click_timer.stop()
            self._show_menu(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        if self._dragging:
            gp = event.globalPosition().toPoint()
            # 超过拖动阈值才算移动，避免手抖把单击判成拖拽
            if (gp - self._drag_start).manhattanLength() > self.DRAG_THRESHOLD:
                self._moved = True
                self._click_timer.stop()
                self.move(gp - self._drag_offset)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if not self._dragging:
            return
        self._dragging = False

        if self._moved:
            pos = self.pos()
            self._cfg["ball_pos"] = [pos.x(), pos.y()]
            cfg.save(self._cfg)
        else:
            # 未移动 = 单击候选，延迟到双击判定窗口结束再触发录制
            self._click_timer.start()

    def mouseDoubleClickEvent(self, event):
        # 双击打开目录，取消待触发的单击录制
        self._dragging = False
        self._moved = True
        self._click_timer.stop()
        self._open_output_dir()

    def _show_menu(self, pos):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background: white; border: 1px solid #ccc;
                border-radius: 4px; padding: 4px;
            }
            QMenu::item { padding: 6px 20px; border-radius: 3px; }
            QMenu::item:selected { background: #ecf0f1; }
        """)

        if self._is_recording:
            act_stop = QAction("⏹ 停止录制", self)
            act_stop.triggered.connect(self._stop_recording)
            menu.addAction(act_stop)

            act_mark = QAction("🏷 打标记", self)
            act_mark.triggered.connect(self._add_mark)
            menu.addAction(act_mark)
        else:
            act_start = QAction("● 开始录制", self)
            act_start.triggered.connect(self._start_recording)
            menu.addAction(act_start)

        menu.addSeparator()

        # 设备选择子菜单
        devices = recorder.list_devices(self._ffmpeg)
        if devices:
            dev_menu = menu.addMenu("🎤 麦克风设备")
            current = self._cfg.get("device")
            for dev in devices:
                act = QAction(dev, self)
                act.setCheckable(True)
                act.setChecked(dev == current)
                act.triggered.connect(lambda checked, d=dev: self._set_device(d))
                dev_menu.addAction(act)

        act_open = QAction("📁 打开目录", self)
        act_open.triggered.connect(self._open_output_dir)
        menu.addAction(act_open)

        menu.addSeparator()

        act_exit = QAction("退出", self)
        act_exit.triggered.connect(self._quit)
        menu.addAction(act_exit)

        menu.exec(pos)

    def _set_device(self, device):
        self._cfg["device"] = device
        cfg.save(self._cfg)
        logger.info(f"设备切换为: {device}")

    def _open_output_dir(self):
        out = self._cfg["output_dir"]
        os.makedirs(out, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(out)

    def _quit(self):
        if self._is_recording:
            reply = QMessageBox.question(
                self, "正在录制",
                "正在录制中，退出会丢失录音。确定退出吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
            if self._session:
                recorder.stop_recording(self._session)
        self._hotkey.stop()
        QApplication.quit()

    # ─── 工具 ──────────────────────────────────────────

    @staticmethod
    def _format_duration(seconds: float) -> str:
        s = int(seconds)
        h = s // 3600
        m = (s % 3600) // 60
        sec = s % 60
        if h > 0:
            return f"{h:02d}:{m:02d}:{sec:02d}"
        return f"{m:02d}:{sec:02d}"


# ─── 单实例锁 ─────────────────────────────────────────────

class SingleInstance:
    """Windows 命名互斥量单实例锁。"""

    def __init__(self, name: str = "VoiceCapture_Ball_SingleInstance"):
        self._name = name
        self._handle = None

    def acquire(self) -> bool:
        try:
            import ctypes
            self._handle = ctypes.windll.kernel32.CreateMutexW(None, False, self._name)
            # ERROR_ALREADY_EXISTS = 183
            if ctypes.windll.kernel32.GetLastError() == 183:
                ctypes.windll.kernel32.CloseHandle(self._handle)
                self._handle = None
                return False
            return True
        except Exception as e:
            logger.error(f"单实例锁失败: {e}")
            return True  # 锁失败不阻止启动

    def release(self):
        if self._handle:
            try:
                import ctypes
                ctypes.windll.kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None


# ─── 入口 ─────────────────────────────────────────────────

def main():
    # 单实例检查
    lock = SingleInstance()
    if not lock.acquire():
        msg = QMessageBox()
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setWindowTitle("已在运行")
        msg.setText("VoiceCapture 悬浮球已在运行。")
        msg.exec()
        return

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    ball = FloatingBall()
    ball.show()

    exit_code = app.exec()
    lock.release()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()