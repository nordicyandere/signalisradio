import math
import os
import random
import re
import ssl
import struct
import threading
import time
import urllib.request
from dataclasses import dataclass
from typing import Optional

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Line, Rectangle, Triangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex, platform

if platform != "android":
    Window.size = (940, 540)

try:
    import pykakasi
    _KAKASI = pykakasi.kakasi()
except Exception:
    _KAKASI = None

IS_ANDROID = (platform == "android")
if IS_ANDROID:
    from jnius import autoclass, PythonJavaClass, java_method
    AudioFormat = autoclass("android.media.AudioFormat")
    AudioManager = autoclass("android.media.AudioManager")
    AudioTrack = autoclass("android.media.AudioTrack")
    MediaPlayer = autoclass("android.media.MediaPlayer")
    AudioAttributesBuilder = autoclass("android.media.AudioAttributes$Builder")
    AudioAttributes = autoclass("android.media.AudioAttributes")
    Visualizer = autoclass("android.media.audiofx.Visualizer")
    Uri = autoclass("android.net.Uri")
    HashMap = autoclass("java.util.HashMap")
    PythonActivity = autoclass("org.kivy.android.PythonActivity")



def to_romaji(text: str) -> str:
    """Converts Japanese characters to Romaji; returns empty string if already ASCII."""
    if _KAKASI is None or not text:
        return ""
    if not re.search(r"[\u3040-\u30ff\u4e00-\u9faf]", text):
        return ""
    try:
        items = _KAKASI.convert(text)
        joined = " ".join(item["hepburn"] for item in items if item.get("hepburn", "").strip())
        joined = re.sub(r"\s+([-\/.,!?])", r"\1", joined)
        joined = re.sub(r"([-\/])\s+", r"\1 ", joined)
        return joined.strip().title()
    except Exception:
        return ""


@dataclass
class Station:
    freq: float
    name: str
    genre: str
    stream_url: str
    callsign: str


STATIONS = [
    Station(64.500, "LOFI // CHILL BEATS", "Lofi", "https://" + "streams.ilovemusic.de/iloveradio17.mp3", "EULR-01"),
    Station(96.000, "NIGHTRIDE FM // SYNTHWAVE", "Synthwave", "https://" + "stream.nightride.fm/nightride.mp3", "LSTR-512"),
    Station(128.400, "LISTEN.MOE // J-POP", "J-Pop", "https://" + "listen.moe/fallback", "ARAR-08"),
    Station(160.000, "RADIO SWISS CLASSIC", "Classical", "https://" + "stream.srg-ssr.ch/m/rsc_de/mp3_128", "KLBR-03"),
    Station(198.500, "THISTLE RADIO // CELTIC", "Celtic", "https://" + "ice5.somafm.com/thistle-128-mp3", "STAR-14"),
    Station(232.000, "ANCIENT FM // MEDIEVAL", "Medieval", "http://" + "mediaserv73.live-streams.nl:8058/stream", "FLKR-01"),
    Station(264.000, "MORSEOPS // CW 20 WPM", "Morse", "https://" + "stream.morseops.com/20wpm.mp3", "MNHR-04"),
    Station(296.000, "CONET // NUMBERS STATION", "Numbers", "http://" + "broadcast.sonologic.net/numberstations.mp3", "ADLR-01"),
    Station(312.000, "PENROSE-512 // CW BEACON", "Beacon", "morse://cw", "LSTR-00"),
]



class AndroidStaticSynthesizer:
    """Generates looping shortwave static via Android native AudioTrack."""

    def __init__(self, sample_rate: int = 22050):
        self.sample_rate = sample_rate
        self.enabled = False
        self.track = None

        if IS_ANDROID:
            try:
                pcm_bytes = self._build_static_pcm(duration_sec=2.0)
                buf_size = len(pcm_bytes)
                self.track = AudioTrack(
                    AudioManager.STREAM_MUSIC,
                    sample_rate,
                    AudioFormat.CHANNEL_OUT_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    buf_size,
                    AudioTrack.MODE_STATIC,
                )
                self.track.write(pcm_bytes, 0, buf_size)
                self.track.setLoopPoints(0, buf_size // 2, -1)
                self.track.setVolume(0.0)
                self.track.play()
                self.enabled = True
            except Exception as e:
                print(f"[ANDROID-STATIC] Init error: {e}")
                self.enabled = False
        else:
            try:
                import pygame
                os.environ.setdefault("SDL_AUDIODRIVER", "directsound")
                pygame.mixer.init(frequency=sample_rate, size=-16, channels=1, buffer=1024)
                pcm_bytes = self._build_static_pcm(duration_sec=2.0)
                self._pg_sound = pygame.mixer.Sound(buffer=pcm_bytes)
                self._pg_channel = pygame.mixer.Channel(0)
                self.enabled = True
            except Exception:
                self.enabled = False


    def _build_static_pcm(self, duration_sec: float) -> bytes:
        num_samples = int(self.sample_rate * duration_sec)
        buf = bytearray()
        lowpass = 0.0
        for i in range(num_samples):
            t = i / self.sample_rate
            white = random.uniform(-1.0, 1.0)
            lowpass = 0.72 * lowpass + 0.28 * white
            crackle = random.uniform(-0.9, 0.9) if random.random() < 0.004 else 0.0
            hum = 0.14 * math.sin(2.0 * math.pi * 110.0 * t) + 0.06 * math.sin(2.0 * math.pi * 1450.0 * t)
            sample = max(-1.0, min(1.0, (lowpass * 0.65) + crackle + hum))
            buf.extend(struct.pack("<h", int(sample * 14000)))
        return bytes(buf)

    def set_static_level(self, level: float):
        if not self.enabled:
            return
        clamped = max(0.0, min(1.0, level))
        if IS_ANDROID and self.track is not None:
            try:
                self.track.setVolume(clamped * 0.52)
            except Exception:
                pass
        elif getattr(self, "_pg_channel", None) is not None:
            if clamped <= 0.01:
                self._pg_channel.stop()
            else:
                if not self._pg_channel.get_busy():
                    self._pg_channel.play(self._pg_sound, loops=-1)
                self._pg_channel.set_volume(clamped * 0.52)


    def stop(self):
        if self.enabled and self.track is not None:
            try:
                self.track.stop()
                self.track.release()
            except Exception:
                pass
class AndroidMorseSynthesizer:
    """Synthesizes 650 Hz CW Morse beacon tones on Android via AudioTrack."""

    MORSE_MAP = {
        "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.",
        "G": "--.", "H": "....", "I": "..", "J": ".---", "K": "-.-", "L": ".-..",
        "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
        "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
        "Y": "-.--", "Z": "--..", "0": "-----", "1": ".----", "2": "..---",
        "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...",
        "8": "---..", "9": "----.", "/": "-..-.", "-": "-....-"
    }

    MESSAGES = [
        "CQ CQ DE LSTR-512 // PENROSE-512 CARRIER ACTIVE // K",
        "VVV DE AEON-04 // ACHTUNG // 854 092 417 330 // AR",
        "CQ DE MNHR-04 // LONGWAVE BEACON NOMINAL // K",
        "DE FLKR-01 // REMEMBER OUR PROMISE // 512 512 // SK",
    ]

    def __init__(self, sample_rate: int = 22050):
        self.sample_rate = sample_rate
        self.active = False
        self.volume = 0.0
        self.current_message = ""
        self.full_sentence = ""
        self.tone_active = False
        self._stop_event = threading.Event()
        self.enabled = False
        self.track = None

        if IS_ANDROID:
            try:
                min_buf = AudioTrack.getMinBufferSize(
                    sample_rate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT
                )
                self.track = AudioTrack(
                    AudioManager.STREAM_MUSIC,
                    sample_rate,
                    AudioFormat.CHANNEL_OUT_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    max(min_buf, 4096),
                    AudioTrack.MODE_STREAM,
                )
                self.track.play()
                self.enabled = True
            except Exception as e:
                print(f"[ANDROID-MORSE] Init error: {e}")

        self._dit_pcm = self._build_tone_pcm(0.065)
        self._dah_pcm = self._build_tone_pcm(0.195)
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def _build_tone_pcm(self, duration: float, freq: float = 650.0) -> bytes:
        num_samples = int(self.sample_rate * duration)
        ramp = int(self.sample_rate * 0.006)
        buf = bytearray()
        for i in range(num_samples):
            env = 1.0
            if i < ramp:
                env = i / ramp
            elif i > num_samples - ramp:
                env = (num_samples - i) / ramp
            val = math.sin(2.0 * math.pi * freq * (i / self.sample_rate)) * env
            buf.extend(struct.pack("<h", int(val * 16000)))
        return bytes(buf)

    def set_state(self, active: bool, volume: float):
        self.active = active
        self.volume = max(0.0, min(1.0, volume))
        if self.enabled and self.track is not None:
            try:
                self.track.setVolume(self.volume * 0.65 if active else 0.0)
            except Exception:
                pass

    def _worker(self):
        msg_idx = 0
        while not self._stop_event.is_set():
            if not self.active or self.volume <= 0.01:
                self.current_message = ""
                self.full_sentence = ""
                self.tone_active = False
                time.sleep(0.1)
                continue

            msg = self.MESSAGES[msg_idx % len(self.MESSAGES)]
            self.full_sentence = msg
            msg_idx += 1
            decoded_so_far = ""

            for ch in msg:
                if self._stop_event.is_set() or not self.active:
                    break
                decoded_so_far += ch
                self.current_message = f"[CW] {decoded_so_far}"

                if ch == " ":
                    time.sleep(0.26)
                    continue

                code = self.MORSE_MAP.get(ch.upper(), "")
                for symbol in code:
                    if self._stop_event.is_set() or not self.active:
                        break
                    pcm = self._dit_pcm if symbol == "." else self._dah_pcm
                    dur = 0.065 if symbol == "." else 0.195
                    self.tone_active = True
                    if self.enabled and self.track is not None:
                        try:
                            self.track.write(pcm, 0, len(pcm))
                        except Exception:
                            pass
                    time.sleep(dur)
                    self.tone_active = False
                    time.sleep(0.065)
                time.sleep(0.13)

            time.sleep(1.2)

    def stop(self):
        self._stop_event.set()
        if self.enabled and self.track is not None:
            try:
                self.track.stop()
                self.track.release()
            except Exception:
                pass


class MetadataFetcher:
    """Polls live ICY / Shoutcast StreamTitle metadata with SSL bypass."""

    def __init__(self):
        self.target_url: Optional[str] = None
        self.current_track: str = ""
        self.stream_station_name: str = ""
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def set_url(self, url: Optional[str]):
        with self._lock:
            if url != self.target_url:
                self.target_url = url
                self.current_track = ""
                self.stream_station_name = ""

    def get_info(self):
        with self._lock:
            return self.current_track, self.stream_station_name

    def stop(self):
        self._stop_event.set()

    def _worker(self):
        ssl_ctx = ssl._create_unverified_context()
        while not self._stop_event.is_set():
            with self._lock:
                url = self.target_url
            if not url or url.startswith("morse://"):
                time.sleep(0.4)
                continue

            try:
                req = urllib.request.Request(
                    url,
                    headers={
                        "Icy-MetaData": "1",
                        "User-Agent": "VLC/3.0.20 LibVLC/3.0.20",
                    },
                )
                with urllib.request.urlopen(req, timeout=6, context=ssl_ctx) as resp:
                    icy_name = resp.headers.get("icy-name", "").strip()
                    metaint_raw = resp.headers.get("icy-metaint")
                    with self._lock:
                        if self.target_url != url:
                            continue
                        if icy_name:
                            self.stream_station_name = icy_name

                    if metaint_raw and metaint_raw.isdigit():
                        metaint = int(metaint_raw)
                        remaining = metaint
                        while remaining > 0:
                            chunk = resp.read(min(4096, remaining))
                            if not chunk:
                                break
                            remaining -= len(chunk)
                        len_byte = resp.read(1)
                        if len_byte:
                            meta_len = ord(len_byte) * 16
                            if meta_len > 0:
                                raw_meta = resp.read(meta_len)
                                text = raw_meta.decode("utf-8", errors="ignore").rstrip("\x00")
                                match = re.search(r"StreamTitle='(.*?)';", text)
                                if match:
                                    title = match.group(1).strip()
                                    with self._lock:
                                        if self.target_url == url and title:
                                            self.current_track = title
            except Exception:
                pass

            for _ in range(16):
                if self._stop_event.is_set():
                    return
                with self._lock:
                    if self.target_url != url:
                        break
                time.sleep(0.5)
if IS_ANDROID:
    class _OnPreparedListener(PythonJavaClass):
        __javainterfaces__ = ["android/media/MediaPlayer$OnPreparedListener"]
        __javacontext__ = "app"

        def __init__(self, engine):
            super().__init__()
            self.engine = engine

        @java_method("(Landroid/media/MediaPlayer;)V")
        def onPrepared(self, mp):
            self.engine._on_prepared(mp)

if IS_ANDROID:
    class _OnErrorListener(PythonJavaClass):
        __javainterfaces__ = ["android/media/MediaPlayer$OnErrorListener"]
        __javacontext__ = "app"

        def __init__(self, engine):
            super().__init__()
            self.engine = engine

        @java_method("(Landroid/media/MediaPlayer;II)Z")
        def onError(self, mp, what, extra):
            self.engine.last_status = f"MP ERR ({what}, {extra})"
            print(f"[ANDROID-MP] Error what={what}, extra={extra}")
            return True

class AndroidStreamEngine:
    """Streams live internet radio on Android via android.media.MediaPlayer + Visualizer FFT."""

    def __init__(self, num_bars: int = 24):
        self.num_bars = num_bars
        self.bars = [0.0] * num_bars
        self.current_url: Optional[str] = None
        self.player = None
        self.visualizer = None
        self.is_prepared = False
        self.target_vol = 0.0
        self.backend = "ANDROID-MP" if IS_ANDROID else "DESKTOP-SIM"
        self._fft_buf = None

        if IS_ANDROID:
            self._prep_listener = _OnPreparedListener(self)
            self._init_player()
        else:
            try:
                for _vlc_dir in (r"C:\Program Files\VideoLAN\VLC", r"C:\Program Files (x86)\VideoLAN\VLC"):
                    if os.path.isdir(_vlc_dir) and hasattr(os, "add_dll_directory"):
                        os.add_dll_directory(_vlc_dir)
                import vlc
                self._vlc_inst = vlc.Instance("--no-video", "--quiet")
                self._vlc_player = self._vlc_inst.media_player_new()
                self.backend = "DESKTOP-VLC"
            except Exception:
                self._vlc_player = None


    def _init_player(self):
        try:
            self.player = MediaPlayer()
            attrs = (
                AudioAttributesBuilder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                .build()
            )
            self.player.setAudioAttributes(attrs)
            self.player.setOnPreparedListener(self._prep_listener)
        except Exception as e:
            print(f"[ANDROID-MP] Init error: {e}")

    def _on_prepared(self, mp):
        self.is_prepared = True
        try:
            mp.setVolume(self.target_vol, self.target_vol)
            mp.start()
            self._attach_visualizer(mp.getAudioSessionId())
        except Exception as e:
            print(f"[ANDROID-MP] Start error: {e}")

    def _attach_visualizer(self, session_id: int):
        try:
            if self.visualizer is not None:
                self.visualizer.setEnabled(False)
                self.visualizer.release()
                self.visualizer = None
            self.visualizer = Visualizer(session_id)
            cap_size = Visualizer.getCaptureSizeRange()[1]
            self.visualizer.setCaptureSize(cap_size)
            self._fft_buf = bytearray(cap_size)
            self.visualizer.setEnabled(True)
        except Exception as e:
            print(f"[ANDROID-VIZ] Visualizer note: {e}")
            self.visualizer = None

    def tune(self, url: Optional[str]):
        if url == self.current_url:
            return
        self.current_url = url
        self.is_prepared = False
        self.last_status = "TUNING..."

        if IS_ANDROID and self.player is not None:
            try:
                self.player.reset()
            except Exception:
                pass
        elif not IS_ANDROID and getattr(self, "_vlc_player", None) is not None:
            self._vlc_player.stop()

        if not url or url.startswith("morse://"):
            self.last_status = "CW BEACON" if url else "IDLE"
            return

        def _connect_worker(target_url: str):
            final_url = self._resolve_stream_url(target_url)
            if self.current_url != target_url:
                return

            if IS_ANDROID and self.player is not None:
                try:
                    ctx = PythonActivity.mActivity
                    uri = Uri.parse(final_url)
                    headers = HashMap()
                    headers.put("User-Agent", "VLC/3.0.20 LibVLC/3.0.20")
                    headers.put("Icy-MetaData", "0")
                    self.player.setDataSource(ctx, uri, headers)
                    self.player.prepareAsync()
                except Exception as e:
                    self.last_status = f"JNI ERR: {type(e).__name__}"
            elif not IS_ANDROID and getattr(self, "_vlc_player", None) is not None:
                try:
                    media = self._vlc_inst.media_new(final_url)
                    self._vlc_player.set_media(media)
                    self._vlc_player.play()
                    self.is_prepared = True
                except Exception as e:
                    self.last_status = f"VLC ERR: {type(e).__name__}"

        threading.Thread(target=_connect_worker, args=(url,), daemon=True).start()


    def set_volume(self, level: float):
        self.target_vol = max(0.0, min(1.0, level))
        if IS_ANDROID and self.player is not None and self.is_prepared:
            try:
                self.player.setVolume(self.target_vol, self.target_vol)
            except Exception:
                pass
        # Inside set_volume():
        elif not IS_ANDROID and getattr(self, "_vlc_player", None) is not None:
            try:
                if self._vlc_player.is_playing():
                    self._vlc_player.audio_set_volume(int(self.target_vol * 100))
            except Exception:
                pass


    def update_fft(self, phase: float, strength: float, morse_tone: bool):
        if IS_ANDROID and self.visualizer is not None and self.is_prepared and self.target_vol > 0.02:
            try:
                status = self.visualizer.getFft(self._fft_buf)
                if status == Visualizer.SUCCESS:
                    n = len(self._fft_buf) // 2
                    step = max(1, (n // 2) // self.num_bars)
                    for i in range(self.num_bars):
                        idx = min(n - 1, 1 + i * step)
                        re_b = self._fft_buf[2 * idx]
                        im_b = self._fft_buf[2 * idx + 1]
                        re_s = re_b - 256 if re_b > 127 else re_b
                        im_s = im_b - 256 if im_b > 127 else im_b
                        mag = math.hypot(re_s, im_s) / 90.0
                        norm = min(1.0, math.log1p(mag * (1.0 + i * 0.12) * 3.0) / 1.8)
                        self.bars[i] = max(norm, self.bars[i] * 0.68 + norm * 0.32)
                    return
            except Exception:
                pass

        for i in range(self.num_bars):
            if morse_tone:
                cw_bell = math.exp(-((i - 5) ** 2) / 3.5)
                target = cw_bell * 0.85
            elif strength > 0.12:
                center_bell = math.exp(-((i - self.num_bars / 2) ** 2) / 28.0)
                wave = abs(math.sin(phase + i * 0.45)) * 0.65 + random.uniform(0.1, 0.35)
                target = center_bell * wave * (0.35 + 0.65 * strength)
            else:
                target = random.uniform(0.03, 0.16)
            self.bars[i] = max(target, self.bars[i] * 0.68 + target * 0.32)

    def stop(self):
        self.current_url = None
        self.is_prepared = False
        if IS_ANDROID:
            try:
                if self.visualizer is not None:
                    self.visualizer.setEnabled(False)
                    self.visualizer.release()
                    self.visualizer = None
                if self.player is not None:
                    self.player.stop()
                    self.player.reset()
            except Exception:
                pass

    STRICT_ANDROID_TEST = True  # Enforces Android MediaPlayer rules even when testing on PC

    def _resolve_stream_url(self, target_url: str) -> str:
        """Resolves redirects and validates stream compatibility for Android MediaPlayer."""
        try:
            ssl_ctx = ssl._create_unverified_context()
            req = urllib.request.Request(
                target_url,
                headers={"User-Agent": "VLC/3.0.20 LibVLC/3.0.20"},
            )
            with urllib.request.urlopen(req, timeout=5, context=ssl_ctx) as resp:
                final_url = resp.geturl()
                ctype = resp.headers.get("Content-Type", "").lower()
                # Check if stream is MP3/AAC (formats Android MediaPlayer natively supports)
                if self.STRICT_ANDROID_TEST and not any(
                    t in ctype for t in ("audio/", "mpeg", "aac", "ogg", "octet-stream")
                ):
                    self.last_status = f"BAD TYPE: {ctype[:18]}"
                    return ""
                self.last_status = f"OK ({resp.status}) {ctype.split('/')[-1][:8]}"
                return final_url
        except Exception as e:
            self.last_status = f"NET ERR: {type(e).__name__}"
            return ""

				
				
C_BG_DARK = get_color_from_hex("#08080A")
C_PANEL_BG = get_color_from_hex("#101014")
C_ORANGE = get_color_from_hex("#E84A1B")
C_ORANGE_DIM = get_color_from_hex("#6E230E")
C_AMBER = get_color_from_hex("#FF6A2B")
C_CYAN = get_color_from_hex("#38C6D9")
C_TEXT_LIGHT = get_color_from_hex("#D8D6D0")
C_TEXT_DIM = get_color_from_hex("#6D6B68")
C_BADGE_ON = get_color_from_hex("#26110B")


class BorderedBox(BoxLayout):
    def __init__(self, bg_color=C_PANEL_BG, border_color=C_ORANGE, border_width=1.5, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            self._bg_inst = Color(*bg_color)
            self._rect = Rectangle(pos=self.pos, size=self.size)
            self._bd_inst = Color(*border_color)
            self._line = Line(rectangle=(self.x, self.y, self.width, self.height), width=border_width)
        self.bind(pos=self._update_rect, size=self._update_rect)

    def _update_rect(self, *_):
        self._rect.pos = self.pos
        self._rect.size = self.size
        self._line.rectangle = (self.x, self.y, self.width, self.height)


class ScaleCanvas(Widget):
    def __init__(self, app_ref, **kwargs):
        super().__init__(**kwargs)
        self.app_ref = app_ref
        self.bind(pos=self.redraw, size=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        w, h = self.width, self.height
        if w <= 10:
            return
        x0, y0 = self.x, self.y
        min_f = self.app_ref.MIN_FREQ
        max_f = self.app_ref.MAX_FREQ
        bw = self.app_ref.LOCK_BANDWIDTH

        with self.canvas:
            Color(*C_TEXT_DIM)
            Line(points=[x0 + 8, y0 + h * 0.42, x0 + w - 8, y0 + h * 0.42], width=1)
            for mark in range(50, 336, 25):
                mx = x0 + 8 + ((mark - min_f) / (max_f - min_f)) * (w - 16)
                Line(points=[mx, y0 + h * 0.28, mx, y0 + h * 0.56], width=1)

            for st in STATIONS:
                sx = x0 + 8 + ((st.freq - min_f) / (max_f - min_f)) * (w - 16)
                bw_px = (bw / (max_f - min_f)) * (w - 16)
                Color(*C_ORANGE_DIM)
                Line(points=[max(x0 + 8, sx - bw_px), y0 + h * 0.42, min(x0 + w - 8, sx + bw_px), y0 + h * 0.42], width=2.2)
                Color(*C_CYAN)
                Rectangle(pos=(sx - 2, y0 + h * 0.30), size=(4, h * 0.24))

            nx = x0 + 8 + ((self.app_ref.freq - min_f) / (max_f - min_f)) * (w - 16)
            Color(*C_AMBER)
            Triangle(points=[nx - 5, y0 + 4, nx + 5, y0 + 4, nx, y0 + h * 0.36])


class FFTCanvas(Widget):
    def __init__(self, app_ref, **kwargs):
        super().__init__(**kwargs)
        self.app_ref = app_ref
        self.bind(pos=self.redraw, size=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        w, h = self.width, self.height
        if w <= 10 or h <= 10:
            return
        x0, y0 = self.x, self.y
        bars = 24
        bar_w = max(3, (w - 16) / bars)
        levels = self.app_ref.stream_engine.bars

        with self.canvas:
            Color(*C_BG_DARK)
            Rectangle(pos=self.pos, size=self.size)
            Color(*C_ORANGE_DIM)
            Line(rectangle=(x0, y0, w, h), width=1)

            Color(*C_TEXT_LIGHT)
            for i in range(bars):
                bx = x0 + 8 + i * bar_w
                amp = 2 if not self.app_ref.radio_on else max(2, (h - 14) * levels[i])
                Rectangle(pos=(bx, y0 + 6), size=(max(2, bar_w - 2), amp))


class RadarCanvas(Widget):
    def __init__(self, app_ref, **kwargs):
        super().__init__(**kwargs)
        self.app_ref = app_ref
        self.bind(pos=self.redraw, size=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        w, h = self.width, self.height
        if w <= 10 or h <= 10:
            return
        cx, cy = self.x + w / 2, self.y + h / 2
        r = min(w, h) / 2 - 14

        with self.canvas:
            Color(*C_BG_DARK)
            Rectangle(pos=self.pos, size=self.size)
            Color(*C_ORANGE_DIM)
            Line(rectangle=(self.x, self.y, w, h), width=1)

            for scale in (1.0, 0.65, 0.32):
                pts = []
                for k in range(7):
                    ang = math.radians(k * 60 - 90)
                    pts.extend([cx + r * scale * math.cos(ang), cy + r * scale * math.sin(ang)])
                Line(points=pts, width=1)

            Line(points=[cx - r, cy, cx + r, cy], width=1)
            Line(points=[cx, cy - r, cx, cy + r], width=1)

            strength = self.app_ref.current_strength if self.app_ref.radio_on else 0.0
            jitter = (1.0 - strength) * (r * 0.35) if self.app_ref.radio_on else 0.0
            bass_kick = (self.app_ref.stream_engine.bars[1] * 12.0) if self.app_ref.radio_on else 0.0
            dx = math.cos(self.app_ref.phase * 1.3) * (jitter + bass_kick)
            dy = math.sin(self.app_ref.phase * 1.7) * (jitter + bass_kick)

            Color(*C_AMBER)
            Ellipse(pos=(cx + dx - 5, cy + dy - 5), size=(10, 10))
class SignalisRadioAndroidApp(App):
    MIN_FREQ = 50.000
    MAX_FREQ = 335.000
    LOCK_BANDWIDTH = 28.000

    def build(self):
        Window.clearcolor = C_BG_DARK
        self.title = "REM-64 LONGWAVE RADIO // LSTR-512"

        self.freq = 112.600
        self.radio_on = True
        self.phase = 0.0
        self.burst_timer = 0.0
        self.ticker_offset = 0
        self.current_strength = 0.0
        self._last_tick_time = time.time()

        if IS_ANDROID:
            try:
                from android.permissions import Permission, request_permissions
                request_permissions([Permission.RECORD_AUDIO])
            except Exception:
                pass

        self.stream_engine = AndroidStreamEngine(num_bars=24)
        self.static_synth = AndroidStaticSynthesizer()
        self.morse_synth = AndroidMorseSynthesizer()
        self.meta_fetcher = MetadataFetcher()

        root = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        main_cols = BoxLayout(orientation="horizontal", spacing=dp(8))
        root.add_widget(main_cols)

        # LEFT COLUMN: RECEIVER
        left = BorderedBox(orientation="vertical", size_hint_x=0.35, padding=dp(8), spacing=dp(6))
        main_cols.add_widget(left)

        left.add_widget(self._banner_label("RECEIVER", C_TEXT_LIGHT, C_BG_DARK, height=dp(24)))

        freq_box = BorderedBox(
            bg_color=C_BG_DARK, border_color=C_ORANGE_DIM, border_width=1,
            size_hint_y=None, height=dp(58), padding=(dp(10), 0)
        )
        self.freq_lbl = Label(
            text=f"{self.freq:07.3f}", font_name="RobotoMono-Regular",
            font_size="30sp", bold=True, color=C_AMBER, halign="left", valign="middle"
        )
        self.freq_lbl.bind(size=self.freq_lbl.setter("text_size"))
        freq_box.add_widget(self.freq_lbl)
        freq_box.add_widget(Label(
            text="KHZ", font_name="RobotoMono-Regular", font_size="12sp",
            bold=True, color=C_ORANGE, size_hint_x=None, width=dp(36)
        ))
        left.add_widget(freq_box)

        self.scale_widget = ScaleCanvas(self, size_hint_y=None, height=dp(32))
        left.add_widget(self.scale_widget)

        mid_row = BoxLayout(orientation="horizontal", spacing=dp(6))
        badges_col = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(64), spacing=dp(3))
        self.badges = {}
        for name in ["TUNER", "WELLE", "ATT", "BURST", "TEST", "SIGNAL", "DATA"]:
            b = BorderedBox(bg_color=C_BG_DARK, border_color=C_TEXT_DIM, border_width=1)
            lbl = Label(text=name, font_name="RobotoMono-Regular", font_size="10sp", bold=True, color=C_TEXT_DIM)
            b.add_widget(lbl)
            badges_col.add_widget(b)
            self.badges[name] = (b, lbl)
        mid_row.add_widget(badges_col)

        self.fft_widget = FFTCanvas(self)
        mid_row.add_widget(self.fft_widget)
        left.add_widget(mid_row)

        left.add_widget(self._banner_label("TRANSKRIPTION // LIVE FEED", C_ORANGE, C_BG_DARK, height=dp(20), font_size="10sp"))

        trans_box = BorderedBox(
            orientation="vertical", bg_color=C_BG_DARK, border_color=C_ORANGE_DIM,
            border_width=1, size_hint_y=None, height=dp(66), padding=(dp(8), dp(4))
        )
        self.trans_lbl = self._mono_label("NO CARRIER // STATIC", C_CYAN, "11sp")
        self.now_playing_lbl = self._mono_label("[AWAITING CARRIER LOCK]", C_TEXT_LIGHT, "11sp")
        self.romaji_lbl = self._mono_label("", C_AMBER, "10sp")
        trans_box.add_widget(self.trans_lbl)
        trans_box.add_widget(self.now_playing_lbl)
        trans_box.add_widget(self.romaji_lbl)
        left.add_widget(trans_box)

        # CENTER COLUMN: SCROLLABLE STATIONS
        center = BorderedBox(orientation="vertical", size_hint_x=0.38, padding=dp(8), spacing=dp(6))
        main_cols.add_widget(center)

        center.add_widget(self._banner_label("FREQUENCIES // PRESETS", C_TEXT_LIGHT, C_BG_DARK, height=dp(24)))

        scroll = ScrollView(do_scroll_x=False, bar_width=dp(6), bar_color=C_ORANGE, bar_inactive_color=C_ORANGE_DIM)
        preset_list = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(5))
        preset_list.bind(minimum_height=preset_list.setter("height"))

        self.preset_buttons = []
        for st in STATIONS:
            btn = Button(
                text=f"{st.freq:06.2f} kHz  |  {st.genre.upper()}\n{st.name}",
                font_name="RobotoMono-Regular",
                font_size="11sp",
                bold=True,
                halign="left",
                valign="middle",
                padding=(dp(10), dp(6)),
                size_hint_y=None,
                height=dp(46),
                background_normal="",
                background_color=C_BG_DARK,
                color=C_TEXT_LIGHT,
            )
            btn.bind(size=btn.setter("text_size"))
            btn.bind(on_release=lambda _, f=st.freq: self.set_frequency(f))
            preset_list.add_widget(btn)
            self.preset_buttons.append((st.freq, btn))

        scroll.add_widget(preset_list)
        center.add_widget(scroll)

        tune_bar = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(34), spacing=dp(4))
        for label, delta in [("<< -5", -5.0), ("< -0.5", -0.5), ("+0.5 >", 0.5), ("+5 >>", 5.0)]:
            b = Button(
                text=label, font_name="RobotoMono-Regular", font_size="11sp", bold=True,
                background_normal="", background_color=C_BG_DARK, color=C_AMBER
            )
            b.bind(on_release=lambda _, d=delta: self.adjust_frequency(d))
            tune_bar.add_widget(b)
        center.add_widget(tune_bar)

        # RIGHT COLUMN: DIAGNOSTICS
        right = BorderedBox(orientation="vertical", size_hint_x=0.27, padding=dp(8), spacing=dp(6))
        main_cols.add_widget(right)

        right.add_widget(self._banner_label("DIAGNOSTICS", C_TEXT_LIGHT, C_BG_DARK, height=dp(24)))

        self.radar_widget = RadarCanvas(self, size_hint_y=0.52)
        right.add_widget(self.radar_widget)

        self.status_lbl = self._banner_label("NOMINAL", C_CYAN, C_BG_DARK, height=dp(30), font_size="14sp")
        right.add_widget(self.status_lbl)

        self.mix_lbl = self._mono_label("SIGNAL: 0% // NOISE: 100%", C_TEXT_LIGHT, "10sp")
        self.mix_lbl.size_hint_y = None
        self.mix_lbl.height = dp(18)
        right.add_widget(self.mix_lbl)

        self.power_btn = Button(
            text="[ POWER: ON ]", font_name="RobotoMono-Regular", font_size="12sp", bold=True,
            size_hint_y=None, height=dp(38), background_normal="", background_color=C_ORANGE, color=C_BG_DARK
        )
        self.power_btn.bind(on_release=lambda *_: self.toggle_radio())
        right.add_widget(self.power_btn)

        diag_txt = f"AUDIO: {self.stream_engine.backend} | LSTR-512"
        self.diag_lbl = Label(
            text=diag_txt, font_name="RobotoMono-Regular", font_size="9sp",
            bold=True, color=C_CYAN, size_hint_y=None, height=dp(22),
            halign="center", valign="middle"
        )
        self.diag_lbl.bind(size=self.diag_lbl.setter("text_size"))
        right.add_widget(self.diag_lbl)


        self._update_signal()
        Clock.schedule_interval(self._animate, 1.0 / 20.0)
        return root

    def _banner_label(self, text, bg_col, fg_col, height=dp(24), font_size="12sp"):
        box = BorderedBox(bg_color=bg_col, border_color=bg_col, border_width=1, size_hint_y=None, height=height)
        lbl = Label(text=text, font_name="RobotoMono-Regular", font_size=font_size, bold=True, color=fg_col)
        box.add_widget(lbl)
        box.lbl = lbl
        return box

    def _mono_label(self, text, col, font_size="11sp"):
        lbl = Label(
            text=text, font_name="RobotoMono-Regular", font_size=font_size,
            bold=True, color=col, halign="left", valign="middle"
        )
        lbl.bind(size=lbl.setter("text_size"))
        return lbl

    def toggle_radio(self):
        self.radio_on = not self.radio_on
        self.power_btn.text = "[ POWER: ON ]" if self.radio_on else "[ POWER: OFF ]"
        self.power_btn.background_color = C_ORANGE if self.radio_on else C_TEXT_DIM
        self._update_signal()

    def set_frequency(self, target: float):
        self.burst_timer = 0.45
        self.ticker_offset = 0
        self.freq = max(self.MIN_FREQ, min(self.MAX_FREQ, round(target, 3)))
        self._update_signal()

    def adjust_frequency(self, delta: float):
        self.burst_timer = 0.25
        self.freq = max(self.MIN_FREQ, min(self.MAX_FREQ, round(self.freq + delta, 3)))
        self._update_signal()

    def _nearest_station(self):
        best_st, best_dist = None, 9999.0
        for st in STATIONS:
            d = abs(self.freq - st.freq)
            if d < best_dist:
                best_dist, best_st = d, st
        return best_st, best_dist

    def _corrupt_text(self, text: str, strength: float) -> str:
        if strength >= 0.85:
            return text
        glitch_chars = "#%*?/~=+-"
        prob = max(0.0, (0.85 - strength) * 1.1)
        return "".join(
            random.choice(glitch_chars) if (ch != " " and random.random() < prob) else ch
            for ch in text
        )

    def _update_signal(self):
        self.freq_lbl.text = f"{self.freq:07.3f}"

        if not self.radio_on:
            self.current_strength = 0.0
            self.morse_synth.set_state(False, 0.0)
            self.static_synth.set_static_level(0.0)
            self.stream_engine.stop()
            self.meta_fetcher.set_url(None)
            self.trans_lbl.text = "RECEIVER OFFLINE"
            self.now_playing_lbl.text = "[POWER STANDBY]"
            self.romaji_lbl.text = ""
            self.status_lbl.lbl.text = "STANDBY"
            self.mix_lbl.text = "SIGNAL: 0% // NOISE: 0%"
            for b, lbl in self.badges.values():
                b._bg_inst.rgba = C_BG_DARK
                lbl.color = C_TEXT_DIM
            return

        station, dist = self._nearest_station()
        if station and dist < self.LOCK_BANDWIDTH:
            norm = dist / self.LOCK_BANDWIDTH
            strength = (0.5 * (1.0 + math.cos(math.pi * norm))) ** 2
        else:
            strength = 0.0
            self.romaji_lbl.text = ""

        self.current_strength = strength
        burst_static = min(1.0, self.burst_timer * 1.6)
        eff_strength = max(0.0, strength * (1.0 - burst_static * 0.70))
        static_level = 1.0 - eff_strength

        self.static_synth.set_static_level(static_level)
        self.mix_lbl.text = f"SIGNAL: {int(eff_strength * 100)}% // NOISE: {int(static_level * 100)}%"

        if station and strength > 0.02:
            if station.stream_url == "morse://cw":
                self.stream_engine.tune(None)
                self.meta_fetcher.set_url(None)
                self.morse_synth.set_state(True, eff_strength)
            else:
                self.morse_synth.set_state(False, 0.0)
                self.stream_engine.tune(station.stream_url)
                self.stream_engine.set_volume(eff_strength)
                self.meta_fetcher.set_url(station.stream_url)

            self.trans_lbl.text = f"{station.callsign} // {station.genre.upper()} ({int(strength * 100)}%)"
            if strength > 0.85:
                self.status_lbl.lbl.text = "LOCKED"
            elif strength > 0.35:
                self.status_lbl.lbl.text = "PARTIAL LOCK"
            else:
                self.status_lbl.lbl.text = "FRINGE CARRIER"
        else:
            self.morse_synth.set_state(False, 0.0)
            self.stream_engine.tune(None)
            self.meta_fetcher.set_url(None)
            self.trans_lbl.text = "SCANNING // NO CARRIER"
            self.now_playing_lbl.text = "[UNMODULATED STATIC]"
            self.status_lbl.lbl.text = "NO CARRIER"

        self._set_badge("TUNER", True)
        self._set_badge("WELLE", True)
        self._set_badge("BURST", self.burst_timer > 0.05)
        self._set_badge("SIGNAL", strength > 0.15)
        self._set_badge("DATA", strength > 0.65)

        for p_freq, btn in self.preset_buttons:
            is_active = abs(self.freq - p_freq) <= (self.LOCK_BANDWIDTH * 0.5)
            btn.background_color = C_ORANGE if is_active else C_BG_DARK
            btn.color = C_BG_DARK if is_active else C_TEXT_LIGHT

    def _set_badge(self, name: str, active: bool):
        pair = self.badges.get(name)
        if pair:
            box, lbl = pair
            box._bg_inst.rgba = C_BADGE_ON if active else C_BG_DARK
            lbl.color = C_AMBER if active else C_TEXT_DIM

    def _animate(self, dt):
        self.phase += 0.18
        if self.burst_timer > 0.0:
            self.burst_timer = max(0.0, self.burst_timer - 0.05)
            self._update_signal()

        now = time.time()
        if self.radio_on:
            station, dist = self._nearest_station()
            if station and dist < self.LOCK_BANDWIDTH:
                norm = dist / self.LOCK_BANDWIDTH
                strength = (0.5 * (1.0 + math.cos(math.pi * norm))) ** 2
                burst_static = min(1.0, self.burst_timer * 1.6)
                eff_strength = max(0.0, strength * (1.0 - burst_static * 0.70))

                if station.stream_url == "morse://cw":
                    self.morse_synth.set_state(True, eff_strength)
                else:
                    self.stream_engine.set_volume(eff_strength)

                if (now - self._last_tick_time) >= 0.25:
                    self._last_tick_time = now
                    if strength > 0.02:
                        if station.stream_url == "morse://cw":
                            clean_raw = self.morse_synth.full_sentence or "PENROSE-512 // 650 HZ CW BEACON"
                        else:
                            icy_track, icy_station = self.meta_fetcher.get_info()
                            clean_raw = icy_track or icy_station or f"{station.name} [LIVE STREAM]"

                        live_text = self._corrupt_text(clean_raw, strength)
                        if len(live_text) > 33:
                            padded = live_text + "   ///   "
                            idx = self.ticker_offset % len(padded)
                            self.now_playing_lbl.text = (padded + padded)[idx:idx + 33]
                        else:
                            self.now_playing_lbl.text = live_text

                        if station.stream_url == "morse://cw":
                            cw_msg = self.morse_synth.current_message or "CW RX: [CARRIER ACTIVE]"
                            self.romaji_lbl.text = self._corrupt_text(cw_msg, strength)[-36:]
                        else:
                            romaji_clean = to_romaji(clean_raw)
                            if romaji_clean:
                                r_glitched = self._corrupt_text(romaji_clean, strength)
                                if len(r_glitched) > 36:
                                    r_pad = r_glitched + "   ///   "
                                    r_idx = self.ticker_offset % len(r_pad)
                                    self.romaji_lbl.text = (r_pad + r_pad)[r_idx:r_idx + 36]
                                else:
                                    self.romaji_lbl.text = r_glitched
                            else:
                                self.romaji_lbl.text = ""

                        self.ticker_offset += 1

        self.stream_engine.update_fft(self.phase, self.current_strength, self.morse_synth.tone_active)
        self.scale_widget.redraw()
        self.fft_widget.redraw()
        self.radar_widget.redraw()
        # Inside _animate():
        self.diag_lbl.text = f"{self.stream_engine.backend} | {self.stream_engine.last_status}"


    def on_stop(self):
        self.static_synth.stop()
        self.morse_synth.stop()
        self.meta_fetcher.stop()
        self.stream_engine.stop()


if __name__ == "__main__":
    SignalisRadioAndroidApp().run()
