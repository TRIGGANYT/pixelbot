"""
PixelBot Dashboard - Professionelle Benzin-Verkaufs-Automatisierung
"""
import customtkinter as ctk
import tkinter as tk
from tkinter import colorchooser
from datetime import datetime, timedelta
import threading
import queue
import time
import random
import re
import os
import json
import ctypes

import numpy as np
import cv2
import mss
import pyautogui
import easyocr
import pydirectinput
import keyboard

from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

# ── Farben aus design.json laden ─────────────────────────────
DESIGN_PFAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "design.json")

FARB_DEFAULTS = {
    "BG_DARK": "#1a1f16", "BG_CARD": "#232b1e", "BG_CARD_L": "#2d3825",
    "ACCENT": "#c8a951", "ACCENT_DIM": "#7a6d3a",
    "TEXT": "#e5ddd0", "TEXT_DIM": "#8a8472",
    "SUCCESS": "#6b9a5b", "DANGER": "#c45a52",
    "CHART_LINE": "#c8a951", "CHART_BG": "#1c2418",
}

def lade_farben():
    """Laedt Farben aus design.json, Fallback auf Defaults."""
    farben = dict(FARB_DEFAULTS)
    try:
        with open(DESIGN_PFAD, "r") as f:
            farben.update(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return farben

def speichere_farben(farben):
    """Speichert Farben in design.json."""
    with open(DESIGN_PFAD, "w") as f:
        json.dump(farben, f, indent=4)

C = lade_farben()  # Globales Farb-Dict

BG_DARK    = C["BG_DARK"]
BG_CARD    = C["BG_CARD"]
BG_CARD_L  = C["BG_CARD_L"]
ACCENT     = C["ACCENT"]
ACCENT_DIM = C["ACCENT_DIM"]
TEXT       = C["TEXT"]
TEXT_DIM   = C["TEXT_DIM"]
SUCCESS    = C["SUCCESS"]
DANGER     = C["DANGER"]
CHART_LINE = C["CHART_LINE"]
CHART_BG   = C["CHART_BG"]

def _darker(hex_color, factor=0.75):
    """Erzeugt eine dunklere Version einer Hex-Farbe (fuer Hover-Effekte)."""
    h = hex_color.lstrip('#')
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r, g, b = int(r * factor), int(g * factor), int(b * factor)
    return f"#{r:02x}{g:02x}{b:02x}"

# ── Sleep-Verhinderung ───────────────────────────────────────
ES_CONTINUOUS       = 0x80000000
ES_SYSTEM_REQUIRED  = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

def verhindern_sleep():
    ctypes.windll.kernel32.SetThreadExecutionState(
        ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
    )

def erlauben_sleep():
    ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)


# ══════════════════════════════════════════════════════════════
#  BOT ENGINE (laeuft im Hintergrund-Thread)
# ══════════════════════════════════════════════════════════════
class BotEngine:
    def __init__(self, msg_queue):
        self.q = msg_queue
        self.running = False
        self.thread = None
        self.reader = None

        # Konfig-Defaults
        self.monitor_nr = 2
        self.ziel_preis = 15
        self.knopf_x = 968
        self.knopf_y = 816
        self.ocr_bereich = (520, 320, 720, 110)
        self.suchpause = 0.5
        self.verkauf_pause = 1.5



    def _emit(self, typ, daten=None):
        self.q.put((typ, daten))

    def lade_ocr(self):
        self._emit("status", "OCR wird geladen...")
        self.reader = easyocr.Reader(['de', 'en'], gpu=False, verbose=False)
        self._emit("status", "OCR bereit")

    def _extrahiere_preis(self, text):
        t = text.replace('S', '$').replace('s', '$')
        treffer = re.findall(r'\$\s*(\d+)', t)
        if treffer:
            preise = [int(x) for x in treffer if 1 <= int(x) <= 15]
            if preise:
                return preise[-1]
        treffer = re.findall(r'(\d+)', text)
        if treffer:
            preise = [int(x) for x in treffer if 1 <= int(x) <= 15]
            if preise:
                return preise[-1]
        return None

    # Windows mouse_event Konstanten
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP   = 0x0004

    def _klicke_smart(self, abs_x, abs_y):
        """
        Klickt direkt an der aktuellen Position via Windows API.
        Maus ist bereits auf dem Button geparkt (Hover aktiv).
        KEINE Mausbewegung - das wuerde den Hover-State zerstoeren!
        """
        ctypes.windll.user32.mouse_event(self.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.05)
        ctypes.windll.user32.mouse_event(self.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    def start(self):
        if self.running:
            return
        if self.reader is None:
            self.lade_ocr()
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False

    def _loop(self):
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0
        verhindern_sleep()
        self._emit("started", None)

        verkauft = 0
        letzter_scan_preis = None  # Letzter OCR-Wert
        stabil_zaehler = 0         # Wie oft derselbe Preis hintereinander gelesen wurde
        STABIL_SCHWELLE = 2        # Mindestens 2 gleiche Scans bevor Preis zum Graph geht
        letzter_anti_afk = datetime.now()

        try:
            with mss.MSS() as sct:
                if self.monitor_nr < 1 or self.monitor_nr >= len(sct.monitors):
                    self._emit("fehler", f"Monitor {self.monitor_nr} nicht gefunden")
                    self.running = False
                    return

                mon = sct.monitors[self.monitor_nr]
                ocr_region = {
                    "left":  mon["left"] + self.ocr_bereich[0],
                    "top":   mon["top"]  + self.ocr_bereich[1],
                    "width": self.ocr_bereich[2],
                    "height": self.ocr_bereich[3],
                }
                klick_x = mon["left"] + self.knopf_x
                klick_y = mon["top"]  + self.knopf_y

                # Maus auf Verkaufsbutton parken (Hover-Effekt aktivieren)
                pyautogui.moveTo(klick_x, klick_y - 20, duration=0.15)
                time.sleep(0.05)
                pyautogui.moveTo(klick_x, klick_y, duration=0.1)
                self._emit("status", "Maus auf Verkaufsbutton geparkt (Hover aktiv)")

                while self.running:
                    now = datetime.now()
                    # Anti-AFK: alle 10 Sekunden links/rechts drücken (mit pydirectinput für Roblox)
                    if (now - letzter_anti_afk).total_seconds() >= 10:
                        letzter_anti_afk = now
                        def _do_anti_afk():
                            pydirectinput.keyDown('left')
                            time.sleep(1)
                            pydirectinput.keyUp('left')
                            time.sleep(0.1)
                            pydirectinput.keyDown('right')
                            time.sleep(1)
                            pydirectinput.keyUp('right')
                        threading.Thread(target=_do_anti_afk, daemon=True).start()

                    screenshot = sct.grab(ocr_region)
                    frame = np.array(screenshot)
                    grau = cv2.cvtColor(frame, cv2.COLOR_BGRA2GRAY)
                    _, binaer = cv2.threshold(grau, 200, 255, cv2.THRESH_BINARY)

                    ergebnis = self.reader.readtext(
                        binaer, detail=0, allowlist='0123456789$Ss'
                    )
                    text = " ".join(ergebnis)
                    preis = self._extrahiere_preis(text)

                    if preis is not None:
                        # Preis-Stabilisierung: nur handeln wenn stabil
                        if preis == letzter_scan_preis:
                            stabil_zaehler += 1
                        else:
                            stabil_zaehler = 1
                            letzter_scan_preis = preis

                        # Erst nach STABIL_SCHWELLE gleichen Scans handeln
                        if stabil_zaehler >= STABIL_SCHWELLE:
                            self._emit("preis", preis)

                            if preis == self.ziel_preis and self.running:
                                self._klicke_smart(klick_x, klick_y)
                                verkauft += 1
                                self._emit("verkauf", {
                                    "nr": verkauft,
                                    "preis": preis,
                                    "zeit": datetime.now()
                                })

                                time.sleep(self.verkauf_pause)
                                # Maus zurueck auf exakte Position (Hover-Effekt)
                                pyautogui.moveTo(klick_x, klick_y, duration=0.1)

                    time.sleep(self.suchpause)

        except Exception as e:
            self._emit("fehler", str(e))
        finally:
            erlauben_sleep()
            self.running = False
            self._emit("stopped", None)


# ══════════════════════════════════════════════════════════════
#  DASHBOARD GUI
# ══════════════════════════════════════════════════════════════
class PixelBotApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("PixelBot Dashboard")
        self.geometry("1100x680")
        self.minsize(900, 580)
        self.configure(fg_color=BG_DARK)

        ctk.set_appearance_mode("dark")

        self.msg_queue = queue.Queue()
        self.engine = BotEngine(self.msg_queue)

        self.preis_verlauf = []  # (timestamp, preis)
        self.verkaufs_log = []   # (zeit, preis, nr)
        self.start_zeit = None
        self.aktueller_preis = None

        self._build_ui()
        self._poll_queue()

        # Globaler Notaus-Hotkey: F6
        keyboard.add_hotkey('F6', self._notaus)
        self._log_append("\u26A0 Notaus: F6")

    # ── UI aufbauen ──────────────────────────────────────────
    def _build_ui(self):
        # Header
        header = ctk.CTkFrame(self, fg_color=BG_CARD, height=56, corner_radius=0)
        header.pack(fill="x")
        header.pack_propagate(False)

        ctk.CTkLabel(
            header, text="\u2b22  PixelBot", font=("Segoe UI", 22, "bold"),
            text_color=ACCENT
        ).pack(side="left", padx=20)

        self.status_label = ctk.CTkLabel(
            header, text="\u25cf  Gestoppt", font=("Segoe UI", 13),
            text_color=DANGER
        )
        self.status_label.pack(side="right", padx=20)

        self.zeit_label = ctk.CTkLabel(
            header, text="", font=("Segoe UI", 12), text_color=TEXT_DIM
        )
        self.zeit_label.pack(side="right", padx=10)

        # Hauptbereich
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=12)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # ── Linke Spalte: Controls ───────────────────────────
        left = ctk.CTkFrame(body, fg_color=BG_CARD, width=220, corner_radius=12)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 10))
        left.grid_propagate(False)

        ctk.CTkLabel(
            left, text="Einstellungen", font=("Segoe UI", 14, "bold"),
            text_color=ACCENT
        ).pack(pady=(18, 12), padx=16, anchor="w")

        # Monitor
        ctk.CTkLabel(left, text="Monitor", text_color=TEXT_DIM,
                     font=("Segoe UI", 11)).pack(padx=16, anchor="w")
        self.monitor_var = ctk.StringVar(value="2")
        ctk.CTkEntry(
            left, textvariable=self.monitor_var, width=180, height=32,
            fg_color=BG_CARD_L, border_color=ACCENT_DIM, text_color=TEXT
        ).pack(padx=16, pady=(2, 10))

        # Zielpreis
        ctk.CTkLabel(left, text="Zielpreis ($)", text_color=TEXT_DIM,
                     font=("Segoe UI", 11)).pack(padx=16, anchor="w")
        self.preis_var = ctk.StringVar(value="15")
        ctk.CTkEntry(
            left, textvariable=self.preis_var, width=180, height=32,
            fg_color=BG_CARD_L, border_color=ACCENT_DIM, text_color=TEXT
        ).pack(padx=16, pady=(2, 10))

        # Suchintervall
        ctk.CTkLabel(left, text="Intervall (s)", text_color=TEXT_DIM,
                     font=("Segoe UI", 11)).pack(padx=16, anchor="w")
        self.intervall_var = ctk.StringVar(value="0.5")
        ctk.CTkEntry(
            left, textvariable=self.intervall_var, width=180, height=32,
            fg_color=BG_CARD_L, border_color=ACCENT_DIM, text_color=TEXT
        ).pack(padx=16, pady=(2, 20))

        # Start / Stop
        self.start_btn = ctk.CTkButton(
            left, text="\u25B6  Starten", width=180, height=42,
            fg_color=DANGER, hover_color=_darker(DANGER), text_color="#fff",
            font=("Segoe UI", 14, "bold"), corner_radius=8,
            command=self._toggle_bot
        )
        self.start_btn.pack(padx=16, pady=(0, 16))


        # Design-Editor Button
        ctk.CTkButton(
            left, text="\u2699  Design", width=180, height=34,
            fg_color=ACCENT_DIM, hover_color=ACCENT, text_color=TEXT,
            font=("Segoe UI", 12), corner_radius=8,
            command=self._open_design_editor
        ).pack(padx=16, pady=(20, 8), side="bottom")

        # ── Mitte: Preis + Chart ─────────────────────────────
        center = ctk.CTkFrame(body, fg_color="transparent")
        center.grid(row=0, column=1, sticky="nsew")
        center.rowconfigure(1, weight=1)
        center.columnconfigure(0, weight=1)

        # Preis-Anzeige
        preis_frame = ctk.CTkFrame(center, fg_color=BG_CARD, height=100,
                                    corner_radius=12)
        preis_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        preis_frame.grid_propagate(False)

        ctk.CTkLabel(
            preis_frame, text="Aktueller Preis",
            font=("Segoe UI", 12), text_color=TEXT_DIM
        ).place(x=20, y=12)

        self.preis_display = ctk.CTkLabel(
            preis_frame, text="---",
            font=("Segoe UI", 44, "bold"), text_color=TEXT
        )
        self.preis_display.place(x=20, y=34)

        self.ziel_badge = ctk.CTkLabel(
            preis_frame, text="Ziel: $15",
            font=("Segoe UI", 13), text_color=ACCENT
        )
        self.ziel_badge.place(x=200, y=52)

        # Chart
        chart_frame = ctk.CTkFrame(center, fg_color=BG_CARD, corner_radius=12)
        chart_frame.grid(row=1, column=0, sticky="nsew")

        ctk.CTkLabel(
            chart_frame, text="Kursverlauf",
            font=("Segoe UI", 13, "bold"), text_color=ACCENT
        ).pack(anchor="w", padx=16, pady=(12, 0))

        self.fig = Figure(figsize=(5, 2.2), dpi=100, facecolor=CHART_BG)
        self.ax = self.fig.add_subplot(111)
        self._style_chart()

        self.canvas = FigureCanvasTkAgg(self.fig, chart_frame)
        self.canvas.get_tk_widget().configure(bg=CHART_BG)
        self.canvas.get_tk_widget().pack(fill="both", expand=True,
                                          padx=12, pady=(4, 12))

        # ── Rechte Spalte: Log + Stats ───────────────────────
        right = ctk.CTkFrame(body, fg_color=BG_CARD, width=260,
                              corner_radius=12)
        right.grid(row=0, column=2, sticky="ns", padx=(10, 0))
        right.grid_propagate(False)

        # Statistiken
        ctk.CTkLabel(
            right, text="Statistiken", font=("Segoe UI", 14, "bold"),
            text_color=ACCENT
        ).pack(pady=(18, 8), padx=16, anchor="w")

        stats_grid = ctk.CTkFrame(right, fg_color="transparent")
        stats_grid.pack(fill="x", padx=16)

        self.stat_labels = {}
        for i, (key, label) in enumerate([
            ("verkauft", "Verkauft"),
            ("gewinn", "Session-Gewinn"),
            ("letzter", "Letzter Verkauf"),
            ("scans", "OCR-Scans"),
        ]):
            ctk.CTkLabel(
                stats_grid, text=label, text_color=TEXT_DIM,
                font=("Segoe UI", 11)
            ).grid(row=i, column=0, sticky="w", pady=2)
            lbl = ctk.CTkLabel(
                stats_grid, text="0", text_color=TEXT,
                font=("Segoe UI", 12, "bold")
            )
            lbl.grid(row=i, column=1, sticky="e", pady=2, padx=(20, 0))
            self.stat_labels[key] = lbl

        self.scan_count = 0

        # Trennlinie
        ctk.CTkFrame(right, fg_color=ACCENT_DIM, height=1).pack(
            fill="x", padx=16, pady=12
        )

        # Verkaufslog
        ctk.CTkLabel(
            right, text="Verkaufslog", font=("Segoe UI", 13, "bold"),
            text_color=ACCENT
        ).pack(padx=16, anchor="w")

        self.log_text = ctk.CTkTextbox(
            right, fg_color=BG_CARD_L, text_color=TEXT,
            font=("Consolas", 11), corner_radius=8,
            border_width=0, wrap="word"
        )
        self.log_text.pack(fill="both", expand=True, padx=12, pady=(8, 12))
        self.log_text.configure(state="disabled")

        # Micro-Bevels anwenden
        self._add_micro_bevel(left)
        self._add_micro_bevel(preis_frame)
        self._add_micro_bevel(chart_frame)
        self._add_micro_bevel(right)

    def _add_micro_bevel(self, parent, corner_radius=12):
        """Fuegt eine subtile Lichtkante (Micro-Bevel) oben im Panel hinzu"""
        bevel = tk.Frame(parent, height=1, bg="#3A4B66")
        bevel.place(x=corner_radius, y=1, relwidth=1, width=-(corner_radius*2))

    # ── Chart stylen ─────────────────────────────────────────
    def _style_chart(self):
        self.ax.set_facecolor(CHART_BG)
        for spine in self.ax.spines.values():
            spine.set_color(ACCENT_DIM)
            spine.set_linewidth(0.5)
        self.ax.tick_params(colors=TEXT_DIM, labelsize=8)
        self.ax.set_ylabel("Preis ($)", color=TEXT_DIM, fontsize=9)
        self.fig.subplots_adjust(left=0.1, right=0.96, top=0.92, bottom=0.2)

    def _update_chart(self):
        if len(self.preis_verlauf) < 2:
            return
        self.ax.clear()
        self._style_chart()

        zeiten = [p[0] for p in self.preis_verlauf]
        preise = np.array([p[1] for p in self.preis_verlauf])
        
        start_time = zeiten[0]
        x_seconds = np.array([(t - start_time).total_seconds() for t in zeiten])
        max_time = x_seconds[-1] if len(x_seconds) > 0 else 0
        
        if max_time < 120:
            x_vals = x_seconds
            self.ax.set_xlabel("Zeit (Sekunden)", color=TEXT_DIM, fontsize=9)
            divisor = 1.0
        elif max_time < 7200:
            x_vals = x_seconds / 60.0
            self.ax.set_xlabel("Zeit (Minuten)", color=TEXT_DIM, fontsize=9)
            divisor = 60.0
        else:
            x_vals = x_seconds / 3600.0
            self.ax.set_xlabel("Zeit (Stunden)", color=TEXT_DIM, fontsize=9)
            divisor = 3600.0

        # Gradient-Fill unter der Kurve
        y_steps = np.linspace(0, 16, 60)
        for y_base in y_steps:
            clipped_y = np.maximum(preise, y_base)
            self.ax.fill_between(
                x_vals, y_base, clipped_y, 
                color=CHART_LINE, alpha=0.015, step='post'
            )

        # Dünne, scharfe eckige Linie
        self.ax.step(x_vals, preise, where='post', color=CHART_LINE, linewidth=1.0)

        # Subtiler Glow hinter der Linie
        self.ax.step(x_vals, preise, where='post', color=CHART_LINE, linewidth=3.0, alpha=0.15)

        # Zielpreis-Linie
        zp = self.engine.ziel_preis
        self.ax.axhline(y=zp, color=ACCENT, linewidth=1, linestyle="--", alpha=0.6)

        # Verkaufs-Markierungen
        for vl in self.verkaufs_log:
            vl_time = vl[0]
            vl_sec = (vl_time - start_time).total_seconds()
            x_vl = vl_sec / divisor
            self.ax.plot(x_vl, vl[1], 'v', color=ACCENT, markersize=8)

        self.ax.set_xlim(0, max(np.max(x_vals), 1))
        self.ax.set_ylim(0, 16)
        
        # Ensure x-axis shows only positive values and looks clean
        self.ax.tick_params(axis='x', colors=TEXT_DIM, labelsize=8)
        self.canvas.draw_idle()

    # ── Bot starten / stoppen ────────────────────────────────
    def _toggle_bot(self):
        if self.engine.running:
            self.engine.stop()
        else:
            try:
                self.engine.monitor_nr = int(self.monitor_var.get())
                self.engine.ziel_preis = int(self.preis_var.get())
                self.engine.suchpause = float(self.intervall_var.get())
            except ValueError:
                return
            self.ziel_badge.configure(text=f"Ziel: ${self.engine.ziel_preis}")
            self.preis_verlauf.clear()
            self.verkaufs_log.clear()
            self.scan_count = 0
            self.start_zeit = datetime.now()
            self.engine.start()



    # ── Queue abfragen ───────────────────────────────────────
    def _poll_queue(self):
        chart_dirty = False
        try:
            while True:
                typ, daten = self.msg_queue.get_nowait()

                if typ == "preis":
                    self.aktueller_preis = daten
                    farbe = SUCCESS if daten == self.engine.ziel_preis else TEXT
                    self.preis_display.configure(
                        text=f"${daten}", text_color=farbe
                    )
                    self.preis_verlauf.append((datetime.now(), daten))
                    self.scan_count += 1
                    chart_dirty = True

                elif typ == "verkauf":
                    nr = daten["nr"]
                    preis = daten["preis"]
                    zeit = daten["zeit"]
                    self.verkaufs_log.append((zeit, preis, nr))
                    self.stat_labels["verkauft"].configure(text=str(nr))
                    self.stat_labels["letzter"].configure(
                        text=zeit.strftime("%H:%M:%S")
                    )
                    self._log_append(
                        f"[{zeit.strftime('%H:%M:%S')}] "
                        f"${preis} verkauft (#{nr})"
                    )

                elif typ == "started":
                    self.status_label.configure(
                        text="\u25cf  Aktiv", text_color=SUCCESS
                    )
                    self.start_btn.configure(
                        text="\u25A0  Stoppen",
                        fg_color=_darker(DANGER, 0.6), hover_color=_darker(DANGER, 0.4)
                    )
                    self._log_append("Bot gestartet")

                elif typ == "stopped":
                    self.status_label.configure(
                        text="\u25cf  Gestoppt", text_color=DANGER
                    )
                    self.start_btn.configure(
                        text="\u25B6  Starten",
                        fg_color=DANGER, hover_color=_darker(DANGER)
                    )
                    self._log_append("Bot gestoppt")

                elif typ == "fehler":
                    self._log_append(f"FEHLER: {daten}")

                elif typ == "status":
                    self._log_append(daten)

        except queue.Empty:
            pass

        if chart_dirty:
            self._update_chart()
            self.stat_labels["scans"].configure(text=str(self.scan_count))

        # Laufzeit aktualisieren
        if self.start_zeit and self.engine.running:
            delta = datetime.now() - self.start_zeit
            h, r = divmod(int(delta.total_seconds()), 3600)
            m, s = divmod(r, 60)
            self.zeit_label.configure(text=f"Sitzung: {h:02d}:{m:02d}:{s:02d}")

        self.after(200, self._poll_queue)

    def _log_append(self, text):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    # ── Design-Editor ────────────────────────────────────────
    def _open_design_editor(self):
        """Oeffnet ein Fenster mit allen Farben + Farbwaehler."""
        win = ctk.CTkToplevel(self)
        win.title("Design-Editor")
        win.geometry("420x520")
        win.configure(fg_color=BG_DARK)
        win.resizable(False, False)
        win.attributes("-topmost", True)

        ctk.CTkLabel(
            win, text="\u2699  Farben anpassen",
            font=("Segoe UI", 16, "bold"), text_color=ACCENT
        ).pack(pady=(16, 12))

        # Beschreibungen fuer die Variablen
        labels = {
            "BG_DARK": "Hintergrund dunkel",
            "BG_CARD": "Karten-Hintergrund",
            "BG_CARD_L": "Karten hell",
            "ACCENT": "Akzent (Gold)",
            "ACCENT_DIM": "Akzent gedimmt",
            "TEXT": "Text hell",
            "TEXT_DIM": "Text gedimmt",
            "SUCCESS": "Erfolg (Gruen)",
            "DANGER": "Gefahr (Rot)",
            "CHART_LINE": "Chart-Linie",
            "CHART_BG": "Chart-Hintergrund",
        }

        scroll = ctk.CTkScrollableFrame(
            win, fg_color=BG_CARD, corner_radius=10
        )
        scroll.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        farben = lade_farben()
        eintraege = {}

        for key, beschreibung in labels.items():
            row = ctk.CTkFrame(scroll, fg_color="transparent")
            row.pack(fill="x", pady=3)

            ctk.CTkLabel(
                row, text=beschreibung, text_color=TEXT_DIM,
                font=("Segoe UI", 11), width=150, anchor="w"
            ).pack(side="left", padx=(8, 4))

            var = ctk.StringVar(value=farben.get(key, "#000000"))
            entry = ctk.CTkEntry(
                row, textvariable=var, width=90, height=28,
                fg_color=BG_CARD_L, border_color=ACCENT_DIM,
                text_color=TEXT, font=("Consolas", 11)
            )
            entry.pack(side="left", padx=4)

            # Farb-Vorschau als Button (klickbar -> Farbwaehler)
            preview = tk.Frame(row, width=28, height=28, bg=farben.get(key, "#000"))
            preview.pack(side="left", padx=4)
            preview.pack_propagate(False)

            def _pick(v=var, p=preview):
                farbe = colorchooser.askcolor(
                    initialcolor=v.get(), title="Farbe waehlen"
                )
                if farbe[1]:
                    v.set(farbe[1])
                    p.configure(bg=farbe[1])

            preview.bind("<Button-1>", lambda e, fn=_pick: fn())

            # Entry-Aenderung -> Vorschau aktualisieren
            def _on_change(*args, v=var, p=preview):
                try:
                    p.configure(bg=v.get())
                except tk.TclError:
                    pass
            var.trace_add("write", _on_change)

            eintraege[key] = var

        # Buttons
        btn_frame = ctk.CTkFrame(win, fg_color="transparent")
        btn_frame.pack(fill="x", padx=16, pady=(0, 16))

        def _anwenden():
            neue = {k: v.get() for k, v in eintraege.items()}
            speichere_farben(neue)
            self._apply_farben(neue)

        ctk.CTkButton(
            btn_frame, text="Anwenden + Speichern", width=180, height=36,
            fg_color=SUCCESS, hover_color=_darker(SUCCESS), text_color="#fff",
            font=("Segoe UI", 13, "bold"), corner_radius=8,
            command=_anwenden
        ).pack(side="left", padx=(0, 8))

        def _reset():
            for k, v in eintraege.items():
                v.set(FARB_DEFAULTS[k])

        ctk.CTkButton(
            btn_frame, text="Defaults", width=100, height=36,
            fg_color=ACCENT_DIM, hover_color=ACCENT, text_color=TEXT,
            font=("Segoe UI", 12), corner_radius=8,
            command=_reset
        ).pack(side="left")

    def _apply_farben(self, farben):
        """Wendet neue Farben live an - baut die UI komplett neu auf."""
        global BG_DARK, BG_CARD, BG_CARD_L, ACCENT, ACCENT_DIM
        global TEXT, TEXT_DIM, SUCCESS, DANGER, CHART_LINE, CHART_BG, C

        C = farben
        BG_DARK    = farben["BG_DARK"]
        BG_CARD    = farben["BG_CARD"]
        BG_CARD_L  = farben["BG_CARD_L"]
        ACCENT     = farben["ACCENT"]
        ACCENT_DIM = farben["ACCENT_DIM"]
        TEXT       = farben["TEXT"]
        TEXT_DIM   = farben["TEXT_DIM"]
        SUCCESS    = farben["SUCCESS"]
        DANGER     = farben["DANGER"]
        CHART_LINE = farben["CHART_LINE"]
        CHART_BG   = farben["CHART_BG"]

        # Hauptfenster-Hintergrund
        self.configure(fg_color=BG_DARK)

        # Alle Kind-Widgets entfernen und UI neu aufbauen
        for widget in self.winfo_children():
            # Design-Editor-Fenster nicht schliessen
            if isinstance(widget, ctk.CTkToplevel):
                continue
            widget.destroy()

        self._build_ui()
        self._log_append("Design aktualisiert!")

    def _notaus(self):
        """Notaus: Stoppt den Bot sofort (F6 Hotkey)."""
        self.engine.stop()
        erlauben_sleep()
        # UI-Update muss im Hauptthread passieren
        self.after(0, lambda: self._log_append("\u26D4 NOTAUS! Bot gestoppt (F6)"))
        self.after(0, lambda: self.status_label.configure(
            text="\u25cf  NOTAUS", text_color=DANGER
        ))

    def on_closing(self):
        keyboard.unhook_all()
        self.engine.stop()
        erlauben_sleep()
        self.destroy()


if __name__ == "__main__":
    app = PixelBotApp()
    app.protocol("WM_DELETE_WINDOW", app.on_closing)
    app.mainloop()
