import os
import sys
import time
import threading
from typing import Callable, Dict, Optional, Tuple
from huggingface_hub import HfApi, hf_hub_download
from PyQt6.QtCore import QThread, pyqtSignal
import requests

def _log_download(msg):
    try:
        from crashlog import write
        write("DOWNLOAD", msg)
    except Exception:
        pass


def _ensure_ssl():
    try:
        from app_config import configure_ssl_certificates
        configure_ssl_certificates()
    except Exception:
        try:
            import certifi
            os.environ.setdefault("SSL_CERT_FILE", certifi.where())
            os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
        except Exception:
            pass


def _preflight_repo(repo_id: str, timeout_sec: int = 10):
    """
    下載前快速連線檢查，避免 UI 長時間卡在 0% 無反應。
    """
    url = f"https://huggingface.co/api/models/{repo_id}"
    try:
        r = requests.get(url, timeout=timeout_sec)
    except requests.exceptions.ConnectTimeout as e:
        raise RuntimeError(f"連線逾時（{timeout_sec}s）：{e}") from e
    except requests.exceptions.ReadTimeout as e:
        raise RuntimeError(f"伺服器回應逾時（{timeout_sec}s）：{e}") from e
    except requests.exceptions.SSLError as e:
        raise RuntimeError(f"SSL 驗證失敗：{e}") from e
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"網路連線失敗：{e}") from e

    if r.status_code >= 400:
        raise RuntimeError(f"伺服器回應錯誤 HTTP {r.status_code}")


def verify_model_download_access(model_name: str, timeout_sec: int = 15) -> Tuple[bool, str]:
    """下載前同步檢查：可立即回傳明確錯誤，避免 UI 長時間無反應。"""
    repo_id = MODEL_REPOS.get(model_name)
    if not repo_id:
        return False, f"不支援的模型：{model_name}"
    try:
        _ensure_ssl()
        _preflight_repo(repo_id, timeout_sec=timeout_sec)
        return True, ""
    except Exception as e:
        return False, str(e)


class DownloadManager(QThread):
    """
    QThread wrapper for the pre_download_model function.
    Provides signals for progress, completion, and errors.
    """
    progress = pyqtSignal(int, str, str)  # (percent, title, detail)
    finished = pyqtSignal(bool, str)       # (success, message)
    error = pyqtSignal(str)                # (error_message)

    def __init__(self, model_id, model_dir, parent=None):
        super().__init__(parent)
        self.model_id = model_id
        self.model_dir = model_dir
        self._is_cancelled = False

    def run(self):
        stop_heartbeat = threading.Event()

        def _heartbeat():
            t0 = time.time()
            while not stop_heartbeat.wait(5):
                if self._is_cancelled:
                    break
                elapsed = int(time.time() - t0)
                self.progress.emit(
                    0,
                    f"準備下載 {self.model_id}",
                    f"連線中…已等待 {elapsed}s（大檔案啟動可能較慢）",
                )

        heartbeat_thread = threading.Thread(target=_heartbeat, daemon=True)
        try:
            _ensure_ssl()
            self.progress.emit(0, f"準備下載 {self.model_id}", "連線 Hugging Face...")
            _log_download(f"start model={self.model_id} dir={self.model_dir}")
            heartbeat_thread.start()

            def _progress_callback(data):
                if self._is_cancelled:
                    raise InterruptedError("Download cancelled")
                
                percent = data.get("percent", 0)
                title = data.get("text", f"下載中: {self.model_id}")
                
                # Format detail string
                downloaded = self._fmt_size(data.get("downloaded_bytes", 0))
                total = self._fmt_size(data.get("total_bytes", 0))
                speed = self._fmt_size(data.get("speed_bps", 0)) + "/s"
                detail = f"{downloaded} / {total}  ·  {speed}"
                
                self.progress.emit(percent, title, detail)

            def _error_callback(msg):
                self.error.emit(msg)

            success = pre_download_model(
                model_name=self.model_id,
                output_dir=self.model_dir,
                progress_callback=_progress_callback,
                error_callback=_error_callback
            )

            if success:
                _log_download(f"success model={self.model_id}")
                self.finished.emit(True, f"模型 {self.model_id} 下載完成")
            else:
                _log_download(f"failed model={self.model_id} (pre_download returned falsy)")
                self.finished.emit(False, f"模型 {self.model_id} 下載失敗")

        except InterruptedError:
            self.finished.emit(False, "下載已取消")
        except Exception as e:
            _log_download(f"exception model={self.model_id}: {e}")
            self.error.emit(str(e))
            self.finished.emit(False, f"發生錯誤: {str(e)}")
        finally:
            stop_heartbeat.set()

    def cancel(self):
        self._is_cancelled = True

    @staticmethod
    def _fmt_size(size):
        v = float(size or 0.0)
        units = ["B", "KB", "MB", "GB", "TB"]
        idx = 0
        while v >= 1024 and idx < len(units) - 1:
            v /= 1024.0
            idx += 1
        return f"{v:.1f} {units[idx]}"

# ═══════════════════════════════════════════════════════════
#  廣東話模型選擇指南
# ───────────────────────────────────────────────────────────
#  cantonese  ★推薦★  ~3.0 GB  廣東話 fine-tuned，口語保真度最高
#             源: XA9/faster-whisper-large-v2-cantonese-1
#             （基於 simonl0909/whisper-large-v2-cantonese）
#
#  large-v3            ~3.1 GB  OpenAI 原版，有 yue token
#                               但 decoder 偏向書面中文
#  large-v2            ~2.9 GB  OpenAI 原版，用 zh token
#
#  ⚠️  禁用 distil-large-v3 / distil-large-v2（英文專用模型）
# ═══════════════════════════════════════════════════════════

CANTONESE_REPO = "XA9/faster-whisper-large-v2-cantonese-1"
MODEL_REPOS = {
    "cantonese": CANTONESE_REPO,
    "large-v3": "Systran/faster-whisper-large-v3",
    "large-v2": "Systran/faster-whisper-large-v2",
    "medium": "Systran/faster-whisper-medium",
}


def pre_download_model(
    model_name: str = "cantonese",
    output_dir: str = "models",
    progress_callback: Optional[Callable[[Dict], None]] = None,
    error_callback: Optional[Callable[[str], None]] = None,
):
    """
    下載指定模型到 models/<slot>/ 子資料夾，供程式離線使用。

    model_name:
      - "cantonese" → 拉 CT2 格式廣東話 fine-tuned 模型到 models/cantonese/
      - "large-v3" / "large-v2" / "medium" 等 → OpenAI 原版，到 models/<name>/
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    repo_id = MODEL_REPOS.get(model_name)
    if not repo_id:
        print(f"不支援的模型：{model_name}")
        return None

    target_dir = os.path.join(output_dir, model_name)
    os.makedirs(target_dir, exist_ok=True)

    size_hint = {
        "large-v3": "~3.1 GB",
        "large-v2": "~2.9 GB",
        "medium": "~1.5 GB",
        "cantonese": "~3.0 GB",
    }.get(model_name, "")
    print(f"開始下載 '{model_name}' {size_hint} → '{target_dir}'")
    print("請確保磁碟空間充足及網絡穩定（5-15 分鐘）。")
    try:
        return _download_repo(repo_id, target_dir, model_name, progress_callback)
    except Exception as e:
        msg = f"下載失敗：{e}"
        print(msg)
        if callable(error_callback):
            error_callback(str(e))
        return None


def _download_repo(repo_id: str, target_dir: str, model_name: str, progress_callback):
    _ensure_ssl()
    # 限制 metadata 及下載等待，避免無限卡住
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "15")
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "30")
    _preflight_repo(repo_id, timeout_sec=10)

    api = HfApi()
    if callable(progress_callback):
        progress_callback({
            "model_id": model_name,
            "stage": "connecting",
            "text": "取得檔案清單...",
            "current_file": "",
            "downloaded_bytes": 0,
            "total_bytes": 0,
            "speed_bps": 0,
            "eta_seconds": 0,
            "percent": 1,
        })
    _log_download(f"repo_info {repo_id}")
    repo_info = api.repo_info(repo_id=repo_id, repo_type="model", files_metadata=True)

    files = []
    for s in (repo_info.siblings or []):
        filename = getattr(s, "rfilename", None)
        if not filename:
            continue
        if filename.endswith("/"):
            continue
        if filename in (".gitattributes",):
            continue
        files.append((filename, int(getattr(s, "size", 0) or 0)))

    total_bytes = sum(sz for _, sz in files)
    downloaded_bytes = 0
    started = time.time()

    def emit(stage, text="", current_file="", file_done=0):
        if not callable(progress_callback):
            return
        done = min(total_bytes, max(0, downloaded_bytes + file_done))
        elapsed = max(0.001, time.time() - started)
        speed = done / elapsed if done > 0 else 0.0
        eta = ((total_bytes - done) / speed) if speed > 0 and total_bytes > done else 0.0
        percent = int((done / total_bytes) * 100) if total_bytes > 0 else 0
        progress_callback({
            "model_id": model_name,
            "stage": stage,
            "text": text,
            "current_file": current_file,
            "downloaded_bytes": done,
            "total_bytes": total_bytes,
            "speed_bps": speed,
            "eta_seconds": eta,
            "percent": percent,
        })

    emit("start", f"準備下載 {model_name}")
    for idx, (filename, file_size) in enumerate(files, start=1):
        file_progress = {"value": 0}

        class FileTqdm:
            def __init__(self, *args, **kwargs):
                self.total = kwargs.get("total")
                self.n = kwargs.get("initial", 0)

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_val, exc_tb):
                self.close()
                return False

            def update(self, n=1):
                self.n += n
                file_progress["value"] = self.n
                emit("downloading", f"下載中 ({idx}/{len(files)})", filename, self.n)

            def set_description(self, *args, **kwargs):
                return None

            def set_postfix(self, *args, **kwargs):
                return None

            def refresh(self):
                return None

            def close(self):
                pass

        try:
            hf_hub_download(
                repo_id=repo_id,
                filename=filename,
                repo_type="model",
                local_dir=target_dir,
                tqdm_class=FileTqdm,
            )
        except Exception as e:
            raise RuntimeError(f"{filename} 下載失敗：{e}") from e
        downloaded_bytes += file_size
        emit("downloading", f"已完成 {idx}/{len(files)} 個檔案", filename, 0)

    emit("finish", f"{model_name} 下載完成")
    return _verify(target_dir)


def _verify(model_dir):
    # 檢查是否包含關鍵檔案之一
    # STT 模型通常有 model.bin, LLM 模型通常有 config.json 或 model.safetensors
    key_files = ["model.bin", "config.json", "model.safetensors", "pytorch_model.bin"]
    found_file = None
    for f in key_files:
        if os.path.exists(os.path.join(model_dir, f)):
            found_file = f
            break
            
    if not found_file:
        print(f"下載完成但未找到關鍵模型檔案於：{model_dir}")
        return None

    full_path = os.path.join(model_dir, found_file)
    size_mb = os.path.getsize(full_path) / 1024 / 1024

    # [核心修復] 檢查檔案是否完整（model.bin 必須 > 1MB，排除空白/損壞下載）
    if found_file == "model.bin" and size_mb < 1.0:
        print(f"警告：model.bin 大小僅 {size_mb:.2f} MB，疑似下載不完整或損壞，視為失敗。")
        return None

    print(f"下載驗證成功！關鍵檔案：{found_file} (大小: {size_mb:.1f} MB)")
    return model_dir


if __name__ == "__main__":
    # 預設下載廣東話 fine-tuned。
    # 其他選擇：python download_model.py large-v3
    model = sys.argv[1] if len(sys.argv) > 1 else "cantonese"
    pre_download_model(model, "models")
