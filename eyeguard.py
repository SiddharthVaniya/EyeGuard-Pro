"""
EyeGuard Pro - Advanced Eye Protection Tool
============================================
Features:
    * System tray icon with live countdown tooltip
    * Daily analytics dashboard (stat cards + 7-day bar chart)
    * Animated circular countdown ring with pulsing glow
    * Eye exercise animation during break (figure-8 lemniscate)
    * Break skip detection (ESC / button logged)
    * Pomodoro mode (25 work / 5 break cycles)
    * Premium dark neon UI (glassmorphism cards, gradient accents)
    * Sound reminders (start + end tones)
    * Performance mode (low CPU: disables animations)

Requirements:
    pip install PyQt5

Run:
    python eyeguard.py
"""

import sys
import os
import math
import sqlite3
import ctypes
import winsound
import threading
from datetime import datetime, timedelta

from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QMessageBox, QSystemTrayIcon, QMenu, QAction, QStackedWidget, QFrame,
    QCheckBox, QSpinBox, QGraphicsDropShadowEffect, QSizePolicy, QScrollArea,
    QGridLayout, QSlider,
)
from PyQt5.QtCore import Qt, QTimer, QPointF, QRectF, pyqtSignal, QSize, QPropertyAnimation, QEasingCurve
from PyQt5.QtGui import (
    QFont, QPainter, QColor, QPen, QBrush, QLinearGradient, QPixmap,
    QIcon, QRadialGradient, QPainterPath, QConicalGradient,
)


# ===============================================================
# CONFIG
# ===============================================================
APP_NAME = "EyeGuard Pro"
DB_NAME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eyeguard.db")

DEFAULT_BREAK_INTERVAL_MIN = 20
DEFAULT_BREAK_DURATION_SEC = 30
POMODORO_WORK_MIN = 25
POMODORO_BREAK_MIN = 5

# Windows constants
HWND_BROADCAST = 0xFFFF
WM_SYSCOMMAND = 0x0112
SC_MONITORPOWER = 0xF170

# Premium neon palette
NEON_CYAN = "#00e5ff"
NEON_CYAN_L = "#67fffd"
NEON_MAGENTA = "#ff2ecb"
NEON_GREEN = "#00ff87"
NEON_YELLOW = "#ffd23f"
NEON_ORANGE = "#ff6b35"
BG_DARK = "#06060e"
BG_PANEL = "#0d0d18"
BG_CARD = "#111122"
BG_CARD_HOVER = "#161630"
BORDER_SUBTLE = "#1a1a30"
BORDER_GLOW = "#1e2a4a"
TXT_DIM = "#555570"
TXT_MID = "#8888a0"
TXT_LIGHT = "#d8d8e8"
TXT_WHITE = "#f0f0ff"


# ===============================================================
# DATABASE
# ===============================================================
def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS breaks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            start_time TEXT,
            duration INTEGER,
            completed INTEGER DEFAULT 1,
            mode TEXT DEFAULT 'normal'
        )
    """)
    conn.commit()
    conn.close()


def log_break(duration, completed=True, mode="normal"):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute(
        "INSERT INTO breaks (start_time, duration, completed, mode) VALUES (?, ?, ?, ?)",
        (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(duration), int(completed), mode),
    )
    conn.commit()
    conn.close()


def fetch_last_days(days=7):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    since = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d 00:00:00")
    c.execute(
        """SELECT substr(start_time,1,10) AS d,
                  SUM(CASE WHEN completed=1 THEN 1 ELSE 0 END),
                  SUM(CASE WHEN completed=0 THEN 1 ELSE 0 END)
           FROM breaks WHERE start_time >= ?
           GROUP BY d ORDER BY d ASC""",
        (since,),
    )
    rows = {r[0]: (r[1] or 0, r[2] or 0) for r in c.fetchall()}
    conn.close()
    result = []
    for i in range(days):
        d = (datetime.now() - timedelta(days=days - 1 - i)).strftime("%Y-%m-%d")
        comp, skip = rows.get(d, (0, 0))
        result.append((d, comp, skip))
    return result


def fetch_today_summary():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d")
    c.execute(
        """SELECT COUNT(*),
                  SUM(CASE WHEN completed=1 THEN 1 ELSE 0 END),
                  SUM(CASE WHEN completed=0 THEN 1 ELSE 0 END),
                  SUM(duration)
           FROM breaks WHERE start_time LIKE ?""",
        (today + "%",),
    )
    total, comp, skip, dur = c.fetchone()
    conn.close()
    return {
        "total": total or 0,
        "completed": comp or 0,
        "skipped": skip or 0,
        "duration": dur or 0,
    }


# ===============================================================
# WINDOWS HELPERS
# ===============================================================
def minimize_all_windows():
    try:
        ctypes.windll.user32.keybd_event(0x5B, 0, 0, 0)
        ctypes.windll.user32.keybd_event(0x4D, 0, 0, 0)
        ctypes.windll.user32.keybd_event(0x4D, 0, 2, 0)
        ctypes.windll.user32.keybd_event(0x5B, 0, 2, 0)
    except Exception:
        pass


def play_sound_async(kind="start"):
    def _play():
        try:
            if kind == "start":
                winsound.Beep(880, 150)
                winsound.Beep(1320, 180)
            else:
                winsound.Beep(1320, 120)
                winsound.Beep(880, 160)
        except Exception:
            pass
    threading.Thread(target=_play, daemon=True).start()


# ===============================================================
# HELPER: add neon glow drop shadow
# ===============================================================
def neon_glow(widget, color=NEON_CYAN, radius=30):
    eff = QGraphicsDropShadowEffect()
    eff.setColor(QColor(color))
    eff.setBlurRadius(radius)
    eff.setOffset(0, 0)
    widget.setGraphicsEffect(eff)
    return eff


# ===============================================================
# ICON (load from logo.png)
# ===============================================================
def make_eye_icon(size=64):
    logo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")
    if os.path.exists(logo_path):
        pix = QPixmap(logo_path)
        if not pix.isNull():
            return QIcon(pix.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    # fallback to procedural if logo not found
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    cx, cy = size // 2, size // 2

    grad = QRadialGradient(float(cx), float(cy), float(size // 2))
    grad.setColorAt(0.0, QColor(0, 229, 255, 200))
    grad.setColorAt(0.55, QColor(0, 229, 255, 50))
    grad.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.setBrush(QBrush(grad))
    p.setPen(Qt.NoPen)
    p.drawEllipse(2, size // 4, size - 4, size // 2)

    p.setBrush(QColor(NEON_MAGENTA))
    p.setPen(QPen(QColor("#fff"), 1))
    r = size * 0.18
    p.drawEllipse(QPointF(float(cx), float(cy)), r, r)

    p.setBrush(QColor("#000"))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(float(cx), float(cy)), r * 0.45, r * 0.45)
    p.end()
    return QIcon(pix)


def make_tray_icon_with_time(minutes, seconds, size=64):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)

    grad = QRadialGradient(float(size // 2), float(size // 2), float(size // 2))
    grad.setColorAt(0, QColor(0, 229, 255, 180))
    grad.setColorAt(0.7, QColor(0, 50, 70, 120))
    grad.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.setBrush(QBrush(grad))
    p.setPen(Qt.NoPen)
    p.drawEllipse(2, 2, size - 4, size - 4)

    f = QFont("Segoe UI", max(size // 5, 8), QFont.Bold)
    p.setFont(f)
    p.setPen(QColor("#fff"))
    time_str = f"{minutes:02d}:{seconds:02d}" if minutes < 100 else f"{minutes}m"
    p.drawText(QRectF(0, 0, float(size), float(size)), Qt.AlignCenter, time_str)
    p.end()
    return QIcon(pix)


# ===============================================================
# CIRCULAR COUNTDOWN RING — animated pulsing glow
# ===============================================================
class CountdownRing(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.progress = 1.0
        self.time_text = "20:00"
        self.sub_text = "until next break"
        self.mode_text = "STANDARD"
        self._pulse = 0.0
        self.setMinimumSize(200, 200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self._pulse_timer = QTimer(self)
        self._pulse_timer.timeout.connect(self._animate)
        self._pulse_timer.start(40)

    def _animate(self):
        self._pulse += 0.06
        self.update()

    def set_state(self, progress, time_text, sub_text="until next break", mode_text="STANDARD"):
        self.progress = max(0.0, min(1.0, progress))
        self.time_text = time_text
        self.sub_text = sub_text
        self.mode_text = mode_text

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)

        side = min(self.width(), self.height()) - 30
        if side < 60:
            p.end()
            return
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        r = side / 2.0
        arc_w = max(side * 0.055, 5)
        rect = QRectF(cx - r, cy - r, side, side)

        # pulsing ambient glow behind ring
        pulse_alpha = int(20 + 15 * math.sin(self._pulse))
        ambient = QRadialGradient(cx, cy, r * 1.15)
        ambient.setColorAt(0.0, QColor(0, 229, 255, pulse_alpha + 10))
        ambient.setColorAt(0.7, QColor(0, 229, 255, int(pulse_alpha * 0.3)))
        ambient.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(ambient))
        p.drawEllipse(QPointF(cx, cy), r * 1.15, r * 1.15)

        # inner dark fill with subtle radial gradient
        inner = QRadialGradient(cx, cy, r * 0.92)
        inner.setColorAt(0.0, QColor(14, 14, 28, 220))
        inner.setColorAt(0.85, QColor(10, 10, 20, 240))
        inner.setColorAt(1.0, QColor(6, 6, 14, 255))
        p.setBrush(QBrush(inner))
        p.drawEllipse(QPointF(cx, cy), r - arc_w, r - arc_w)

        # bg track ring
        track_pen = QPen(QColor(22, 22, 40), arc_w)
        track_pen.setCapStyle(Qt.RoundCap)
        p.setPen(track_pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(rect)

        # progress arc
        if self.progress > 0.002:
            span = int(self.progress * 360 * 16)
            grad = QConicalGradient(cx, cy, 90)
            grad.setColorAt(0.0, QColor(NEON_CYAN))
            grad.setColorAt(0.35, QColor(NEON_CYAN_L))
            grad.setColorAt(0.65, QColor(NEON_MAGENTA))
            grad.setColorAt(1.0, QColor(NEON_CYAN))
            arc_pen = QPen(QBrush(grad), arc_w)
            arc_pen.setCapStyle(Qt.RoundCap)
            p.setPen(arc_pen)
            p.drawArc(rect, 90 * 16, -span)

        # glow orb at arc tip
        angle_rad = math.radians(90 - self.progress * 360)
        ox = cx + r * math.cos(angle_rad)
        oy = cy - r * math.sin(angle_rad)
        glow_r = side * 0.07 + side * 0.012 * math.sin(self._pulse * 1.5)
        glow = QRadialGradient(ox, oy, glow_r * 2)
        glow.setColorAt(0.0, QColor(0, 229, 255, 240))
        glow.setColorAt(0.4, QColor(0, 229, 255, 80))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(QPointF(ox, oy), glow_r * 2, glow_r * 2)
        # solid orb center
        p.setBrush(QColor(200, 255, 255))
        p.drawEllipse(QPointF(ox, oy), arc_w * 0.35, arc_w * 0.35)

        # mode chip (above time)
        f_mode = QFont("Segoe UI", max(int(side * 0.04), 8), QFont.Bold)
        p.setFont(f_mode)
        mode_w = len(self.mode_text) * max(int(side * 0.032), 7) + 24
        mode_h = max(int(side * 0.07), 16)
        mode_rect = QRectF(cx - mode_w / 2, cy - r * 0.48, mode_w, mode_h)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 229, 255, 25))
        p.drawRoundedRect(mode_rect, mode_h / 2, mode_h / 2)
        p.setPen(QColor(NEON_CYAN))
        p.drawText(mode_rect, Qt.AlignCenter, self.mode_text)

        # time (centered)
        f_big = QFont("Segoe UI", max(int(side * 0.19), 20), QFont.Bold)
        p.setFont(f_big)
        p.setPen(QColor(TXT_WHITE))
        time_rect = QRectF(cx - r, cy - r * 0.15, side, side * 0.25)
        p.drawText(time_rect, Qt.AlignCenter, self.time_text)

        # subtitle (well below time)
        f_sub = QFont("Segoe UI", max(int(side * 0.055), 10))
        p.setFont(f_sub)
        p.setPen(QColor(TXT_MID))
        sub_rect = QRectF(cx - r, cy + r * 0.22, side, side * 0.14)
        p.drawText(sub_rect, Qt.AlignCenter, self.sub_text)

        p.end()


# ===============================================================
# EYE EXERCISE ANIMATION WIDGET
# ===============================================================
class EyeExercise(QWidget):
    def __init__(self, parent=None, performance_mode=False):
        super().__init__(parent)
        self.t = 0.0
        self.performance = performance_mode
        self.setMinimumSize(400, 160)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._trail_pts = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        if not performance_mode:
            self.timer.start(30)

    def _tick(self):
        self.t += 0.04
        self.update()

    def _lemniscate(self, tt, cx, cy, w, h):
        d = 1 + math.sin(tt) ** 2
        x = cx + (w * 0.40) * math.cos(tt) / d
        y = cy + (h * 0.36) * math.sin(tt) * math.cos(tt) / d
        return x, y

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0

        # trail path with gradient glow
        path = QPainterPath()
        for i in range(121):
            tt = (i / 120.0) * 2 * math.pi
            x, y = self._lemniscate(tt, cx, cy, w, h)
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)

        # subtle glow behind trail
        p.setPen(QPen(QColor(0, 229, 255, 18), 8, Qt.SolidLine))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        # trail line
        p.setPen(QPen(QColor(0, 229, 255, 45), 2, Qt.SolidLine))
        p.drawPath(path)

        # dot
        tt = self.t if not self.performance else math.pi / 4
        dx, dy = self._lemniscate(tt, cx, cy, w, h)

        # outer glow
        glow = QRadialGradient(dx, dy, 30.0)
        glow.setColorAt(0, QColor(255, 46, 203, 200))
        glow.setColorAt(0.3, QColor(255, 46, 203, 80))
        glow.setColorAt(0.7, QColor(0, 229, 255, 30))
        glow.setColorAt(1, QColor(0, 0, 0, 0))
        p.setBrush(QBrush(glow))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(dx, dy), 30.0, 30.0)
        # core
        p.setBrush(QColor(255, 255, 255, 240))
        p.drawEllipse(QPointF(dx, dy), 7.0, 7.0)
        p.end()


# ===============================================================
# OVERLAY (full-screen break)
# ===============================================================
class OverlayBG(QWidget):
    """Custom background with radial gradient for overlay."""
    def paintEvent(self, _):
        p = QPainter(self)
        w, h = self.width(), self.height()
        # deep radial gradient
        bg = QRadialGradient(w / 2.0, h / 2.0, max(w, h) * 0.7)
        bg.setColorAt(0.0, QColor(10, 10, 22))
        bg.setColorAt(0.4, QColor(6, 6, 14))
        bg.setColorAt(1.0, QColor(2, 2, 6))
        p.fillRect(self.rect(), QBrush(bg))
        # subtle vignette ring
        vig = QRadialGradient(w / 2.0, h / 2.0, max(w, h) * 0.5)
        vig.setColorAt(0.0, QColor(0, 229, 255, 6))
        vig.setColorAt(0.5, QColor(0, 0, 0, 0))
        vig.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), QBrush(vig))
        p.end()


class Overlay(QWidget):
    break_finished = pyqtSignal(bool)

    def __init__(self, duration, performance_mode=False, show_exercise=True):
        super().__init__()
        self.duration = duration
        self.remaining = duration
        self.skipped = False

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)

        # background
        self.bg = OverlayBG(self)

        title = QLabel("EYE BREAK")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(
            f"color:{NEON_CYAN}; font-size:44px; font-weight:900; "
            "letter-spacing:12px; background:transparent;"
        )
        neon_glow(title, NEON_CYAN, 50)

        sub = QLabel("Look 20 feet away  —  Follow the dot with your eyes")
        sub.setAlignment(Qt.AlignCenter)
        sub.setStyleSheet(f"color:{TXT_MID}; font-size:15px; letter-spacing:2px; background:transparent;")

        self.exercise = EyeExercise(performance_mode=performance_mode) if show_exercise else QWidget()
        self.exercise.setStyleSheet("background:transparent;")

        self.ring = CountdownRing()
        self.ring.setFixedSize(240, 240)
        self.ring.set_state(1.0, str(duration), "seconds remaining", "BREAK")

        self.skip_btn = QPushButton("SKIP  (ESC)")
        self.skip_btn.setCursor(Qt.PointingHandCursor)
        self.skip_btn.setStyleSheet(f"""
            QPushButton {{
                color:{TXT_DIM}; background:rgba(255,255,255,3);
                border:1px solid rgba(255,255,255,8); border-radius:20px;
                padding:10px 30px; font-size:11px; letter-spacing:4px;
                font-weight:600;
            }}
            QPushButton:hover {{ color:{NEON_MAGENTA}; border-color:{NEON_MAGENTA}; background:rgba(255,46,203,8); }}
        """)
        self.skip_btn.clicked.connect(self._skip)

        layout = QVBoxLayout()
        layout.setContentsMargins(40, 50, 40, 40)
        layout.addStretch(1)
        layout.addWidget(title, 0, Qt.AlignCenter)
        layout.addSpacing(6)
        layout.addWidget(sub, 0, Qt.AlignCenter)
        layout.addSpacing(24)
        layout.addWidget(self.exercise, 2, Qt.AlignCenter)
        layout.addSpacing(12)
        layout.addWidget(self.ring, 0, Qt.AlignCenter)
        layout.addStretch(1)
        layout.addWidget(self.skip_btn, 0, Qt.AlignCenter)
        layout.addSpacing(28)
        self.setLayout(layout)
        self.showFullScreen()

        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self._tick)
        self.tick_timer.start(1000)

    def resizeEvent(self, e):
        self.bg.setGeometry(self.rect())

    def _tick(self):
        self.remaining -= 1
        if self.remaining <= 0:
            self.tick_timer.stop()
            self.break_finished.emit(True)
            self.close()
            return
        prog = self.remaining / max(self.duration, 1)
        self.ring.set_state(prog, str(self.remaining), "seconds remaining", "BREAK")

    def _skip(self):
        self.skipped = True
        self.tick_timer.stop()
        self.break_finished.emit(False)
        self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._skip()


# ===============================================================
# ANALYTICS CHART
# ===============================================================
class AnalyticsChart(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(200)
        self.data = []
        self.refresh()

    def refresh(self):
        self.data = fetch_last_days(7)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        w, h = self.width(), self.height()
        ml, mr, mt, mb = 38, 18, 30, 40
        pw = w - ml - mr
        ph = h - mt - mb

        # bg with subtle gradient
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0, QColor(BG_CARD))
        bg.setColorAt(1, QColor(BG_PANEL))
        p.fillRect(self.rect(), QBrush(bg))

        # rounded clip
        p.setPen(QPen(QColor(BORDER_SUBTLE), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 12, 12)

        if not self.data:
            p.end()
            return

        today = datetime.now().strftime("%Y-%m-%d")
        mx = max([c + s for _, c, s in self.data] + [4])

        # grid lines
        for i in range(5):
            y = mt + ph * i / 4
            p.setPen(QPen(QColor(24, 24, 42), 1, Qt.SolidLine))
            p.drawLine(ml, int(y), w - mr, int(y))
            val = int(mx * (1 - i / 4))
            p.setPen(QColor(TXT_DIM))
            p.setFont(QFont("Segoe UI", 7))
            p.drawText(4, int(y) + 4, str(val))

        # bars
        n = len(self.data)
        if n == 0:
            p.end()
            return
        gap = pw / n
        bw = gap * 0.45
        br = max(bw * 0.15, 3)

        for i, (d, comp, skip) in enumerate(self.data):
            cx = ml + gap * (i + 0.5)
            bh_c = ph * (comp / mx) if comp else 0
            bh_s = ph * (skip / mx) if skip else 0
            is_today = (d == today)

            # completed bar
            if bh_c > 0:
                bar_rect = QRectF(cx - bw / 2, mt + ph - bh_c, bw, bh_c)
                g = QLinearGradient(0, bar_rect.top(), 0, bar_rect.bottom())
                g.setColorAt(0, QColor(NEON_CYAN_L if is_today else NEON_CYAN))
                g.setColorAt(1, QColor(0, 70, 90))
                p.setBrush(QBrush(g))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(bar_rect, br, br)
                # glow behind bar for today
                if is_today and bh_c > 4:
                    glow = QRadialGradient(cx, bar_rect.center().y(), bw)
                    glow.setColorAt(0, QColor(0, 229, 255, 30))
                    glow.setColorAt(1, QColor(0, 0, 0, 0))
                    p.setBrush(QBrush(glow))
                    p.drawRoundedRect(bar_rect.adjusted(-4, -2, 4, 2), br, br)

            # skipped bar
            if bh_s > 0:
                skip_rect = QRectF(cx - bw / 2, mt + ph - bh_c - bh_s, bw, bh_s)
                g2 = QLinearGradient(0, skip_rect.top(), 0, skip_rect.bottom())
                g2.setColorAt(0, QColor(NEON_MAGENTA))
                g2.setColorAt(1, QColor(90, 0, 60))
                p.setBrush(QBrush(g2))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(skip_rect, br, br)

            # day label
            is_today_label = (d == today)
            lbl = "Today" if is_today_label else datetime.strptime(d, "%Y-%m-%d").strftime("%a")
            p.setFont(QFont("Segoe UI", 7, QFont.Bold if is_today_label else QFont.Normal))
            p.setPen(QColor(NEON_CYAN if is_today_label else TXT_DIM))
            p.drawText(QRectF(cx - gap / 2, h - mb + 8, gap, 18), Qt.AlignCenter, lbl)

            # value on top
            total = comp + skip
            if total > 0:
                bh_t = bh_c + bh_s
                p.setPen(QColor(TXT_LIGHT))
                p.setFont(QFont("Segoe UI", 8, QFont.Bold))
                p.drawText(QRectF(cx - gap / 2, mt + ph - bh_t - 18, gap, 16), Qt.AlignCenter, str(total))

        # legend
        lx = ml + 4
        ly = mt - 12
        p.setFont(QFont("Segoe UI", 7))
        # completed dot
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(NEON_CYAN))
        p.drawEllipse(lx, ly - 4, 6, 6)
        p.setPen(QColor(TXT_MID))
        p.drawText(lx + 10, ly + 2, "Completed")
        # skipped dot
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(NEON_MAGENTA))
        p.drawEllipse(lx + 80, ly - 4, 6, 6)
        p.setPen(QColor(TXT_MID))
        p.drawText(lx + 90, ly + 2, "Skipped")
        p.end()


# ===============================================================
# GLASS CARD — custom-painted card with gradient top accent
# ===============================================================
class GlassCard(QFrame):
    def __init__(self, accent_color=NEON_CYAN, parent=None):
        super().__init__(parent)
        self._accent = accent_color
        self.setProperty("glass", True)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        rad = 12

        # card bg
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor(18, 18, 36, 200))
        bg.setColorAt(1.0, QColor(12, 12, 24, 220))
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), rad, rad)
        p.fillPath(path, QBrush(bg))

        # border
        p.setPen(QPen(QColor(30, 30, 55, 120), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), rad, rad)

        # gradient accent line at top
        accent_grad = QLinearGradient(0, 0, w, 0)
        accent_grad.setColorAt(0, QColor(self._accent))
        accent_grad.setColorAt(0.5, QColor(NEON_MAGENTA))
        accent_grad.setColorAt(1, QColor(self._accent))
        p.setPen(QPen(QBrush(accent_grad), 2))
        p.drawLine(int(rad), 1, int(w - rad), 1)
        p.end()


# ===============================================================
# MAIN WINDOW
# ===============================================================
class EyeGuard(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(820, 640)
        self.setMinimumSize(640, 500)
        self.setWindowIcon(make_eye_icon())

        # state
        self.break_interval_min = DEFAULT_BREAK_INTERVAL_MIN
        self.break_duration_sec = DEFAULT_BREAK_DURATION_SEC
        self.pomodoro_mode = False
        self.performance_mode = False
        self.sound_enabled = True
        self.show_exercise = True
        self.in_break = False
        self.pomo_phase = "work"
        self.paused = False

        self._build_ui()
        self._build_tray()
        self._apply_styles()

        # main timer
        self.main_timer = QTimer(self)
        self.main_timer.timeout.connect(self._on_interval)
        self._restart_main_timer()

        # 1-sec UI updater
        self.tick = QTimer(self)
        self.tick.timeout.connect(self._update_status)
        self.tick.start(1000)
        self._update_status()

    # -----------------------------------------------------------------
    # UI BUILD
    # -----------------------------------------------------------------
    def _build_ui(self):
        # Header
        icon_label = QLabel()
        icon_label.setPixmap(make_eye_icon(28).pixmap(28, 28))
        icon_label.setFixedSize(28, 28)

        title = QLabel(APP_NAME.upper())
        title.setStyleSheet(
            f"color:{NEON_CYAN}; font-size:18px; font-weight:900; "
            "letter-spacing:6px; background:transparent;"
        )
        neon_glow(title, NEON_CYAN, 25)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(
            f"color:{TXT_MID}; font-size:10px; letter-spacing:2px; "
            "font-weight:600; background:transparent;"
        )
        self.status_chip = QFrame()
        self.status_chip.setFixedHeight(26)
        self.status_chip.setStyleSheet(
            f"background:rgba(0,229,255,8); border:1px solid rgba(0,229,255,20); border-radius:13px;"
        )
        chip_lay = QHBoxLayout(self.status_chip)
        chip_lay.setContentsMargins(12, 0, 12, 0)
        chip_lay.addWidget(self.status_label)

        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(icon_label)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.status_chip)

        # Tabs
        self.tab_home = self._tab_btn("HOME", True)
        self.tab_analytics = self._tab_btn("ANALYTICS")
        self.tab_settings = self._tab_btn("SETTINGS")
        self.tab_home.clicked.connect(lambda: self._switch_tab(0))
        self.tab_analytics.clicked.connect(lambda: self._switch_tab(1))
        self.tab_settings.clicked.connect(lambda: self._switch_tab(2))

        tab_row = QHBoxLayout()
        tab_row.setSpacing(2)
        for t in (self.tab_home, self.tab_analytics, self.tab_settings):
            tab_row.addWidget(t)
        tab_row.addStretch(1)

        # separator gradient line
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(
            f"background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
            f"stop:0 {NEON_CYAN}, stop:0.5 {NEON_MAGENTA}, stop:1 transparent);"
        )

        # stacked pages
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_home_page())
        self.stack.addWidget(self._build_analytics_page())
        self.stack.addWidget(self._build_settings_page())

        root = QVBoxLayout()
        root.setContentsMargins(28, 20, 28, 20)
        root.setSpacing(12)
        root.addLayout(header)
        root.addLayout(tab_row)
        root.addWidget(sep)
        root.addWidget(self.stack, 1)
        self.setLayout(root)

    def _tab_btn(self, text, checked=False):
        b = QPushButton(text)
        b.setCheckable(True)
        b.setChecked(checked)
        b.setCursor(Qt.PointingHandCursor)
        b.setProperty("tab", True)
        return b

    def _switch_tab(self, idx):
        self.stack.setCurrentIndex(idx)
        for i, t in enumerate((self.tab_home, self.tab_analytics, self.tab_settings)):
            t.setChecked(i == idx)
        if idx == 1:
            self.chart.refresh()
            self._refresh_summary()

    # ---- HOME PAGE ----
    def _build_home_page(self):
        page = QWidget()
        page.setStyleSheet("background:transparent;")
        v = QVBoxLayout(page)
        v.setSpacing(18)
        v.setContentsMargins(0, 8, 0, 0)

        # countdown ring (hero)
        self.ring = CountdownRing()
        self.ring.setMinimumSize(300, 300)
        v.addWidget(self.ring, 3, Qt.AlignCenter)

        # quick stat row
        row = QHBoxLayout()
        row.setSpacing(10)
        self.home_breaks = self._mini_stat("0", "Breaks", NEON_CYAN)
        self.home_done = self._mini_stat("0", "Done", NEON_GREEN)
        self.home_skip = self._mini_stat("0", "Skipped", NEON_MAGENTA)
        self.home_mins = self._mini_stat("0 min", "Rested", NEON_YELLOW)
        for w in (self.home_breaks, self.home_done, self.home_skip, self.home_mins):
            row.addWidget(w)
        v.addLayout(row)

        # action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(14)
        self.btn_break = QPushButton("TAKE BREAK NOW")
        self.btn_break.setProperty("primary", True)
        self.btn_break.setCursor(Qt.PointingHandCursor)
        self.btn_break.clicked.connect(lambda: self.start_break(manual=True))

        self.btn_pause = QPushButton("PAUSE")
        self.btn_pause.setProperty("secondary", True)
        self.btn_pause.setCursor(Qt.PointingHandCursor)
        self.btn_pause.clicked.connect(self._toggle_pause_btn)

        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_break)
        btn_row.addWidget(self.btn_pause)
        btn_row.addStretch(1)
        v.addLayout(btn_row)
        v.addSpacing(4)

        return page

    def _mini_stat(self, value, label, color):
        f = GlassCard(accent_color=color)
        f.setFixedHeight(76)
        f.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 12, 12, 10)
        lay.setSpacing(3)

        val = QLabel(value)
        val.setAlignment(Qt.AlignCenter)
        val.setStyleSheet(f"color:{color}; font-size:22px; font-weight:800; background:transparent;")
        neon_glow(val, color, 14)

        lab = QLabel(label.upper())
        lab.setAlignment(Qt.AlignCenter)
        lab.setStyleSheet(
            f"color:{TXT_DIM}; font-size:8px; letter-spacing:2px; "
            "font-weight:600; background:transparent;"
        )
        lay.addWidget(val)
        lay.addWidget(lab)
        f._value = val
        return f

    # ---- ANALYTICS PAGE ----
    def _build_analytics_page(self):
        page = QWidget()
        page.setStyleSheet("background:transparent;")
        v = QVBoxLayout(page)
        v.setSpacing(14)
        v.setContentsMargins(0, 8, 0, 0)

        # stat cards
        self.card_total = self._stat_card("0", "BREAKS TODAY", NEON_CYAN)
        self.card_done = self._stat_card("0", "COMPLETED", NEON_GREEN)
        self.card_skip = self._stat_card("0", "SKIPPED", NEON_MAGENTA)
        self.card_min = self._stat_card("0", "MIN RESTED", NEON_YELLOW)
        cards = QHBoxLayout()
        cards.setSpacing(10)
        for c in (self.card_total, self.card_done, self.card_skip, self.card_min):
            cards.addWidget(c)
        v.addLayout(cards)

        lbl = QLabel("LAST 7 DAYS")
        lbl.setStyleSheet(f"color:{TXT_DIM}; font-size:9px; letter-spacing:3px; font-weight:700; background:transparent;")
        v.addWidget(lbl)
        self.chart = AnalyticsChart()
        v.addWidget(self.chart, 1)

        return page

    def _stat_card(self, value, label, color):
        f = GlassCard(accent_color=color)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(4)

        val = QLabel(value)
        val.setStyleSheet(f"color:{color}; font-size:26px; font-weight:900; background:transparent;")
        neon_glow(val, color, 20)

        lab = QLabel(label)
        lab.setStyleSheet(
            f"color:{TXT_DIM}; font-size:8px; letter-spacing:2px; font-weight:600; background:transparent;"
        )
        lay.addWidget(val)
        lay.addWidget(lab)
        f._value = val
        return f

    # ---- SETTINGS PAGE ----
    def _build_settings_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea{background:transparent; border:none;}")

        page = QWidget()
        page.setStyleSheet("background:transparent;")
        v = QVBoxLayout(page)
        v.setSpacing(12)
        v.setContentsMargins(0, 8, 0, 0)

        # section header
        sec = QLabel("TIMER SETTINGS")
        sec.setStyleSheet(f"color:{TXT_DIM}; font-size:9px; letter-spacing:3px; font-weight:700; background:transparent;")
        v.addWidget(sec)

        v.addWidget(self._setting_row(
            "Break interval (minutes)", self._make_spin(1, 240, self.break_interval_min, self._on_interval_changed)
        ))
        v.addWidget(self._setting_row(
            "Break duration (seconds)", self._make_spin(5, 600, self.break_duration_sec, self._on_duration_changed)
        ))

        v.addSpacing(6)
        sec2 = QLabel("OPTIONS")
        sec2.setStyleSheet(f"color:{TXT_DIM}; font-size:9px; letter-spacing:3px; font-weight:700; background:transparent;")
        v.addWidget(sec2)

        self.cb_pomo = QCheckBox("Pomodoro mode (25 min work / 5 min break)")
        self.cb_pomo.toggled.connect(self._toggle_pomodoro)
        self.cb_perf = QCheckBox("Performance mode (low CPU, no animation)")
        self.cb_perf.toggled.connect(self._toggle_performance)
        self.cb_sound = QCheckBox("Sound reminders")
        self.cb_sound.setChecked(True)
        self.cb_sound.toggled.connect(lambda b: setattr(self, "sound_enabled", b))
        self.cb_exer = QCheckBox("Eye exercise animation during break")
        self.cb_exer.setChecked(True)
        self.cb_exer.toggled.connect(lambda b: setattr(self, "show_exercise", b))
        for c in (self.cb_pomo, self.cb_perf, self.cb_sound, self.cb_exer):
            v.addWidget(c)

        v.addSpacing(10)
        sec3 = QLabel("SYSTEM")
        sec3.setStyleSheet(f"color:{TXT_DIM}; font-size:9px; letter-spacing:3px; font-weight:700; background:transparent;")
        v.addWidget(sec3)

        self.btn_startup = QPushButton("ENABLE WINDOWS AUTO START")
        self.btn_startup.setProperty("primary", True)
        self.btn_startup.setCursor(Qt.PointingHandCursor)
        self.btn_startup.clicked.connect(self.enable_startup)
        v.addWidget(self.btn_startup)

        v.addStretch(1)

        info = QLabel(f"Close button hides to tray  ·  Right-click tray to quit\nDB: {DB_NAME}")
        info.setStyleSheet(f"color:{TXT_DIM}; font-size:9px; background:transparent;")
        info.setWordWrap(True)
        v.addWidget(info)

        scroll.setWidget(page)
        return scroll

    def _setting_row(self, label_text, widget):
        f = GlassCard(accent_color=NEON_CYAN)
        f.setFixedHeight(48)
        h = QHBoxLayout(f)
        h.setContentsMargins(16, 0, 16, 0)
        lab = QLabel(label_text)
        lab.setStyleSheet(f"color:{TXT_LIGHT}; font-size:12px; background:transparent;")
        h.addWidget(lab)
        h.addStretch(1)
        h.addWidget(widget)
        return f

    def _make_spin(self, lo, hi, val, handler):
        s = QSpinBox()
        s.setRange(lo, hi)
        s.setValue(val)
        s.valueChanged.connect(handler)
        return s

    # -----------------------------------------------------------------
    # STYLES
    # -----------------------------------------------------------------
    def _apply_styles(self):
        self.setStyleSheet(f"""
            QWidget {{
                background:{BG_DARK};
                color:{TXT_LIGHT};
                font-family:'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
                font-size:12px;
            }}
            QFrame[glass="true"] {{
                background:transparent;
                border:none;
            }}
            QPushButton[tab="true"] {{
                background:transparent; color:{TXT_DIM}; border:none;
                padding:8px 18px; font-size:10px; font-weight:700; letter-spacing:3px;
                border-bottom:2px solid transparent;
            }}
            QPushButton[tab="true"]:checked {{
                color:{NEON_CYAN}; border-bottom:2px solid {NEON_CYAN};
            }}
            QPushButton[tab="true"]:hover {{
                color:{TXT_WHITE};
            }}
            QPushButton[primary="true"] {{
                background-color: rgba(0, 229, 255, 25);
                color:{NEON_CYAN};
                border:1px solid rgba(0,229,255,90); border-radius:20px;
                padding:10px 26px; font-size:11px; font-weight:700; letter-spacing:3px;
            }}
            QPushButton[primary="true"]:hover {{
                background-color: {NEON_CYAN};
                color: #000814;
                border:1px solid {NEON_CYAN};
            }}
            QPushButton[primary="true"]:pressed {{
                background-color: {NEON_CYAN_L};
                color: #000814;
            }}
            QPushButton[secondary="true"] {{
                background-color: rgba(255,255,255,8);
                color:{TXT_LIGHT};
                border:1px solid rgba(255,255,255,25); border-radius:20px;
                padding:10px 26px; font-size:11px; font-weight:700; letter-spacing:3px;
            }}
            QPushButton[secondary="true"]:hover {{
                color:#ffffff;
                border-color:{NEON_MAGENTA};
                background-color: rgba(255,46,203,40);
            }}
            QPushButton[secondary="true"]:pressed {{
                background-color: rgba(255,46,203,80);
            }}
            QSpinBox {{
                background:{BG_CARD}; color:{NEON_CYAN};
                border:1px solid {BORDER_SUBTLE}; padding:5px 10px;
                border-radius:8px; min-width:80px; font-weight:600;
            }}
            QSpinBox::up-button, QSpinBox::down-button {{
                background:rgba(0,229,255,8);
                border:none; width:18px;
            }}
            QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
                background:rgba(0,229,255,25);
            }}
            QCheckBox {{
                color:{TXT_LIGHT}; spacing:10px; padding:6px 0;
                font-size:12px; background:transparent;
            }}
            QCheckBox::indicator {{
                width:18px; height:18px;
                border:2px solid {TXT_DIM}; border-radius:4px;
                background:rgba(255,255,255,3);
            }}
            QCheckBox::indicator:hover {{
                border-color:{NEON_CYAN};
            }}
            QCheckBox::indicator:checked {{
                background:qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 {NEON_CYAN}, stop:1 {NEON_MAGENTA});
                border:2px solid {NEON_CYAN};
            }}
            QScrollArea {{
                background:transparent; border:none;
            }}
            QScrollBar:vertical {{
                background:{BG_PANEL}; width:6px; border:none; border-radius:3px;
            }}
            QScrollBar::handle:vertical {{
                background:{BORDER_GLOW}; border-radius:3px; min-height:30px;
            }}
            QScrollBar::handle:vertical:hover {{
                background:{NEON_CYAN};
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height:0; border:none;
            }}
        """)

    # -----------------------------------------------------------------
    # CUSTOM BG PAINT
    # -----------------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        w, h = self.width(), self.height()
        # subtle top-left radial glow
        bg = QRadialGradient(0, 0, max(w, h) * 0.6)
        bg.setColorAt(0.0, QColor(0, 229, 255, 6))
        bg.setColorAt(0.3, QColor(0, 0, 0, 0))
        bg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), QColor(BG_DARK))
        p.fillRect(self.rect(), QBrush(bg))
        # bottom right magenta glow
        bg2 = QRadialGradient(w, h, max(w, h) * 0.5)
        bg2.setColorAt(0.0, QColor(255, 46, 203, 4))
        bg2.setColorAt(0.3, QColor(0, 0, 0, 0))
        bg2.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), QBrush(bg2))
        p.end()

    # -----------------------------------------------------------------
    # TRAY
    # -----------------------------------------------------------------
    def _build_tray(self):
        self.tray = QSystemTrayIcon(make_eye_icon(), self)
        self.tray.setToolTip(f"{APP_NAME}\nStarting...")
        menu = QMenu()
        menu.setStyleSheet(f"""
            QMenu {{
                background:{BG_PANEL}; color:{TXT_LIGHT};
                border:1px solid {BORDER_SUBTLE}; border-radius:8px;
                padding:4px;
            }}
            QMenu::item {{
                padding:6px 20px; border-radius:4px;
            }}
            QMenu::item:selected {{
                background:{NEON_CYAN}; color:{BG_DARK};
            }}
            QMenu::separator {{
                height:1px; background:{BORDER_SUBTLE}; margin:4px 8px;
            }}
        """)
        a_show = QAction("Open Dashboard", self)
        a_show.triggered.connect(self._show_window)
        a_now = QAction("Take Break Now", self)
        a_now.triggered.connect(lambda: self.start_break(manual=True))
        a_pause = QAction("Pause / Resume", self, checkable=True)
        a_pause.toggled.connect(self._toggle_pause_action)
        self.act_pause = a_pause
        a_quit = QAction("Quit EyeGuard", self)
        a_quit.triggered.connect(QApplication.instance().quit)
        for a in (a_show, a_now, a_pause):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(a_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_click)
        self.tray.show()

    def _tray_click(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self._show_window()

    def _show_window(self):
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def closeEvent(self, e):
        e.ignore()
        self.hide()
        self.tray.showMessage(APP_NAME, "Running in system tray.",
                              QSystemTrayIcon.Information, 2000)

    # -----------------------------------------------------------------
    # SETTINGS HANDLERS
    # -----------------------------------------------------------------
    def _on_interval_changed(self, v):
        self.break_interval_min = v
        if not self.pomodoro_mode:
            self._restart_main_timer()

    def _on_duration_changed(self, v):
        self.break_duration_sec = v

    def _toggle_pomodoro(self, on):
        self.pomodoro_mode = on
        self.pomo_phase = "work"
        self._restart_main_timer()

    def _toggle_performance(self, on):
        self.performance_mode = on

    def _toggle_pause_btn(self):
        self.paused = not self.paused
        self.act_pause.setChecked(self.paused)
        if self.paused:
            self.main_timer.stop()
            self.btn_pause.setText("RESUME")
        else:
            self._restart_main_timer()
            self.btn_pause.setText("PAUSE")

    def _toggle_pause_action(self, paused):
        self.paused = paused
        if paused:
            self.main_timer.stop()
            self.btn_pause.setText("RESUME")
        else:
            self._restart_main_timer()
            self.btn_pause.setText("PAUSE")

    # -----------------------------------------------------------------
    # TIMER / BREAK LOGIC
    # -----------------------------------------------------------------
    def _restart_main_timer(self):
        self.main_timer.stop()
        if self.pomodoro_mode:
            mins = POMODORO_WORK_MIN if self.pomo_phase == "work" else POMODORO_BREAK_MIN
        else:
            mins = self.break_interval_min
        self.main_timer.start(mins * 60 * 1000)
        self.next_break_at = datetime.now() + timedelta(minutes=mins)
        self.total_interval_secs = mins * 60

    def _on_interval(self):
        if self.pomodoro_mode and self.pomo_phase == "break":
            self.pomo_phase = "work"
            self._restart_main_timer()
            return
        self.start_break(manual=False)

    def _update_status(self):
        if self.paused:
            self.ring.set_state(self.ring.progress, self.ring.time_text, "PAUSED", "PAUSED")
            self.status_label.setText("PAUSED")
            self.tray.setToolTip(f"{APP_NAME}\nPaused")
            self.setWindowTitle(f"PAUSED  •  {APP_NAME}")
            return

        if not self.main_timer.isActive():
            return

        delta = self.next_break_at - datetime.now()
        secs = max(0, int(delta.total_seconds()))
        m, s = divmod(secs, 60)
        total = getattr(self, "total_interval_secs", self.break_interval_min * 60)
        prog = secs / max(total, 1)

        mode = "POMODORO" if self.pomodoro_mode else "STANDARD"
        phase = f" {self.pomo_phase.upper()}" if self.pomodoro_mode else ""

        self.ring.set_state(prog, f"{m:02d}:{s:02d}", "until next break", f"{mode}{phase}")
        self.status_label.setText(f"{mode}{phase}  {m:02d}:{s:02d}")
        self.tray.setToolTip(f"{APP_NAME}\nNext break in {m:02d}:{s:02d}")
        self.tray.setIcon(make_tray_icon_with_time(m, s))
        # window title shows time in taskbar
        self.setWindowTitle(f"{m:02d}:{s:02d}  •  {APP_NAME}")

        if secs % 5 == 0:
            self._refresh_summary()

    def _refresh_summary(self):
        sm = fetch_today_summary()
        self.card_total._value.setText(str(sm["total"]))
        self.card_done._value.setText(str(sm["completed"]))
        self.card_skip._value.setText(str(sm["skipped"]))
        self.card_min._value.setText(str(sm["duration"] // 60))
        self.home_breaks._value.setText(str(sm["total"]))
        self.home_done._value.setText(str(sm["completed"]))
        self.home_skip._value.setText(str(sm["skipped"]))
        dur_m = sm["duration"] // 60
        self.home_mins._value.setText(f"{dur_m} min")

    def start_break(self, manual=False):
        if self.in_break:
            return
        self.in_break = True

        if self.pomodoro_mode and not manual:
            self.pomo_phase = "break"
            duration = POMODORO_BREAK_MIN * 60
            mode = "pomodoro"
        else:
            duration = self.break_duration_sec
            mode = "manual" if manual else "normal"

        if self.sound_enabled:
            play_sound_async("start")
        minimize_all_windows()

        self._break_mode = mode
        self._break_duration = duration
        self.overlay = Overlay(
            duration,
            performance_mode=self.performance_mode,
            show_exercise=self.show_exercise,
        )
        self.overlay.break_finished.connect(self._on_break_end)

    def _on_break_end(self, completed):
        log_break(
            duration=getattr(self, "_break_duration", self.break_duration_sec),
            completed=completed,
            mode=getattr(self, "_break_mode", "normal"),
        )
        self.in_break = False
        if self.sound_enabled and completed:
            play_sound_async("end")
        if not completed:
            self.tray.showMessage(APP_NAME, "Break skipped. Try the next one!",
                                  QSystemTrayIcon.Warning, 3000)
        if self.pomodoro_mode:
            self.pomo_phase = "work"
        self._restart_main_timer()
        self._refresh_summary()
        if hasattr(self, "chart"):
            self.chart.refresh()

    # -----------------------------------------------------------------
    # AUTO START
    # -----------------------------------------------------------------
    def enable_startup(self):
        try:
            startup_folder = os.path.join(
                os.getenv("APPDATA"),
                r"Microsoft\Windows\Start Menu\Programs\Startup",
            )
            script_path = os.path.abspath(sys.argv[0])
            bat_path = os.path.join(startup_folder, "eyeguard_start.bat")
            pyw = sys.executable.replace("python.exe", "pythonw.exe")
            with open(bat_path, "w") as f:
                f.write(f'start "" "{pyw}" "{script_path}"\n')
            QMessageBox.information(self, "Success", f"Auto start enabled.\n{bat_path}")
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not enable auto start:\n{e}")


# ===============================================================
# MAIN
# ===============================================================
def main():
    init_db()
    QApplication.setQuitOnLastWindowClosed(False)
    app = QApplication(sys.argv)
    app.setWindowIcon(make_eye_icon())
    app.setStyle("Fusion")
    win = EyeGuard()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
