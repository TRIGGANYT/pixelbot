import pyautogui
import time
import random
import numpy as np
import cv2
import mss
import os
import re
import easyocr
from datetime import datetime

# ============================================================
#  KONFIGURATION
# ============================================================

# Welcher Monitor? (1 = erster, 2 = zweiter, 0 = automatisch erkennen)
# Dein Spiel ist auf Monitor 2 (links, Position 0,0)
MONITOR_NR = 2

# Bei welchem Preis soll verkauft werden?
ZIEL_PREIS = 15

# Feste Klick-Position fuer den Verkaufsknopf (relativ zum Monitor)
VERKAUFSKNOPF_X = 968
VERKAUFSKNOPF_Y = 816

# Bereich wo "Aktueller Preis: $XX" angezeigt wird (relativ zum Monitor)
# Format: (x, y, breite, hoehe) - NUR die Preiszeile, nicht mehr!
# Debug-Bild zeigte: Text war unten abgeschnitten -> y nach unten, hoehe groesser
PREIS_TEXT_BEREICH = (520, 320, 720, 110)

# Zufaelliger Versatz beim Klicken (Pixel)
KLICK_VERSATZ = 4

# Wartezeit nach einem Verkauf (Sekunden)
VERKAUF_PAUSE = 1.5

# Suchintervall (Sekunden) - wie oft der Preis gelesen wird
SUCHPAUSE = 0.5

# Countdown vor dem Start (Sekunden)
COUNTDOWN = 5

# Notaus: Maus in diesen Bereich (Pixel von Ecke oben-links)
NOTAUS_BEREICH = 5

# ============================================================
#  HILFSFUNKTIONEN
# ============================================================

def log(nachricht):
    """Gibt eine Nachricht mit Zeitstempel aus."""
    jetzt = datetime.now()
    zeit = jetzt.strftime("%H:%M:%S") + f".{jetzt.microsecond // 1000:03d}"
    print(f"[{zeit}] {nachricht}")


def pruefe_notaus():
    """Prueft ob die Maus in der oberen linken Ecke ist."""
    x, y = pyautogui.position()
    if x <= NOTAUS_BEREICH and y <= NOTAUS_BEREICH:
        raise SystemExit("NOTAUS")


def extrahiere_preis(text):
    """
    Extrahiert den Preis aus OCR-Text.
    Da allowlist nur Zahlen/$/S erlaubt, ist der Text schon gefiltert.
    """
    # Ersetze S durch $ (haeufiger OCR-Fehler)
    t = text.replace('S', '$').replace('s', '$')

    # Suche nach $XX Pattern
    treffer = re.findall(r'\$\s*(\d+)', t)
    if treffer:
        # Nimm die letzte Zahl (die ist am ehesten der Preis)
        preise = [int(x) for x in treffer if 1 <= int(x) <= 15]
        if preise:
            return preise[-1]

    # Fallback: einfach die letzte Zahl im Text
    treffer = re.findall(r'(\d+)', text)
    if treffer:
        preise = [int(x) for x in treffer if 1 <= int(x) <= 15]
        if preise:
            return preise[-1]

    return None


def finde_spiel_monitor(sct, reader):
    """
    Sucht auf allen Monitoren nach dem Spielfenster
    indem nach 'Preis' oder '$' Text gesucht wird.
    Verwendet einen breiten Suchbereich fuer die Ersterkennung.
    """
    for i in range(1, len(sct.monitors)):
        mon = sct.monitors[i]
        # Breiter Suchbereich fuer die Ersterkennung (Mitte des Bildschirms)
        region = {
            "left": mon["left"] + 300,
            "top": mon["top"] + 150,
            "width": 1300,
            "height": 400
        }
        try:
            screenshot = sct.grab(region)
            frame = np.array(screenshot)[:, :, :3]  # BGRA -> BGR

            ergebnis = reader.readtext(frame, detail=0)
            text = " ".join(ergebnis).lower()

            if "preis" in text or "$" in text or "aktuell" in text:
                log(f"  Spiel gefunden auf Monitor {i}! (Text: {text[:60]})")
                return i
        except Exception:
            pass

    return None


# ============================================================
#  HAUPTPROGRAMM
# ============================================================

def main():
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0

    log("=" * 50)
    log("  PIXELBOT - OCR Verkaeufer")
    log("=" * 50)
    log(f"Zielpreis: ${ZIEL_PREIS}")
    log("")

    # OCR-Engine laden (dauert beim ersten Mal etwas)
    log("Lade OCR-Engine (EasyOCR)...")
    log("(Beim ersten Start werden Modelle heruntergeladen)")
    reader = easyocr.Reader(['de', 'en'], gpu=False, verbose=False)
    log("OCR bereit!")
    log("")

    # Monitor-Informationen
    with mss.MSS() as sct:
        anzahl_monitore = len(sct.monitors) - 1
        log(f"Erkannte Monitore: {anzahl_monitore}")

        for i, mon in enumerate(sct.monitors):
            if i == 0:
                continue
            log(f"  Monitor {i}: {mon['width']}x{mon['height']} "
                f"an Position ({mon['left']}, {mon['top']})")

        # Monitor bestimmen
        ziel_mon = MONITOR_NR
        if ziel_mon == 0:
            log("")
            log("Suche Spielfenster auf allen Monitoren...")
            gefunden = finde_spiel_monitor(sct, reader)
            if gefunden:
                ziel_mon = gefunden
            else:
                log("Spiel nicht gefunden! Verwende Monitor 1.")
                log("Stelle sicher, dass das Benzin-Verkauf-Fenster offen ist.")
                ziel_mon = 1

        if ziel_mon < 1 or ziel_mon > anzahl_monitore:
            log(f"FEHLER: Monitor {ziel_mon} existiert nicht!")
            return

        basis_monitor = sct.monitors[ziel_mon]
        log(f"Ueberwache Monitor {ziel_mon}: "
            f"{basis_monitor['width']}x{basis_monitor['height']}")

    # Countdown
    log("")
    log(f"Start in {COUNTDOWN}s... (NOTAUS: Maus oben-links | Strg+C)")
    for i in range(COUNTDOWN, 0, -1):
        log(f"  {i}...")
        time.sleep(1)

    log(f"Suche nach Preis ${ZIEL_PREIS}!")
    log("")

    verkauft = 0
    letzter_preis = None
    letzte_afk_aktion = time.time()
    AFK_INTERVALL = 600  # 10 Minuten

    with mss.MSS() as sct:
        basis_monitor = sct.monitors[ziel_mon]
        mon_left = basis_monitor["left"]
        mon_top = basis_monitor["top"]

        # OCR-Region: nur der Preistext-Bereich
        ocr_region = {
            "left": mon_left + PREIS_TEXT_BEREICH[0],
            "top": mon_top + PREIS_TEXT_BEREICH[1],
            "width": PREIS_TEXT_BEREICH[2],
            "height": PREIS_TEXT_BEREICH[3]
        }

        # Klick-Position vorberechnen
        klick_base_x = mon_left + VERKAUFSKNOPF_X
        klick_base_y = mon_top + VERKAUFSKNOPF_Y

        # Maus auf Verkaufsbutton parken (Hover-Effekt aktivieren)
        pyautogui.moveTo(klick_base_x, klick_base_y, duration=0.2)
        log("Maus auf Verkaufsbutton geparkt (Hover-Effekt)")

        while True:
            try:
                pruefe_notaus()

                # Anti-AFK pruefen
                jetzt = time.time()
                if jetzt - letzte_afk_aktion >= AFK_INTERVALL:
                    log("Anti-AFK: Leertaste druecken")
                    pyautogui.press('space')
                    time.sleep(0.3)
                    pyautogui.moveTo(klick_base_x, klick_base_y, duration=0.1)
                    letzte_afk_aktion = jetzt

                # Kleinen Screenshot nur vom Preistext-Bereich
                screenshot = sct.grab(ocr_region)
                frame = np.array(screenshot)

                # Debug: Ersten Screenshot speichern
                if verkauft == 0 and not hasattr(main, '_debug_saved'):
                    debug_pfad = os.path.join(
                        os.path.dirname(os.path.abspath(__file__)),
                        'debug_ocr_bereich.png'
                    )
                    cv2.imwrite(debug_pfad, frame)
                    log(f"Debug-Screenshot gespeichert: {debug_pfad}")
                    main._debug_saved = True

                # Vorverarbeitung: weissen Text isolieren
                grau = cv2.cvtColor(frame, cv2.COLOR_BGRA2GRAY)
                # Threshold: nur helle Pixel (weisser Text) behalten
                _, binaer = cv2.threshold(grau, 200, 255, cv2.THRESH_BINARY)

                # OCR: Text lesen (nur Zahlen und $ erlauben)
                ergebnis = reader.readtext(
                    binaer, detail=0,
                    allowlist='0123456789$Ss'
                )
                text = " ".join(ergebnis)

                # Preis extrahieren
                preis = extrahiere_preis(text)

                if preis is not None:
                    log(f"Aktueller Preis: ${preis}  (OCR: '{text[:40]}')")
                else:
                    log(f"Kein Preis erkannt  (OCR: '{text[:40]}')")

                if preis == ZIEL_PREIS:
                    # SOFORT KLICKEN!
                    ax = klick_base_x + random.randint(-KLICK_VERSATZ, KLICK_VERSATZ)
                    ay = klick_base_y + random.randint(-KLICK_VERSATZ, KLICK_VERSATZ)
                    pyautogui.click(x=ax, y=ay)

                    verkauft += 1
                    log(f"$$$ [{verkauft}] Preis ${preis} -> VERKAUFT!")

                    letzte_afk_aktion = time.time()  # Verkauf zaehlt als Aktivitaet
                    time.sleep(VERKAUF_PAUSE)
                    # Maus zurueck auf Button (Hover-Effekt)
                    pyautogui.moveTo(klick_base_x, klick_base_y, duration=0.1)
                    letzter_preis = None  # Reset nach Verkauf
                else:
                    time.sleep(SUCHPAUSE)

            except SystemExit:
                log("NOTAUS! Bot gestoppt.")
                break

            except KeyboardInterrupt:
                log("Bot gestoppt (Strg+C).")
                break

            except Exception as fehler:
                log(f"Fehler: {fehler}")
                time.sleep(1)

    log("")
    log(f"Gesamt verkauft: {verkauft}")
    log("Bot beendet.")


if __name__ == "__main__":
    main()