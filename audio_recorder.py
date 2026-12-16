import os
import tempfile
import threading
import time
import wave

import numpy as np
import pyaudio

# Windows 把「已停用」錄音端點的 DeviceState 寫成 0x10000001
_DEVICE_STATE_DISABLED_FLAG = 0x10000001
_HOST_SKIP_TOKENS = ("wdm-ks",)
_HOST_RANK = {
    "windows wasapi": 0,
    "windows directsound": 1,
    "mme": 2,
}


def _safe_text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        for enc in ("utf-8", "mbcs", "cp950", "latin-1"):
            try:
                return value.decode(enc)
            except Exception:
                continue
        return value.decode("utf-8", "replace")
    return str(value)


def _norm_name(name):
    return " ".join(_safe_text(name).split()).strip().lower()


def _host_rank(host_name):
    key = _norm_name(host_name)
    if any(tok in key for tok in _HOST_SKIP_TOKENS):
        return 99
    return _HOST_RANK.get(key, 50)


def _names_match(left, right):
    a = _norm_name(left)
    b = _norm_name(right)
    if not a or not b:
        return False
    return a == b or a.startswith(b) or b.startswith(a)


class AudioRecorder:
    def __init__(self, output_filename="temp_recording.wav"):
        self.chunk = 1024
        self.format = pyaudio.paInt16
        self.channels = 1
        self.rate = 16000
        self.output_filename = output_filename
        self.frames = []
        self.is_recording = False
        self.is_monitoring = False
        self.audio = pyaudio.PyAudio()
        self.stream = None
        self.rms = 0
        self.device_index = None
        self.current_device_name = "系統預設裝置"
        self.frames_lock = threading.Lock()
        self.input_gain = 1.0
        self.recording_thread = None
        self.last_error = ""
        self._io_lock = threading.RLock()
        self._reader_stop = threading.Event()
        self._capture_rate = self.rate
        self._capture_channels = self.channels
        self._src_samples_seen = 0
        self._dst_samples_emitted = 0
        self._lp_kernel = None
        self._lp_kernel_key = None

    def get_input_devices(self):
        """列出 Windows 目前可用的輸入裝置，避開 WDM-KS，並去掉重複端點。"""
        raw = []
        try:
            host_count = self.audio.get_host_api_count()
            for host_index in range(host_count):
                host = self.audio.get_host_api_info_by_index(host_index)
                host_name = _safe_text(host.get("name"))
                if _host_rank(host_name) >= 99:
                    continue
                device_count = int(host.get("deviceCount") or 0)
                for local_index in range(device_count):
                    try:
                        info = self.audio.get_device_info_by_host_api_device_index(host_index, local_index)
                    except Exception:
                        continue
                    if int(info.get("maxInputChannels") or 0) <= 0:
                        continue
                    raw.append({
                        "index": int(info.get("index")),
                        "name": _safe_text(info.get("name")) or f"輸入裝置 {info.get('index')}",
                        "host": host_name,
                        "rank": _host_rank(host_name),
                    })
        except Exception as e:
            self.last_error = f"獲取音訊裝置失敗: {e}"
            print(self.last_error)
            return []

        raw.sort(key=lambda item: (item["rank"], item["index"]))
        devices = []
        for item in raw:
            duplicate = False
            for existing in devices:
                if _names_match(item["name"], existing["name"]):
                    duplicate = True
                    break
            if duplicate:
                continue
            devices.append({
                "index": item["index"],
                "name": item["name"],
                "host": item["host"],
            })
        return devices

    def get_unavailable_input_hints(self):
        """找出 Windows 已停用或未插入、因此應用程式列不出來的錄音端點。"""
        hints = []
        if os.name != "nt":
            return hints
        try:
            import winreg
            root = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Capture",
            )
        except Exception:
            return hints

        index = 0
        while True:
            try:
                guid = winreg.EnumKey(root, index)
            except OSError:
                break
            index += 1
            try:
                key = winreg.OpenKey(root, guid)
                state = int(winreg.QueryValueEx(key, "DeviceState")[0])
                props = winreg.OpenKey(key, "Properties")
                name = _safe_text(winreg.QueryValueEx(props, "{a45c254e-df1c-4efd-8020-67d146a850e0},2")[0])
                iface = _safe_text(winreg.QueryValueEx(props, "{b3f8fa53-0004-438e-9003-51a46e139bfc},6")[0])
            except OSError:
                continue

            low = state & 0xF
            disabled = state == _DEVICE_STATE_DISABLED_FLAG or low == 0x2
            unplugged = low == 0x8
            if not (disabled or unplugged):
                continue
            label = f"{name} ({iface})" if iface else name
            hints.append({
                "name": label,
                "reason": "已停用" if disabled else "未插入",
            })
        return hints

    def resolve_device(self, saved_index=None, saved_name=None):
        """用裝置名稱優先對回目前索引，避免插拔後 index 漂移。"""
        devices = self.get_input_devices()
        if saved_name:
            for dev in devices:
                if _names_match(saved_name, dev["name"]):
                    return dev["index"]
        if saved_index is None:
            return None
        try:
            saved_index = int(saved_index)
        except Exception:
            return None
        for dev in devices:
            if dev["index"] == saved_index:
                return saved_index
        # 舊設定可能存的是 MME / host-local index
        try:
            info = self.audio.get_device_info_by_index(saved_index)
            if int(info.get("maxInputChannels") or 0) > 0:
                saved_label = _safe_text(info.get("name"))
                for dev in devices:
                    if _names_match(saved_label, dev["name"]):
                        return dev["index"]
        except Exception:
            pass
        return None

    def device_name_for_index(self, index):
        if index is None:
            try:
                info = self.audio.get_default_input_device_info()
                return _safe_text(info.get("name")) or "系統預設裝置"
            except Exception:
                return "系統預設裝置"
        for dev in self.get_input_devices():
            if dev["index"] == index:
                return dev["name"]
        try:
            info = self.audio.get_device_info_by_index(int(index))
            return _safe_text(info.get("name")) or f"裝置 {index}"
        except Exception:
            return f"裝置 {index}"

    def set_device(self, index):
        with self._io_lock:
            previous = self.device_index
            self.device_index = index
            self.current_device_name = self.device_name_for_index(index)
            if not (self.is_monitoring or self.is_recording):
                return True
            if self._ensure_stream_active_unlocked(force_restart=True):
                return True
            self.last_error = self.last_error or "無法開啟所選輸入裝置"
            self.device_index = previous
            self.current_device_name = self.device_name_for_index(previous)
            self._ensure_stream_active_unlocked(force_restart=True)
            return False

    def set_input_gain(self, gain: float):
        """設定輸入增益（軟件放大）。"""
        try:
            g = float(gain)
        except Exception:
            g = 1.0
        self.input_gain = min(max(g, 0.5), 3.0)

    def start_monitoring(self):
        """啟動底層串流進行即時音量監控，但不儲存資料。"""
        self.is_monitoring = True
        with self._io_lock:
            return self._ensure_stream_active_unlocked()

    def _stream_is_usable(self, stream):
        if stream is None:
            return False
        try:
            return bool(stream.is_active())
        except Exception:
            return False

    def _ensure_stream_active(self, force_restart=False):
        with self._io_lock:
            return self._ensure_stream_active_unlocked(force_restart=force_restart)

    def _ensure_stream_active_unlocked(self, force_restart=False):
        """確保音訊串流與讀取執行緒運作中。呼叫端必須已持有 _io_lock。"""
        reader_alive = bool(self.recording_thread and self.recording_thread.is_alive())
        if (
            not force_restart
            and self._stream_is_usable(self.stream)
            and reader_alive
        ):
            return True

        if not self._halt_reader_and_stream_unlocked():
            return False
        if not self._open_best_stream_unlocked():
            return False

        self._reader_stop.clear()
        self.recording_thread = threading.Thread(target=self._record, daemon=True)
        self.recording_thread.start()
        return True

    def _halt_reader_and_stream_unlocked(self):
        """先停讀取執行緒，再關閉串流，避免 get_read_available 踩到已釋放的 PortAudio 指標。"""
        self._reader_stop.set()
        thread = self.recording_thread
        self.recording_thread = None
        if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=2.0)
            if thread.is_alive():
                self.last_error = "音訊讀取執行緒未能及時停止"
                print(self.last_error)
                # 讀取執行緒仍可能碰舊串流，此時不可 close
                return False
        self._close_stream_unlocked()
        return True

    def _close_stream_unlocked(self):
        stream = self.stream
        self.stream = None
        if stream is None:
            return
        try:
            if stream.is_active():
                stream.stop_stream()
        except Exception:
            pass
        try:
            stream.close()
        except Exception:
            pass

    def _device_info_for_open(self):
        try:
            if self.device_index is None:
                return self.audio.get_default_input_device_info()
            return self.audio.get_device_info_by_index(int(self.device_index))
        except Exception:
            return {
                "index": self.device_index,
                "name": self.current_device_name,
                "maxInputChannels": 1,
                "defaultSampleRate": 44100,
            }

    def _format_candidates(self, info):
        max_ch = max(1, int(info.get("maxInputChannels") or 1))
        default_rate = int(float(info.get("defaultSampleRate") or 44100))
        rates = []
        for rate in (16000, default_rate, 48000, 44100, 32000, 22050):
            rate = int(rate)
            if rate > 0 and rate not in rates:
                rates.append(rate)
        channels = []
        for ch in (1, min(2, max_ch), max_ch):
            ch = int(ch)
            if 1 <= ch <= max_ch and ch not in channels:
                channels.append(ch)

        supported = []
        fallback = []
        open_index = info.get("index", self.device_index)
        for rate in rates:
            for ch in channels:
                cfg = (rate, ch)
                ok = False
                try:
                    if open_index is None:
                        ok = True
                    else:
                        ok = bool(self.audio.is_format_supported(
                            rate,
                            input_device=int(open_index),
                            input_channels=ch,
                            input_format=self.format,
                        ))
                except Exception:
                    ok = False
                (supported if ok else fallback).append(cfg)

        def _score(cfg):
            rate, ch = cfg
            # Sound Blaster 這類裝置：WASAPI 單聲道、以及 MME 16kHz 雙聲道，都會把高頻弄丟。
            # 優先用裝置原生取樣率，並在有雙聲道時開 stereo 再混成 mono。
            return (
                0 if rate == default_rate else 1,
                0 if ch >= 2 else 1,
                abs(rate - default_rate),
                -ch,
            )

        supported.sort(key=_score)
        fallback.sort(key=_score)
        ordered = []
        for cfg in supported + fallback:
            if cfg not in ordered:
                ordered.append(cfg)
        return ordered

    def _open_best_stream_unlocked(self):
        info = self._device_info_for_open()
        open_index = info.get("index", self.device_index)
        self.current_device_name = _safe_text(info.get("name")) or self.device_name_for_index(self.device_index)
        last_error = None
        for rate, channels in self._format_candidates(info):
            try:
                print(
                    f"開啟音訊串流 (Device Index: {open_index}, {rate}Hz/{channels}ch, "
                    f"{self.current_device_name})..."
                )
                stream = self.audio.open(
                    format=self.format,
                    channels=channels,
                    rate=rate,
                    input=True,
                    input_device_index=None if self.device_index is None else int(open_index),
                    frames_per_buffer=self.chunk,
                )
                self.stream = stream
                self._capture_rate = int(rate)
                self._capture_channels = int(channels)
                self._src_samples_seen = 0
                self._dst_samples_emitted = 0
                self.last_error = ""
                return True
            except Exception as e:
                last_error = e
                print(f"開啟失敗 {rate}Hz/{channels}ch: {e}")
        self.stream = None
        self.last_error = f"啟動音訊串流失敗: {last_error}"
        print(self.last_error)
        return False

    def start_recording(self):
        """切換到錄音模式，開始將資料存入 frames。"""
        with self.frames_lock:
            self.frames = []

        with self._io_lock:
            if not self._ensure_stream_active_unlocked():
                return False
            self.is_recording = True
            return True

    def _downmix_to_mono(self, samples, channels):
        usable = (samples.size // channels) * channels
        frames = samples[:usable].reshape(-1, channels).astype(np.float32)
        if channels == 2 and frames.shape[0] > 8:
            left = frames[:, 0]
            right = frames[:, 1]
            if float(np.std(left)) > 1.0 and float(np.std(right)) > 1.0:
                corr = float(np.corrcoef(left, right)[0, 1])
                if corr < 0.0:
                    left_rms = float(np.sqrt(np.mean(left * left)))
                    right_rms = float(np.sqrt(np.mean(right * right)))
                    return left if left_rms >= right_rms else right
        return frames.mean(axis=1)

    def _lowpass_kernel(self, rate):
        key = (int(rate), int(self.rate))
        if self._lp_kernel is not None and self._lp_kernel_key == key:
            return self._lp_kernel
        cutoff = min(float(self.rate) * 0.45, float(rate) * 0.45)
        taps = 63
        n = np.arange(taps, dtype=np.float32) - (taps - 1) / 2.0
        fc = cutoff / float(rate)
        kernel = (2.0 * fc) * np.sinc(2.0 * fc * n)
        kernel *= np.hamming(taps).astype(np.float32)
        total = float(np.sum(kernel))
        if abs(total) > 1e-8:
            kernel /= total
        self._lp_kernel = kernel.astype(np.float32)
        self._lp_kernel_key = key
        return self._lp_kernel

    def _resample_mono(self, samples, rate):
        if rate == self.rate or samples.size < 2:
            self._src_samples_seen += int(samples.size)
            self._dst_samples_emitted += int(samples.size)
            return samples
        filtered = np.convolve(samples, self._lowpass_kernel(rate), mode="same")
        self._src_samples_seen += int(filtered.size)
        target_total = int(round(self._src_samples_seen * float(self.rate) / float(rate)))
        dst_len = max(0, target_total - self._dst_samples_emitted)
        if dst_len <= 0:
            return np.zeros(0, dtype=np.float32)
        x_old = np.linspace(0.0, 1.0, num=filtered.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=dst_len, endpoint=False)
        out = np.interp(x_new, x_old, filtered)
        self._dst_samples_emitted += int(out.size)
        return out

    def _to_output_frames(self, data):
        channels = max(1, int(self._capture_channels))
        rate = max(1, int(self._capture_rate))
        samples = np.frombuffer(data, dtype=np.int16)
        if samples.size == 0:
            return np.zeros(0, dtype=np.int16)
        if channels > 1:
            samples = self._downmix_to_mono(samples, channels)
        else:
            samples = samples.astype(np.float32)

        samples = self._resample_mono(samples, rate)

        if self.input_gain != 1.0:
            samples = samples * float(self.input_gain)
        np.clip(samples, -32768, 32767, out=samples)
        return samples.astype(np.int16)

    def _record(self):
        """單一音訊讀取執行緒。先確認串流仍可用，再非阻塞讀取。"""
        while (not self._reader_stop.is_set()) and (self.is_monitoring or self.is_recording):
            stream = self.stream
            if stream is None:
                time.sleep(0.01)
                continue
            try:
                available = stream.get_read_available()
                if available >= self.chunk:
                    data = stream.read(self.chunk, exception_on_overflow=False)
                    gained_i16 = self._to_output_frames(data)
                    if gained_i16.size == 0:
                        continue
                    if self.is_recording:
                        with self.frames_lock:
                            self.frames.append(gained_i16.tobytes())
                    self.rms = float(np.sqrt(np.mean(gained_i16.astype(np.float32) ** 2)))
                else:
                    time.sleep(0.01)
            except Exception as e:
                if self._reader_stop.is_set():
                    break
                print(f"音訊讀取異常: {e}")
                break
        print("音訊讀取執行緒已結束。")

    def stop_recording(self):
        """停止錄音並存檔。保持監控狀態。"""
        if not self.is_recording:
            return None

        self.is_recording = False
        time.sleep(0.1)

        with self.frames_lock:
            if not self.frames:
                print("警告：錄音期間未獲取任何資料。")
                return None
            raw_audio = b"".join(self.frames)

        leading_silence = bytes(int(self.rate * 0.3) * 2)
        audio_to_write = leading_silence + raw_audio

        try:
            wf = wave.open(self.output_filename, "wb")
            wf.setnchannels(self.channels)
            wf.setsampwidth(self.audio.get_sample_size(self.format))
            wf.setframerate(self.rate)
            wf.writeframes(audio_to_write)
            wf.close()
            print(f"錄音成功儲存: {self.output_filename}")
            return self.output_filename
        except Exception as e:
            print(f"儲存錄音檔案失敗: {e}")
            return None

    def export_preview_wav(self, seconds=4.0):
        """匯出最近數秒錄音供即時預覽。"""
        with self.frames_lock:
            if not self.frames:
                return None
            frames_copy = list(self.frames)

        keep_bytes = int(max(1.0, seconds) * self.rate * 2)
        raw_audio = b"".join(frames_copy)
        if len(raw_audio) > keep_bytes:
            raw_audio = raw_audio[-keep_bytes:]
        if not raw_audio:
            return None

        try:
            fd, temp_path = tempfile.mkstemp(prefix="preview_", suffix=".wav")
            os.close(fd)
            wf = wave.open(temp_path, "wb")
            wf.setnchannels(self.channels)
            wf.setsampwidth(self.audio.get_sample_size(self.format))
            wf.setframerate(self.rate)
            wf.writeframes(raw_audio)
            wf.close()
            return temp_path
        except Exception:
            return None

    def cleanup(self):
        """徹底關閉音訊系統。"""
        self.is_recording = False
        self.is_monitoring = False
        with self._io_lock:
            self._halt_reader_and_stream_unlocked()
            try:
                self.audio.terminate()
            except Exception:
                pass
        if os.path.exists(self.output_filename):
            try:
                os.remove(self.output_filename)
            except Exception:
                pass
