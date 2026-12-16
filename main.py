import sys
import os
import threading
import re
import keyboard
import time
import ctypes
import copy

from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, 
    QSystemTrayIcon, QMenu, QProgressBar, QTextEdit, QComboBox, QCheckBox, 
    QStyle, QDialog, QDialogButtonBox, QFrame, QScrollArea, QSlider, 
    QMainWindow, QSizeGrip, QStackedWidget, QMessageBox, QLineEdit, QListWidget, QListView, QListWidgetItem, QGridLayout,
    QButtonGroup, QSizePolicy,
)
from PyQt6.QtGui import QIcon, QAction, QKeyEvent, QDesktopServices, QPixmap, QColor
from PyQt6.QtCore import Qt, QTimer, QUrl, QSize, QPoint

# 注意: STTEngine 和 AudioRecorder 故意不在這裡 import
# 它們通過延遲載入避免 10 秒啟動卡頓
from keyboard_emulator import KeyboardEmulator
from app_config import (
    HOTKEY_PRESETS,
    MODEL_DEFAULT_PRIORITY,
    MODEL_LIMITATION_TEXT,
    MODEL_LABELS,
    NORMAL_WINDOW_SIZE,
    UI_BG_THEMES,
    UI_BG_THEME_DEFAULT,
    PRIVACY_POLICY_TEXT,
    SUPPORT_LINKS,
    SUPPORT_DESC,
    TROUBLESHOOTING_TEXT,
    discover_models,
    load_settings,
    resolve_app_icon_path,
    save_settings,
    get_runtime_base_dir,
    get_app_data_dir,
    get_models_dir,
    get_all_possible_model_dirs,
    get_hotwords_path,
)
from ui_signals import SignalManager
from dialogs import ModelDownloadDialog, HotkeyCaptureDialog, OnboardingWizard, show_sponsor_dialog
from app_styles import MAIN_OUTER_STYLE, MINI_CAPSULE_STYLE, get_main_outer_style, get_mini_capsule_style, get_settings_style

# ---------------------------------------------------------
# 法律與版權聲明 (Legal & Technology Declarations)
# ---------------------------------------------------------
LEGAL_NOTICE_TEXT = """【 版權與技術聲明 】

1. 版權所有
© 2026 Kanaoda 保留所有權利。

2. 技術支持與歸屬
本軟體採用以下先進技術與開源組件構建，特此鳴謝：
- 核心辨識引擎：OpenAI Whisper / faster-whisper (MIT License)
- 推理加速框架：CTranslate2 (MIT License)
- 界面開發框架：PyQt6 / Qt (GPL/LGPL License)
- 文字轉換處理：OpenCC (Apache 2.0 License)
- 鍵盤監聽引擎：Keyboard (MIT License)

3. 軟體授權與免責聲明
本軟體按「現狀」提供，不附帶任何形式的明示或暗示保證。開發者對於因使用本軟體而產生的任何直接或間接損害，不承擔法律責任。

4. 隱私聲明
本軟體秉持「數據本地化」原則。所有語音辨識過程均在用戶本地電腦完成，不經過任何雲端伺服器上傳，確保用戶隱私絕對安全。
"""

MY_PRIVACY_POLICY_TEXT = LEGAL_NOTICE_TEXT 

MY_TROUBLESHOOTING_TEXT = """【 快速使用說明 】
1. 錄音：長按設定的快捷鍵（預設 Ctrl+↓）即可錄音，放開即辨識。
2. 切換模式：
   - 「粵」：廣東話口語
   - 「中」：廣東話轉書面中文
   - 「英」：廣東話轉英文
3. 增益：若辨識不準，請嘗試調高麥克風增益。
4. 模型：若電腦效能足夠，建議使用「Small」或更高等級模型以提升準確度。
"""

class CantoneseSTTApp(QMainWindow):
    def __init__(self):
        super().__init__()

        # 先讀持久化設定
        self._settings = load_settings()

        # 基本狀態
        self.use_gpu = self._settings.get("use_gpu", True)
        self.speed_mode = self._settings.get("speed_mode", "fast")
        self.preload_model_on_start = self._settings.get("preload_model_on_start", True)
        self.selected_device_index = self._settings.get("mic_device_index", None)
        self.selected_device_name = self._settings.get("mic_device_name", None)
        self.hotkey_combo = self._settings.get("hotkey_combo", "ctrl+down")
        self.minimize_tip_shown = bool(self._settings.get("minimize_tip_shown", False))
        self.compact_mode = bool(self._settings.get("compact_mode", False))
        self._capsule_status = "idle"
        self.ui_bg_theme = self._settings.get("ui_bg_theme", UI_BG_THEME_DEFAULT)
        if self.ui_bg_theme not in UI_BG_THEMES:
            self.ui_bg_theme = UI_BG_THEME_DEFAULT
        self.input_gain = float(self._settings.get("input_gain", 1.0))
        # 輸出模式：cantonese (粵), written (中), english (英)
        # 兼容舊版 is_translate 設定
        if "output_mode" in self._settings:
            self.output_mode = self._settings["output_mode"]
        else:
            self.output_mode = "english" if self._settings.get("is_translate", False) else "cantonese"
        self.is_translate = (self.output_mode == "english") # 保持 is_translate 變數同步以防其他地方引用
        self._hotkey_handler = None
        self._hotkey_trigger_key = "down"
        self._hotkey_modifiers = {"ctrl"}
        self.is_recording = False
        self.monitor_device_changed = False

        # 掃描可用模型
        self.app_base_dir = get_runtime_base_dir()
        
        # 統一模型目錄：開發模式下會同時掃描 _dev_data 與安裝版的 AppData
        self.local_model_dirs = get_all_possible_model_dirs()
        print(f"[Debug] 模型搜索目錄列表: {self.local_model_dirs}")
        
        self.available_models = discover_models(self.local_model_dirs)
        print(f"[Debug] 發現可用模型數量: {len(self.available_models)}")
        
        self.current_model_id = self._choose_initial_model_id()
        self.target_model_path = self._path_for_model_id(self.current_model_id)
        print(f"[Debug] 準備載入模型 ID: {self.current_model_id}, 路徑: {self.target_model_path}")
        
        self.app_icon_path = resolve_app_icon_path()
        self.app_icon = QIcon(self.app_icon_path) if self.app_icon_path else QIcon()

        # [核心修復] 預載錄音圖標 (提升穩定性，防止打包環境路徑失效導致按鈕消失)
        self.icon_record = QIcon(os.path.join(self.app_base_dir, "assets", "mic_record_new.png"))
        self.icon_stop = QIcon(os.path.join(self.app_base_dir, "assets", "mic_stop_new.png"))

        self.signals = SignalManager()
        
        # 初始化核心狀態 (必須在 init_ui 前)
        self.stt_engine = None
        self._model_load_lock = threading.Lock()
        self.model_loading = False
        self.is_processing_audio = False
        self.hotkey_hold_active = False
        self.settings_panel = None
        self.model_download_dialog = None
        self.start_time = 0

        self.init_ui()
        self.create_tray_icon()
        self._apply_windows_taskbar_identity()

        self.signals.status_changed.connect(self.update_status)
        self.signals.transcription_done.connect(self.handle_transcription)
        self.signals.audio_feedback.connect(self.update_audio_ui)
        self.signals.mic_level.connect(self.update_mic_level)
        self.signals.start_timer.connect(self.on_start_timer)
        self.signals.stop_timer.connect(self.on_stop_timer)
        self.signals.ui_start_recording.connect(self.start_recording)
        self.signals.ui_stop_recording.connect(self.stop_recording)
        self.signals.ui_reset.connect(self.reset_recording_ui)
        
        self.emulator = KeyboardEmulator()

        # 🚀 效能優化：UI 優先顯示，所有耗時 import 延後到背景
        self.ui_timer = QTimer()
        self.ui_timer.timeout.connect(self.check_recording_progress)
        self.recorder = None
        self.stt_engine = None
        
        # 視窗顯示後 50ms 才啟動背景初始化
        QTimer.singleShot(50, self._async_init_services)
        
        # 🚀 啟動優化：立即檢查模型，若無模型則在主視窗顯示前攔截
        self.check_initial_setup()

    def _async_init_services(self):
        """非同步初始化耗時服務 —— 全部移入背景線程"""

        def _init_recorder():
            """在背景線程中執行所有重量級初始化"""
            try:
                # 延遲 import: pyaudio 初始化本身就需要 3-8 秒
                from audio_recorder import AudioRecorder as _AR
                from app_config import get_temp_audio_path
                rec = _AR(output_filename=get_temp_audio_path())
                rec.set_input_gain(self.input_gain)
                try:
                    resolved = rec.resolve_device(self.selected_device_index, self.selected_device_name)
                    rec.set_device(resolved)
                    self.selected_device_index = resolved
                    self.selected_device_name = rec.current_device_name
                except Exception:
                    pass
                rec.start_monitoring()
                self.recorder = rec
                self.signals.start_timer.emit() # 監測啟動後立刻開始更新 UI
                print("音訊服務已在背景啟動。")
            except Exception as e:
                print(f"錄音機初始化失敗: {e}")

        threading.Thread(target=_init_recorder, daemon=True).start()

        # 熱鍵在主線程設定 (keyboard 庫需要在主線程)
        self.setup_hotkeys()

        # 預載模型
        if self.preload_model_on_start:
            threading.Thread(target=self.load_model, daemon=True).start()


    def check_initial_setup(self):
        """若無任何模型，彈出引導視窗。在此模式下，強制隱藏主視窗避免卡死感。"""
        if not self.available_models:
            self.hide() # 確保主視窗絕對隱藏
            print("[System] 未偵測到模型，啟動下載引導...")
            self.active_dialog = OnboardingWizard(self)
            if self.active_dialog.exec() == QDialog.DialogCode.Accepted:
                print("[System] 下載引導完成，準備初始化...")
                # 重新掃描模型並初始化
                try:
                    self.available_models = discover_models(self.local_model_dirs)
                    self.current_model_id = self._choose_initial_model_id()
                    self.target_model_path = self._path_for_model_id(self.current_model_id)
                    self._persist_settings()
                    
                    if hasattr(self, "lbl_status_tip"):
                        self.update_status("正在初始化…")
                    
                    if not self.model_loading and self.target_model_path:
                        threading.Thread(target=self.load_model, daemon=True).start()
                    
                    self.on_models_updated()
                    print("[System] 初始化成功，顯示主界面。")
                except Exception as e:
                    print(f"[Error] 初始化過程發生異常: {e}")
                
                # ✅ 下載完成且配置好後才顯示 UI
                # 先保留引用直到 show() 完成，確保對話框子物件不會被過早回收
                dialog_to_clean = self.active_dialog
                self.show()
                self._apply_windows_taskbar_identity()
                self.raise_()
                self.activateWindow()
                self.active_dialog = None # 現在可以安全清除了
            else:
                self.active_dialog = None
                print("[System] 用戶取消引導，程式退出。")
                sys.exit(0)
        else:
            # 正常啟動，更新清單並顯示 UI
            self.on_models_updated()
            self.show()
            self._apply_windows_taskbar_identity()
            self.raise_()
            self.activateWindow()
    
    def on_models_updated(self):
        """當模型下載或移除後，重新載入模型列表。"""
        self.available_models = discover_models(self.local_model_dirs)
        # 如果當前模型被刪除了，切換回默認模型
        ids = {m["id"] for m in self.available_models}
        if self.current_model_id not in ids:
            self.current_model_id = self._choose_initial_model_id()
            self.target_model_path = self._path_for_model_id(self.current_model_id)
            self.stt_engine = None
            threading.Thread(target=self.load_model, daemon=True).start()

    def get_cleaned_model_name(self, custom_id=None):
        """獲取模型顯示名稱，優先從 MODEL_LABELS 獲取，並移除括號後綴以保持介面精簡"""
        m_id = custom_id if custom_id else self.current_model_id
        if not m_id:
            return "待機"
            
        # 1. 優先從配置檔中查找
        label = MODEL_LABELS.get(m_id, "")
        
        # 2. 如果找不到，嘗試路徑匹配
        if not label:
            m_id_str = str(m_id).lower().replace("\\", "/")
            for k, v in MODEL_LABELS.items():
                if k.lower().replace("\\", "/") in m_id_str:
                    label = v
                    break
        
        # 3. 如果還是找不到，使用 ID 本身
        if not label:
            label = str(m_id)
            
        # 移除括號內容 (例如 "(推薦)")，由 UI 邏輯統一決定是否顯示或保持簡潔
        return re.sub(r'[（\(].*?[）\)]', '', label).strip()

    def _repair_frameless_if_needed(self):
        desired = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        flags = self.windowFlags()
        if (flags & Qt.WindowType.FramelessWindowHint) and (flags & Qt.WindowType.WindowStaysOnTopHint):
            return
        if self.isMinimized():
            return
        was_visible = self.isVisible()
        geom = self.geometry()
        if was_visible: self.hide()
        self.setWindowFlags(desired)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setGeometry(geom)
        if was_visible:
            self.show()
            self._apply_windows_taskbar_identity()
            self.raise_()
            self.activateWindow()

    def _saved_anchor(self):
        anchor = self._settings.get("window_anchor")
        if isinstance(anchor, (list, tuple)) and len(anchor) >= 2:
            return int(anchor[0]), int(anchor[1])
        for key in ("geometry_normal", "geometry_compact"):
            geom = self._settings.get(key)
            if isinstance(geom, (list, tuple)) and len(geom) >= 2:
                return int(geom[0]), int(geom[1])
        return None

    def _saved_normal_size(self):
        geom = self._settings.get("geometry_normal")
        if isinstance(geom, (list, tuple)) and len(geom) == 4:
            try:
                width = max(250, int(geom[2]))
                height = max(50, int(geom[3]))
                return width, height
            except (TypeError, ValueError):
                pass
        return NORMAL_WINDOW_SIZE

    def _screen_for_rect(self, x, y, w, h):
        center = QPoint(int(x + max(w, 1) / 2), int(y + max(h, 1) / 2))
        screen = QApplication.screenAt(center)
        if screen is None:
            screen = QApplication.screenAt(QPoint(int(x), int(y)))
        if screen is None:
            screen = self.screen() or QApplication.primaryScreen()
        return screen

    def _clamp_pos(self, x, y, w, h):
        screen = self._screen_for_rect(x, y, w, h)
        if screen is None:
            return int(x), int(y)
        geo = screen.availableGeometry()
        max_x = geo.x() + geo.width() - int(w)
        max_y = geo.y() + geo.height() - int(h)
        nx = geo.x() if max_x < geo.x() else min(max(int(x), geo.x()), max_x)
        ny = geo.y() if max_y < geo.y() else min(max(int(y), geo.y()), max_y)
        return nx, ny

    def _clamp_current_window(self):
        x, y = self._clamp_pos(self.x(), self.y(), self.width(), self.height())
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)

    def _move_to_screen_center(self, force=False):
        if not self.compact_mode:
            self.resize(*self._saved_normal_size())
        if not force:
            anchor = self._saved_anchor()
            if anchor:
                x, y = self._clamp_pos(anchor[0], anchor[1], self.width(), self.height())
                self.move(x, y)
                return
        screen = self.screen() or QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + (geo.height() - self.height()) // 2
            x, y = self._clamp_pos(x, y, self.width(), self.height())
            self.move(x, y)

    def _on_geometry_settled(self):
        self._clamp_current_window()
        self._persist_geometry()

    def _on_screen_removed(self, _screen=None):
        QTimer.singleShot(0, self._on_geometry_settled)

    def _choose_initial_model_id(self):
        ids_available = {m["id"] for m in self.available_models}
        saved = self._settings.get("model_id")
        if saved and saved in ids_available:
            return saved
        for preferred in MODEL_DEFAULT_PRIORITY:
            if preferred in ids_available:
                return preferred
        return next(iter(ids_available), None)

    def _path_for_model_id(self, model_id):
        for m in self.available_models:
            if m["id"] == model_id: return m["path"]
        return None

    def _persist_settings(self):
        save_settings({
            "model_id": self.current_model_id,
            "speed_mode": self.speed_mode,
            "use_gpu": self.use_gpu,
            "preload_model_on_start": self.preload_model_on_start,
            "mic_device_index": self.selected_device_index,
            "mic_device_name": self.selected_device_name,
            "hotkey_combo": self.hotkey_combo,
            "minimize_tip_shown": self.minimize_tip_shown,
            "compact_mode": self.compact_mode,
            "input_gain": self.input_gain,
            "output_mode": self.output_mode,
            "is_translate": (self.output_mode == "english"),
            "geometry_normal": self._settings.get("geometry_normal"),
            "geometry_compact": self._settings.get("geometry_compact"),
            "window_anchor": self._settings.get("window_anchor"),
            "hotword_packages": self._settings.get("hotword_packages", ["user", "classic", "modern"]),
            "hotword_intensity": self._settings.get("hotword_intensity", 2),
            "ui_bg_theme": self.ui_bg_theme,
        })

    def _update_setting(self, key, value):
        if key == "preload_model_on_start":
            self.preload_model_on_start = bool(value)
        self._settings[key] = value
        self._persist_settings()

    def _persist_geometry(self):
        if not hasattr(self, "compact_mode") or not hasattr(self, "_settings"):
            return
        pos = self.pos()
        size = self.size()
        self._settings["window_anchor"] = [pos.x(), pos.y()]
        if self.compact_mode:
            self._settings["geometry_compact"] = [pos.x(), pos.y(), size.width(), size.height()]
            normal = self._settings.get("geometry_normal")
            if isinstance(normal, (list, tuple)) and len(normal) == 4:
                self._settings["geometry_normal"] = [pos.x(), pos.y(), int(normal[2]), int(normal[3])]
            else:
                self._settings["geometry_normal"] = [pos.x(), pos.y(), NORMAL_WINDOW_SIZE[0], NORMAL_WINDOW_SIZE[1]]
        else:
            self._settings["geometry_normal"] = [pos.x(), pos.y(), size.width(), size.height()]
            self._settings["geometry_compact"] = [pos.x(), pos.y(), 130, 36]
        self._persist_settings()

    def toggle_speed_mode(self):
        """切換辨識精度模式 (fast/balanced/accurate)"""
        modes = ["fast", "balanced", "accurate"]
        idx = (modes.index(self.speed_mode) + 1) % len(modes)
        self.speed_mode = modes[idx]
        if self.stt_engine:
            self.stt_engine.decode_profile = self.speed_mode
        self._persist_settings()
        self.refresh_status_pills()
        self.signals.status_changed.emit(f"辨識精度已切換: {self.speed_mode}")

    def toggle_compact_mode(self):
        """快速切換標準 UI 與簡約 UI，位置沿用當下錨點。"""
        anchor = self.pos()
        self._persist_geometry()
        self.compact_mode = not self.compact_mode
        self._apply_layout_mode(anchor=anchor)
        self._persist_geometry()
        self.signals.status_changed.emit(f"已切換至{'簡約' if self.compact_mode else '標準'}模式")

    def _parse_hotkey(self, combo: str):
        text = (combo or "").strip().lower().replace(" ", "")
        parts = [p for p in text.split("+") if p]
        valid = len(parts) == 2 and parts[0] == "ctrl" and bool(parts[1])
        if not valid: return "ctrl+down", "down", {"ctrl"}, False
        return text, parts[1], {"ctrl"}, True

    def _apply_hotkey_combo(self, combo: str):
        normalized, trigger, modifiers, valid = self._parse_hotkey(combo)
        self.hotkey_combo = normalized
        self._hotkey_trigger_key = trigger
        self._hotkey_modifiers = modifiers
        self._persist_settings()
        if self.compact_mode:
            self.result_text.setPlaceholderText("按住錄音鍵說話…")
        else:
            hotkey_display = self.hotkey_combo.upper().replace("UP", "↑").replace("DOWN", "↓").replace("LEFT", "←").replace("RIGHT", "→")
            self.result_text.setPlaceholderText(f"長按 {hotkey_display} 開始說話")

    def init_ui(self):
        self.setWindowTitle("CantoFlow - 粵語流輸入")
        if not self.app_icon.isNull():
            self.setWindowIcon(self.app_icon)
        self.setMinimumSize(250, 50)
        self.resize(*NORMAL_WINDOW_SIZE)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowSystemMenuHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.stack = QStackedWidget()
        
        # Standard Mode
        self.standard_widget = QWidget()
        standard_outer_layout = QVBoxLayout(self.standard_widget)
        standard_outer_layout.setContentsMargins(0, 0, 0, 0)
        standard_outer_layout.setSpacing(0)

        self.outer_widget = QWidget()
        self.outer_widget.setObjectName("outer")
        self.outer_widget.setStyleSheet(get_main_outer_style(self.ui_bg_theme))

        outer_layout = QVBoxLayout(self.outer_widget)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        # Title Bar
        title_bar = QWidget()
        title_bar.setObjectName("title_bar")
        title_layout = QHBoxLayout(title_bar)
        title_layout.setContentsMargins(8, 3, 6, 3)
        title_layout.setSpacing(6)

        if not self.app_icon.isNull():
            icon_label = QLabel()
            icon_label.setPixmap(self.app_icon.pixmap(20, 20))
            title_layout.addWidget(icon_label)

        app_title = QLabel("CantoFlow")
        app_title.setObjectName("app_title")
        # 標題文字放大一號
        app_title.setStyleSheet("font-size: 13px; font-weight: 800; color: #E5E7EB; margin-left: 2px;")
        title_layout.addWidget(app_title)
        title_layout.addStretch(1)

        self.status_pill = QPushButton("待機")
        self.status_pill.setObjectName("status_pill")
        # 恢復功能與手勢，但不加回提示方塊
        self.status_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.status_pill.clicked.connect(self.show_model_selection_menu)
        title_layout.addWidget(self.status_pill)


        self.btn_toggle_ui = QPushButton("◻")
        self.btn_toggle_ui.setObjectName("win_min_btn")
        self.btn_toggle_ui.setFixedSize(18, 18)
        self.btn_toggle_ui.setToolTip("切換至簡約模式")
        self.btn_toggle_ui.clicked.connect(self.toggle_compact_mode)
        title_layout.addWidget(self.btn_toggle_ui)

        self.btn_win_min = QPushButton("–")
        self.btn_win_min.setObjectName("win_min_btn")
        self.btn_win_min.setFixedSize(18, 18)
        self.btn_win_min.clicked.connect(self.showMinimized)
        title_layout.addWidget(self.btn_win_min)

        self.btn_win_close = QPushButton("×")
        self.btn_win_close.setObjectName("win_close_btn")
        self.btn_win_close.setFixedSize(18, 18)
        self.btn_win_close.clicked.connect(self.close)
        title_layout.addWidget(self.btn_win_close)

        outer_layout.addWidget(title_bar)

        # Main Row
        main_row = QWidget()
        layout = QHBoxLayout(main_row)
        layout.setContentsMargins(8, 4, 8, 2)
        layout.setSpacing(5)

        self.btn_mic = QPushButton()
        self.btn_mic.setObjectName("icon_btn")
        self.btn_mic.setFixedSize(26, 26)
        self.btn_mic.setIcon(self.icon_record)
        self.btn_mic.clicked.connect(self.toggle_recording)
        
        self.lbl_mic_status = QLabel("待機")
        self.lbl_mic_status.hide()
        layout.addWidget(self.btn_mic)

        self.vol_bar = QProgressBar()
        self.vol_bar.setRange(0, 100)
        self.vol_bar.setTextVisible(False)
        self.vol_bar.setFixedSize(3, 24)
        self.vol_bar.setOrientation(Qt.Orientation.Vertical)
        self.vol_bar.setStyleSheet("QProgressBar { background: rgba(255,255,255,15); border-radius: 2px; } QProgressBar::chunk { background: #3DDC97; border-radius: 2px; }")
        layout.addWidget(self.vol_bar)

        self.result_text = QTextEdit()
        self.result_text.setReadOnly(True)
        self.result_text.setObjectName("result_text")
        self.result_text.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # 修正：移除背景托底，但確保文字是白色的
        self.result_text.setStyleSheet("background: transparent; border: none; color: #FFFFFF; font-size: 13px;")
        layout.addWidget(self.result_text)

        self.btn_settings = QPushButton("⚙")
        self.btn_settings.setObjectName("icon_btn")
        self.btn_settings.setFixedSize(23, 23)
        self.btn_settings.clicked.connect(self.show_settings_menu)
        layout.addWidget(self.btn_settings)

        self.btn_lang = QPushButton("速")
        self.btn_lang.setObjectName("icon_btn")
        self.btn_lang.setFixedSize(23, 23)
        self.btn_lang.clicked.connect(self.toggle_speed_mode)
        layout.addWidget(self.btn_lang)

        self.btn_translate = QPushButton("粵")
        self.btn_translate.setObjectName("icon_btn")
        self.btn_translate.setFixedSize(23, 23)
        self.btn_translate.setToolTip("輸出模式：粵 (口語)、中 (書面)、英 (翻譯)")
        self.btn_translate.clicked.connect(self.toggle_translate_mode)
        layout.addWidget(self.btn_translate)

        outer_layout.addWidget(main_row)

        # Status Bar
        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(10)
        
        # 右側：操作提示或辨識狀態 (黃圈位置)
        self.lbl_status_tip = QLabel("")
        self.lbl_status_tip.setObjectName("status_bar")
        bottom_row.addWidget(self.lbl_status_tip, 1)
        
        self.size_grip = QSizeGrip(self)
        self.size_grip.setFixedSize(12, 12)
        bottom_row.addWidget(self.size_grip)
        outer_layout.addLayout(bottom_row)

        standard_outer_layout.addWidget(self.outer_widget)

        # Mini Mode
        self.minimal_widget = QWidget()
        self.minimal_widget.setObjectName("minimal_capsule")
        self.minimal_widget.setFixedSize(130, 36)
        self.minimal_widget.setStyleSheet(get_mini_capsule_style(self.ui_bg_theme))
        self.minimal_widget.setProperty("status", "idle")
        mini_layout = QHBoxLayout(self.minimal_widget)
        mini_layout.setContentsMargins(6, 4, 6, 4)
        mini_layout.setSpacing(6)

        self.btn_mic_mini = QPushButton()
        self.btn_mic_mini.setObjectName("btn_mic_mini")
        self.btn_mic_mini.setFixedSize(26, 26)
        self.btn_mic_mini.setIcon(QIcon(os.path.join(self.app_base_dir, "assets", "mic_record_new.png")))
        self.btn_mic_mini.clicked.connect(self.toggle_recording)

        self.vol_bar_mini = QProgressBar()
        self.vol_bar_mini.setOrientation(Qt.Orientation.Vertical)
        self.vol_bar_mini.setObjectName("vol_bar_mini")
        self.vol_bar_mini.setFixedWidth(4)
        self.vol_bar_mini.setTextVisible(False)

        self.btn_settings_mini = QPushButton("⚙")
        self.btn_settings_mini.setObjectName("btn_settings_mini")
        self.btn_settings_mini.setFixedSize(22, 22)
        self.btn_settings_mini.clicked.connect(self.show_settings_menu)

        self.btn_translate_mini = QPushButton("中")
        self.btn_translate_mini.setObjectName("btn_translate_mini")
        self.btn_translate_mini.setFixedSize(22, 22)
        self.btn_translate_mini.setToolTip("中/英 翻譯切換")
        self.btn_translate_mini.clicked.connect(self.toggle_translate_mode)

        mini_layout.addWidget(self.btn_mic_mini)
        mini_layout.addWidget(self.vol_bar_mini)
        mini_layout.addWidget(self.btn_translate_mini)
        
        self.btn_toggle_ui_mini = QPushButton("▢")
        self.btn_toggle_ui_mini.setObjectName("btn_settings_mini")
        self.btn_toggle_ui_mini.setFixedSize(22, 22)
        self.btn_toggle_ui_mini.setToolTip("切換至標準模式")
        self.btn_toggle_ui_mini.clicked.connect(self.toggle_compact_mode)
        mini_layout.addWidget(self.btn_toggle_ui_mini)

        mini_layout.addWidget(self.btn_settings_mini)

        self.stack.addWidget(self.standard_widget)
        self.stack.addWidget(self.minimal_widget)
        self.setCentralWidget(self.stack)

        self._status_clear_timer = QTimer()
        self._status_clear_timer.setSingleShot(True)
        self._status_clear_timer.timeout.connect(self._clear_status)

        self._geometry_ready = False
        self._geometry_save_timer = QTimer(self)
        self._geometry_save_timer.setSingleShot(True)
        self._geometry_save_timer.timeout.connect(self._on_geometry_settled)
        self._capsule_status_timer = QTimer(self)
        self._capsule_status_timer.setSingleShot(True)
        self._capsule_status_timer.timeout.connect(lambda: self._set_capsule_status("idle"))

        self.drag_pos = None
        self.refresh_status_pills()
        self._apply_hotkey_combo(self.hotkey_combo)
        self._apply_layout_mode(restore=True)
        self._clamp_current_window()
        self._clear_status()  # 啟動時即套用正確的狀態顯示樣式
        self._geometry_ready = True
        self._apply_ui_bg_theme()
        app = QApplication.instance()
        if app is not None:
            app.screenRemoved.connect(self._on_screen_removed)

    def _apply_ui_bg_theme(self):
        if hasattr(self, "outer_widget"):
            self.outer_widget.setStyleSheet(get_main_outer_style(self.ui_bg_theme))
        if hasattr(self, "minimal_widget"):
            status = getattr(self, "_capsule_status", "idle")
            self.minimal_widget.setStyleSheet(get_mini_capsule_style(self.ui_bg_theme))
            self._set_capsule_status(status)

    def on_bg_theme_changed(self, theme_id):
        if theme_id not in UI_BG_THEMES:
            theme_id = UI_BG_THEME_DEFAULT
        self.ui_bg_theme = theme_id
        self._settings["ui_bg_theme"] = theme_id
        self._apply_ui_bg_theme()
        self._persist_settings()
        buttons = getattr(self, "_bg_theme_buttons", {})
        for key, btn in buttons.items():
            btn.setChecked(key == theme_id)

    def _apply_layout_mode(self, anchor=None, restore=False):
        if self.compact_mode:
            self.setFixedSize(130, 36)
            self.stack.setCurrentWidget(self.minimal_widget)
            self._set_capsule_status(getattr(self, "_capsule_status", "idle"))
        else:
            # 先解鎖固定大小限制
            self.setMinimumSize(250, 50)
            self.setMaximumSize(16777215, 16777215)
            self.resize(*self._saved_normal_size())
            self.stack.setCurrentWidget(self.standard_widget)
            self.refresh_status_pills()
            # 補回中間提示文字
            hotkey_display = self.hotkey_combo.upper().replace("UP", "↑").replace("DOWN", "↓").replace("LEFT", "←").replace("RIGHT", "→")
            self.result_text.setPlaceholderText(f"長按 {hotkey_display} 開始說話")

        if anchor is not None:
            x, y = self._clamp_pos(anchor.x(), anchor.y(), self.width(), self.height())
            self.move(x, y)
        elif restore:
            self._move_to_screen_center()
        else:
            saved = self._saved_anchor()
            if saved:
                x, y = self._clamp_pos(saved[0], saved[1], self.width(), self.height())
                self.move(x, y)
            else:
                self._move_to_screen_center(force=True)
        
        # 移除強制顯示與置頂 (由呼叫者或 check_initial_setup 控制)
        if self.isVisible():
            self.show()
            self.raise_()
            if not self.compact_mode:
                self.activateWindow()

    def _set_capsule_status(self, state="idle"):
        self._capsule_status = state or "idle"
        widget = getattr(self, "minimal_widget", None)
        if widget is None:
            return
        widget.setProperty("status", self._capsule_status)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()
        if self._capsule_status in ("ok", "fail"):
            self._capsule_status_timer.start(2800)
        elif hasattr(self, "_capsule_status_timer"):
            self._capsule_status_timer.stop()


    def _apply_status_pill_style(self, state="ready"):
        """統一管理藥丸標籤的樣式，確保紫色基調一致 (v3.0 Premium)"""
        # 基礎顏色定義
        base_purple = "rgba(124, 58, 237, 60)"
        
        styles = {
            "ready": f"background: {base_purple}; border: 1px solid rgba(140, 200, 255, 120); color: #FFFFFF;",
            "loading": f"background: {base_purple}; border: 1px solid rgba(255, 220, 0, 180); color: #FFFFFF;",
            "error": f"background: {base_purple}; border: 1px solid rgba(255, 80, 80, 180); color: #E0E0E0;",
            "recording": f"background: rgba(255, 60, 60, 40); border: 1px solid rgba(255, 60, 60, 180); color: #FFFFFF;"
        }
        
        style = styles.get(state, styles["ready"])
        self.status_pill.setStyleSheet(f"""
            {style}
            border-radius: 9px;
            padding: 2px 10px;
            font-size: 11px;
            font-weight: 700;
        """)

    def _clear_status(self):
        """恢復預設的狀態列文字，具備狀態感知能力"""
        # 如果正在錄音或處理中，不執行清理
        if self.is_recording or self.is_processing_audio:
            return

        if self.model_loading:
            status_text = f"正在載入 {self.get_cleaned_model_name()}..."
            self.lbl_status_tip.setText(status_text)
            self.lbl_status_tip.setStyleSheet("color: #FBBF24; font-size: 10px; font-weight: bold;")
            self.status_pill.setText("載入中...")
            self._apply_status_pill_style("loading")
            return

        if not self.stt_engine:
            status_text = "⚠ 模型未載入 | 請點擊上方標籤選擇模型"
            self.lbl_status_tip.setText(status_text)
            self.lbl_status_tip.setStyleSheet("color: #FF6B6B; font-size: 10px; font-weight: bold;")
            self.status_pill.setText("未載入")
            self._apply_status_pill_style("error")
            return

        # 正常就緒狀態
        is_gpu_active = (self.stt_engine and self.stt_engine.device == "cuda")
        dev = "GPU CUDA" if is_gpu_active else "CPU"
        mode_map = {"fast": "極速", "balanced": "平衡", "accurate": "高準"}
        mode = mode_map.get(self.speed_mode, "極速")
        hotkey_display = self.hotkey_combo.upper().replace("UP", "↑").replace("DOWN", "↓").replace("LEFT", "←").replace("RIGHT", "→")
        
        self.lbl_status_tip.setText(f"{dev} · {mode} | 長按 {hotkey_display} 開始說話")
        self.lbl_status_tip.setStyleSheet("color: #3DDC97; font-size: 10px; font-weight: normal;")
        
        self.status_pill.setText(self.get_cleaned_model_name())
        self._apply_status_pill_style("ready")

    def _apply_dark_titlebar(self, widget):
        try:
            hwnd = int(widget.winId())
            enabled = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(enabled), ctypes.sizeof(enabled))
        except Exception:
            pass

    def show_settings_menu(self):
        if self.settings_panel and self.settings_panel.isVisible():
            self.settings_panel.activateWindow(); return

        dlg = QDialog(self)
        dlg.setWindowTitle("設定")
        if not self.app_icon.isNull():
            dlg.setWindowIcon(self.app_icon)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.setFixedSize(900, 640)
        dlg.setStyleSheet(get_settings_style())

        screen = self.screen() or QApplication.primaryScreen()
        if screen:
            scr_geo = screen.availableGeometry()
            x = scr_geo.x() + (scr_geo.width() - dlg.width()) // 2
            y = scr_geo.y() + (scr_geo.height() - dlg.height()) // 2
            dlg.move(x, y)

        root = QHBoxLayout(dlg)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        nav = QFrame()
        nav.setObjectName("settings_nav")
        nav.setFixedWidth(188)
        nav_layout = QVBoxLayout(nav)
        nav_layout.setContentsMargins(10, 14, 10, 16)
        nav_layout.setSpacing(4)
        calligraphy_path = os.path.join(get_runtime_base_dir(), "assets", "cantoflow_calligraphy.png")
        if os.path.exists(calligraphy_path):
            calligraphy = QLabel()
            calligraphy.setObjectName("settings_calligraphy")
            calligraphy.setAlignment(Qt.AlignmentFlag.AlignCenter)
            calligraphy.setStyleSheet("background: transparent; border: none;")
            pix = QPixmap(calligraphy_path)
            calligraphy.setPixmap(pix.scaled(156, 168, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            nav_layout.addWidget(calligraphy)
        caption = QLabel("偏好設定")
        caption.setObjectName("settings_caption")
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nav_layout.addWidget(caption)

        pages = QStackedWidget()
        nav_group = QButtonGroup(dlg)
        nav_group.setExclusive(True)

        def add_nav_page(page, title):
            index = pages.addWidget(page)
            btn = QPushButton(title)
            btn.setObjectName("settings_nav_btn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            nav_group.addButton(btn, index)
            nav_layout.addWidget(btn)
            if index == 0:
                btn.setChecked(True)
            return index

        nav_group.idClicked.connect(pages.setCurrentIndex)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(8, 16, 16, 14)
        content_layout.setSpacing(10)

        def make_page():
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            content = QWidget()
            content.setObjectName("scroll_content")
            layout = QVBoxLayout(content)
            layout.setContentsMargins(20, 6, 12, 8)
            layout.setSpacing(8)
            scroll.setWidget(content)
            return scroll, layout

        def add_page_header(layout, title, subtitle):
            heading = QLabel(title)
            heading.setObjectName("page_title")
            layout.addWidget(heading)
            detail = QLabel(subtitle)
            detail.setObjectName("page_subtitle")
            detail.setWordWrap(True)
            layout.addWidget(detail)

        def add_section(layout, title, icon=""):
            if layout.count() > 2:
                layout.addSpacing(8)

            title_container = QHBoxLayout()
            lbl = QLabel(title)
            lbl.setObjectName("section_title")
            title_container.addWidget(lbl)
            title_container.addStretch(1)
            layout.addLayout(title_container)

            box = QFrame()
            box.setObjectName("group_box")
            inner = QVBoxLayout(box)
            inner.setContentsMargins(15, 12, 15, 12)
            inner.setSpacing(10)
            layout.addWidget(box)
            return inner

        page_model, lay_model = make_page()
        add_page_header(lay_model, "辨識", "選擇模型、速度和運算方式。更改會先預覽。")
        l_model = add_section(lay_model, "語言辨識模型", "📁")
        model_combo = QComboBox()
        for m in self.available_models:
            model_combo.addItem(m["label"], m["id"])
        if self.current_model_id:
            model_combo.setCurrentIndex(model_combo.findData(self.current_model_id))

        btn_model_apply = QPushButton("切換模型")
        btn_model_apply.clicked.connect(lambda: self.on_model_changed(model_combo.currentData()))

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("當前選用："))
        row1.addWidget(model_combo, 1)
        row1.addWidget(btn_model_apply)
        l_model.addLayout(row1)

        btn_download = QPushButton("模型管理與下載中心…")
        btn_download.clicked.connect(self.open_model_download_dialog)
        l_model.addWidget(btn_download)

        l_speed = add_section(lay_model, "辨識速度與效能模式", "⚡")
        row_speed = QHBoxLayout()
        row_speed.addWidget(QLabel("辨識模式："))
        speed_combo = QComboBox()
        speed_combo.addItem("極速模式 (Fast - 適合簡單對話)", "fast")
        speed_combo.addItem("平衡模式 (Balanced - 平衡速度與準確度)", "balanced")
        speed_combo.addItem("高準度模式 (Accurate - 適合長難句)", "accurate")
        speed_combo.setCurrentIndex(speed_combo.findData(self.speed_mode))
        speed_combo.currentIndexChanged.connect(lambda: self._on_speed_changed_in_settings(speed_combo.currentData()))
        row_speed.addWidget(speed_combo, 1)
        l_speed.addLayout(row_speed)

        cb_gpu = QCheckBox("使用 GPU 加速 (CUDA)")
        cb_gpu.setChecked(self.use_gpu)
        cb_gpu.toggled.connect(self.on_gpu_changed)
        l_speed.addWidget(cb_gpu)
        lay_model.addStretch(1)
        add_nav_page(page_model, "辨識")

        page_audio, lay_audio = make_page()
        add_page_header(lay_audio, "音訊", "設定錄音快捷鍵、麥克風和輸入增益。")
        l_hotkey = add_section(lay_audio, "快捷鍵與音訊設定", "⌨")
        hotkey_display = self.hotkey_combo.upper().replace("UP", "↑").replace("DOWN", "↓").replace("LEFT", "←").replace("RIGHT", "→")
        btn_hotkey_custom = QPushButton(f"錄音快捷鍵  {hotkey_display}")
        btn_hotkey_custom.clicked.connect(lambda: self.on_custom_hotkey_in_settings(btn_hotkey_custom))
        l_hotkey.addWidget(btn_hotkey_custom)

        l_hotkey.addWidget(QLabel(f"麥克風增益  {self.input_gain:.1f}x"))
        gain_slider = QSlider(Qt.Orientation.Horizontal)
        gain_slider.setRange(5, 30)
        gain_slider.setValue(int(self.input_gain * 10))
        gain_slider.valueChanged.connect(lambda v: self._on_gain_changed(v / 10.0))
        l_hotkey.addWidget(gain_slider)

        mic_combo = QComboBox()
        mic_combo.addItem("系統預設裝置", None)
        if self.recorder:
            for dev in self.recorder.get_input_devices():
                mic_combo.addItem(dev["name"], dev["index"])
        selected_row = mic_combo.findData(self.selected_device_index)
        if selected_row < 0 and self.selected_device_name:
            for row in range(mic_combo.count()):
                if mic_combo.itemText(row) == self.selected_device_name:
                    selected_row = row
                    break
        mic_combo.setCurrentIndex(max(0, selected_row))
        mic_combo.currentIndexChanged.connect(lambda: self.on_mic_changed(mic_combo.currentData()))
        l_hotkey.addWidget(QLabel("輸入裝置"))
        l_hotkey.addWidget(mic_combo)
        if self.recorder:
            unavailable = []
            try:
                for hint in self.recorder.get_unavailable_input_hints():
                    label = hint.get("name") or ""
                    if any(token in label for token in ("麥克風", "Microphone", "Mic", "Line-In", "線路", "Line In")):
                        unavailable.append(f"• {label}（{hint.get('reason', '不可用')}）")
            except Exception:
                unavailable = []
            if unavailable:
                hint_lbl = QLabel(
                    "Windows 目前沒有開放這些輸入，所以清單裡看不到。請到「音效設定 → 錄製」啟用後，再開一次本設定：\n"
                    + "\n".join(unavailable[:6])
                )
                hint_lbl.setWordWrap(True)
                hint_lbl.setStyleSheet("color: #FBBF24; font-size: 11px;")
                l_hotkey.addWidget(hint_lbl)
        lay_audio.addStretch(1)
        add_nav_page(page_audio, "音訊")

        page_words, lay_words = make_page()
        add_page_header(lay_words, "詞庫", "管理自訂熱詞，並選擇要套用的語義優化包。")
        from app_config import get_hotwords_path
        l_hw = add_section(lay_words, "自定義熱詞庫", "📚")
        row_hw = QHBoxLayout()
        hw_input = QLineEdit()
        hw_input.setPlaceholderText("輸入新熱詞...")
        hw_input.setStyleSheet("background: #111318; color: #F4F4F5; border: 1px solid #343A46; border-radius: 8px; padding: 6px 10px;")
        btn_hw_add = QPushButton("+")
        btn_hw_add.setFixedSize(36, 32)
        btn_hw_add.setToolTip("加入熱詞")
        row_hw.addWidget(hw_input, 1)
        row_hw.addWidget(btn_hw_add)
        l_hw.addLayout(row_hw)

        hw_list = QListWidget()
        hw_list.setFlow(QListView.Flow.LeftToRight)
        hw_list.setWrapping(True)
        hw_list.setResizeMode(QListView.ResizeMode.Adjust)
        hw_list.setSpacing(8)
        hw_list.setStyleSheet("""
            QListWidget { background: transparent; border: none; outline: none; }
            QListWidget::item { background: #23262E; border: 1px solid #343A46; border-radius: 8px; padding: 4px 12px; color: #F4F4F5; font-size: 12px; }
            QListWidget::item:hover { background: #3A2424; border-color: #7F1D1D; color: #FECACA; }
        """)
        hw_list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hw_list.setFixedHeight(72)
        hw_empty = QLabel("尚未加入熱詞。輸入後按新增，點一下詞彙即可移除。")
        hw_empty.setObjectName("empty_hint")
        hw_empty.setWordWrap(True)
        l_hw.addWidget(hw_empty)
        l_hw.addWidget(hw_list)

        def get_saved_hotwords():
            hw_file = get_hotwords_path()
            words = []
            if os.path.exists(hw_file):
                with open(hw_file, "r", encoding="utf-8") as f:
                    for line in f:
                        w = line.strip()
                        if w and not w.startswith("#"):
                            words.append(w)
            return words

        def refresh_hw_list():
            hw_list.clear()
            words = get_saved_hotwords()
            for hw in words:
                item = QListWidgetItem(f"{hw}  ✕")
                item.setData(Qt.ItemDataRole.UserRole, hw)
                hw_list.addItem(item)
            hw_empty.setVisible(not words)
            hw_list.setVisible(bool(words))

        def on_add_hw():
            new_hw = hw_input.text().strip()
            if not new_hw:
                return
            words = get_saved_hotwords()
            if new_hw not in words:
                hw_file = get_hotwords_path()
                os.makedirs(os.path.dirname(hw_file), exist_ok=True)
                with open(hw_file, "a", encoding="utf-8") as f:
                    f.write(new_hw + "\n")
                if self.stt_engine:
                    self.stt_engine.reload_hotwords(hw_file)
                hw_input.clear()
                refresh_hw_list()

        def on_remove_hw(item):
            hw_to_remove = item.data(Qt.ItemDataRole.UserRole)
            words = get_saved_hotwords()
            if hw_to_remove in words:
                words.remove(hw_to_remove)
                hw_file = get_hotwords_path()
                with open(hw_file, "w", encoding="utf-8") as f:
                    f.write("# 自定義熱詞庫\n")
                    for w in words:
                        f.write(w + "\n")
                if self.stt_engine:
                    self.stt_engine.reload_hotwords(hw_file)
                refresh_hw_list()

        btn_hw_add.clicked.connect(on_add_hw)
        hw_input.returnPressed.connect(on_add_hw)
        hw_list.itemClicked.connect(on_remove_hw)
        refresh_hw_list()

        l_pkg = add_section(lay_words, "官方語義優化包", "🚀")
        l_pkg.addWidget(QLabel("勾選要套用的語義模組，可用於修正人名與潮語。"))

        pkgs = [
            ("classic", "經典修正 (常用詞/人名)"),
            ("modern", "現代生活 (科技/飲食/潮語)"),
            ("politics", "政經時事"),
            ("pro", "專業術語 (醫療/法律/科技)"),
            ("sensitive", "敏感字詞糾正"),
        ]

        self.pkg_checks = {}
        active_pkgs = self._settings.get("hotword_packages", ["user", "classic", "modern"])

        grid = QGridLayout()
        for i, (p_id, p_name) in enumerate(pkgs):
            cb = QCheckBox(p_name)
            cb.setChecked(p_id in active_pkgs)
            cb.toggled.connect(lambda checked, pid=p_id: self._on_single_pkg_toggled(pid, checked))
            grid.addWidget(cb, i // 2, i % 2)
        l_pkg.addLayout(grid)

        l_pkg.addSpacing(10)
        intensity = int(self._settings.get("hotword_intensity", 2) or 0)
        intensity = max(0, min(3, intensity))
        lbl_int = QLabel(f"詞庫套用強度: {['低', '中', '高', '極強'][intensity]}")
        l_pkg.addWidget(lbl_int)

        int_slider = QSlider(Qt.Orientation.Horizontal)
        int_slider.setRange(0, 3)
        int_slider.setValue(intensity)

        def _on_int_changed(v):
            self._settings["hotword_intensity"] = v
            lbl_int.setText(f"詞庫套用強度: {['低', '中', '高', '極強'][v]}")
            self._persist_settings()

        int_slider.valueChanged.connect(_on_int_changed)
        l_pkg.addWidget(int_slider)

        warning_lbl = QLabel("詞庫開得太多時，可能影響正常辨認。")
        warning_lbl.setStyleSheet("color: #A1A1AA; font-size: 12px; margin-top: 4px;")
        l_pkg.addWidget(warning_lbl)
        lay_words.addStretch(1)
        add_nav_page(page_words, "詞庫")

        page_ui, lay_ui = make_page()
        add_page_header(lay_ui, "介面", "調整背景顏色、膠囊模式和啟動行為。")
        l_trans = add_section(lay_ui, "輸出模式說明", "🌐")
        l_trans.addWidget(QLabel("目前支援三種模式，點擊主介面「粵/中/英」按鈕切換："))
        l_trans.addWidget(QLabel("• 粵：廣東話口語轉寫"))
        l_trans.addWidget(QLabel("• 中：自動轉為書面中文"))
        l_trans.addWidget(QLabel("• 英：將語音直接翻譯為英文"))

        l_sys = add_section(lay_ui, "系統介面與啟動", "⚙")
        l_sys.addWidget(QLabel("背景顏色：點選圓形色票。標準列與膠囊會一起換成該深色。"))
        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(10)
        swatch_row.setContentsMargins(2, 2, 2, 2)
        self._bg_theme_buttons = {}
        for theme_id, theme in UI_BG_THEMES.items():
            btn = QPushButton("")
            btn.setObjectName("bg_swatch")
            btn.setFixedSize(28, 28)
            btn.setCheckable(True)
            btn.setChecked(theme_id == self.ui_bg_theme)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(theme["label"])
            btn.setStyleSheet(
                "QPushButton#bg_swatch {"
                f" background: {theme['swatch']};"
                f" border: 2px solid {theme['border']};"
                " border-radius: 14px;"
                " padding: 0px;"
                " min-width: 28px; max-width: 28px;"
                " min-height: 28px; max-height: 28px;"
                "}"
                "QPushButton#bg_swatch:hover {"
                f" background: {theme['swatch']};"
                " border: 2px solid #F4F7FF;"
                "}"
                "QPushButton#bg_swatch:pressed {"
                f" background: {theme['swatch']};"
                " padding: 0px;"
                "}"
                "QPushButton#bg_swatch:checked {"
                f" background: {theme['swatch']};"
                " border: 3px solid #FFFFFF;"
                "}"
            )
            btn.clicked.connect(lambda _checked=False, tid=theme_id: self.on_bg_theme_changed(tid))
            self._bg_theme_buttons[theme_id] = btn
            swatch_row.addWidget(btn)
        swatch_row.addStretch(1)
        l_sys.addLayout(swatch_row)

        cb_compact = QCheckBox("使用膠囊模式 (Mini Mode)")
        cb_compact.setChecked(self.compact_mode)
        cb_compact.toggled.connect(self.on_compact_mode_changed)
        l_sys.addWidget(cb_compact)

        cb_preload = QCheckBox("程式啟動時預載模型")
        cb_preload.setChecked(self.preload_model_on_start)
        cb_preload.toggled.connect(lambda v: self._update_setting("preload_model_on_start", v))
        l_sys.addWidget(cb_preload)
        lay_ui.addStretch(1)
        add_nav_page(page_ui, "介面")

        page_about, lay_about = make_page()
        add_page_header(lay_about, "關於與支持", "查看說明，或選擇一種方式支持開發。")
        l_help = add_section(lay_about, "說明", "💎")
        row_help = QHBoxLayout()
        btn_help = QPushButton("使用說明")
        btn_help.clicked.connect(lambda: self.show_text_dialog("使用說明", MY_TROUBLESHOOTING_TEXT))
        btn_privacy = QPushButton("法律聲明")
        btn_privacy.clicked.connect(lambda: self.show_text_dialog("法律聲明", MY_PRIVACY_POLICY_TEXT))
        row_help.addWidget(btn_help)
        row_help.addWidget(btn_privacy)
        l_help.addLayout(row_help)

        box_support = QFrame()
        box_support.setObjectName("box_support")
        ls_sup = QVBoxLayout(box_support)
        lbl_s_title = QLabel("支持研發")
        lbl_s_title.setObjectName("lbl_support_title")
        ls_sup.addWidget(lbl_s_title)
        purpose_lines = SUPPORT_DESC.strip().splitlines()
        purpose_body = QLabel("\n".join(purpose_lines[1:]).strip())
        purpose_body.setWordWrap(True)
        purpose_body.setStyleSheet("color: #A1A1AA; font-size: 12px;")
        purpose_row = QHBoxLayout()
        purpose_row.setSpacing(12)
        purpose_row.addWidget(purpose_body, 1)
        about_mark_path = os.path.join(get_runtime_base_dir(), "assets", "cantoflow_calligraphy.png")
        if os.path.exists(about_mark_path):
            about_mark = QLabel()
            about_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            about_mark.setStyleSheet("background: transparent; border: none;")
            about_mark.setPixmap(QPixmap(about_mark_path).scaled(72, 104, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            purpose_row.addWidget(about_mark, 0, Qt.AlignmentFlag.AlignVCenter)
        ls_sup.addLayout(purpose_row)
        support_grid = QGridLayout()
        support_grid.setHorizontalSpacing(8)
        support_grid.setVerticalSpacing(8)
        for index, item in enumerate(SUPPORT_LINKS):
            title = item[0]
            action_data = item[1:]

            b = QPushButton(title.replace("🎁 ", ""))
            b.setObjectName("btn_support")
            b.setMinimumHeight(40)

            def _h(c, data=action_data, t=title):
                if len(data) == 1 and str(data[0]).startswith("qr:"):
                    qr_key = data[0]
                    show_sponsor_dialog(self, t, qr_key)
                else:
                    url = data[0]
                    qr_key = data[1] if len(data) > 1 else None
                    if qr_key:
                        show_sponsor_dialog(self, t, qr_key, url)
                    else:
                        QDesktopServices.openUrl(QUrl(url))

            b.clicked.connect(_h)
            support_grid.addWidget(b, index // 2, index % 2)
        ls_sup.addLayout(support_grid)
        lay_about.addWidget(box_support)
        lay_about.addStretch(1)
        add_nav_page(page_about, "關於與支持")
        nav_layout.addStretch(1)

        content_layout.addWidget(pages, 1)

        hint_save = QLabel("更改會先預覽。要保留請按「儲存並關閉」；「不儲存並關閉」會回到開啟設定前的狀態。")
        hint_save.setWordWrap(True)
        hint_save.setStyleSheet("color: #A1A1AA; font-size: 12px;")
        content_layout.addWidget(hint_save)

        close_row = QHBoxLayout()
        btn_discard = QPushButton("不儲存並關閉")
        btn_discard.setMinimumHeight(36)
        btn_discard.clicked.connect(lambda: self._close_settings(dlg, save=False))
        btn_save = QPushButton("儲存並關閉")
        btn_save.setObjectName("btn_primary")
        btn_save.setMinimumHeight(36)
        btn_save.clicked.connect(lambda: self._close_settings(dlg, save=True))
        close_row.addWidget(btn_discard)
        close_row.addWidget(btn_save)
        content_layout.addLayout(close_row)
        root.addWidget(nav)
        root.addWidget(content, 1)

        self.settings_panel = dlg
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.finished.connect(lambda _: self._on_settings_finished())
        self._begin_settings_edit()
        dlg._settings_allow_close = False

        def _reject():
            if getattr(dlg, "_settings_allow_close", False):
                QDialog.reject(dlg)
                return
            self._on_settings_close_requested(dlg)

        def _close_event(event):
            if getattr(dlg, "_settings_allow_close", False):
                QDialog.closeEvent(dlg, event)
                return
            event.ignore()
            self._on_settings_close_requested(dlg)

        dlg.reject = _reject
        dlg.closeEvent = _close_event

        dlg.show()
        self._apply_dark_titlebar(dlg)
        dlg.raise_()
        dlg.activateWindow()



    def _hotwords_file_text(self):
        path = get_hotwords_path()
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            return f.read()

    def _begin_settings_edit(self):
        self._settings_edit_snapshot = {
            "settings": copy.deepcopy(self._settings),
            "current_model_id": self.current_model_id,
            "target_model_path": self.target_model_path,
            "speed_mode": self.speed_mode,
            "use_gpu": self.use_gpu,
            "preload_model_on_start": self.preload_model_on_start,
            "selected_device_index": self.selected_device_index,
            "selected_device_name": self.selected_device_name,
            "hotkey_combo": self.hotkey_combo,
            "compact_mode": self.compact_mode,
            "input_gain": self.input_gain,
            "ui_bg_theme": self.ui_bg_theme,
            "hotwords": self._hotwords_file_text(),
        }

    def _settings_are_dirty(self):
        snap = getattr(self, "_settings_edit_snapshot", None)
        if not snap:
            return False
        checks = (
            self.current_model_id != snap["current_model_id"],
            self.speed_mode != snap["speed_mode"],
            self.use_gpu != snap["use_gpu"],
            self.preload_model_on_start != snap["preload_model_on_start"],
            self.selected_device_index != snap["selected_device_index"],
            self.selected_device_name != snap["selected_device_name"],
            self.hotkey_combo != snap["hotkey_combo"],
            self.compact_mode != snap["compact_mode"],
            float(self.input_gain) != float(snap["input_gain"]),
            self.ui_bg_theme != snap["ui_bg_theme"],
            self._settings.get("hotword_packages") != snap["settings"].get("hotword_packages"),
            self._settings.get("hotword_intensity") != snap["settings"].get("hotword_intensity"),
            self._hotwords_file_text() != snap["hotwords"],
        )
        return any(checks)

    def _restore_settings_snapshot(self):
        snap = getattr(self, "_settings_edit_snapshot", None)
        if not snap:
            return
        need_reload = (
            self.current_model_id != snap["current_model_id"]
            or self.use_gpu != snap["use_gpu"]
        )
        mic_changed = (
            self.selected_device_index != snap["selected_device_index"]
            or self.selected_device_name != snap["selected_device_name"]
        )
        hotkey_changed = self.hotkey_combo != snap["hotkey_combo"]
        compact_changed = self.compact_mode != snap["compact_mode"]
        gain_changed = float(self.input_gain) != float(snap["input_gain"])
        theme_changed = self.ui_bg_theme != snap["ui_bg_theme"]
        hotwords_changed = self._hotwords_file_text() != snap["hotwords"]

        self._settings = copy.deepcopy(snap["settings"])
        self.current_model_id = snap["current_model_id"]
        self.target_model_path = snap["target_model_path"]
        self.speed_mode = snap["speed_mode"]
        self.use_gpu = snap["use_gpu"]
        self.preload_model_on_start = snap["preload_model_on_start"]
        self.selected_device_index = snap["selected_device_index"]
        self.selected_device_name = snap["selected_device_name"]
        self.compact_mode = snap["compact_mode"]
        self.input_gain = snap["input_gain"]
        self.ui_bg_theme = snap["ui_bg_theme"]

        if hotwords_changed:
            path = get_hotwords_path()
            if snap["hotwords"] is None:
                if os.path.exists(path):
                    os.remove(path)
            else:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(snap["hotwords"])
            if self.stt_engine:
                self.stt_engine.reload_hotwords(path)

        if hotkey_changed:
            self._apply_hotkey_combo(snap["hotkey_combo"])
            self.setup_hotkeys()
        if gain_changed and self.recorder:
            self.recorder.set_input_gain(self.input_gain)
        if mic_changed and self.recorder:
            try:
                self.recorder.set_device(self.selected_device_index)
                self.selected_device_index = self.recorder.device_index
                self.selected_device_name = self.recorder.current_device_name
            except Exception as e:
                print(f"還原輸入裝置失敗: {e}")
        if theme_changed:
            self._apply_ui_bg_theme()
        if compact_changed:
            self._apply_layout_mode(anchor=self.pos())
        if self.stt_engine:
            self.stt_engine.decode_profile = self.speed_mode
        self.refresh_status_pills()
        self._persist_settings()
        if need_reload and not self.is_recording and not self.is_processing_audio and not self.model_loading:
            self.stt_engine = None
            threading.Thread(target=self.load_model, daemon=True).start()

    def _finish_settings_dialog(self, dlg):
        dlg._settings_allow_close = True
        self._settings_edit_snapshot = None
        dlg.accept()

    def _close_settings(self, dlg, save):
        if save:
            self._persist_settings()
        else:
            self._restore_settings_snapshot()
        self._finish_settings_dialog(dlg)

    def _on_settings_close_requested(self, dlg):
        if getattr(dlg, "_settings_close_prompt", False):
            return
        if not self._settings_are_dirty():
            self._finish_settings_dialog(dlg)
            return
        dlg._settings_close_prompt = True
        box = QMessageBox(dlg)
        box.setWindowTitle("設定尚未儲存")
        box.setText("設定已更改，但尚未確認儲存。")
        box.setInformativeText("要儲存後關閉，還是不儲存並還原？")
        save_btn = box.addButton("儲存並關閉", QMessageBox.ButtonRole.AcceptRole)
        discard_btn = box.addButton("不儲存並關閉", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        dlg._settings_close_prompt = False
        if clicked == save_btn:
            self._close_settings(dlg, save=True)
        elif clicked == discard_btn:
            self._close_settings(dlg, save=False)

    def _on_settings_finished(self):
        self.settings_panel = None
        self._settings_edit_snapshot = None

    def open_model_download_dialog(self):
        # 確保不會因為舊引用殘留導致無法開啟
        if self.model_download_dialog:
            try:
                self.model_download_dialog.activateWindow()
                return
            except:
                self.model_download_dialog = None

        # [修復] 使用模型搜索路徑列表中的第一個作為下載目標
        download_path = self.local_model_dirs[0] if self.local_model_dirs else ""
        dlg = ModelDownloadDialog(self, {m["id"] for m in self.available_models}, download_path)
        if not self.app_icon.isNull():
            dlg.setWindowIcon(self.app_icon)
        self.model_download_dialog = dlg
        
        # 關鍵：關閉後自動釋放記憶體並重置引用
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.finished.connect(lambda _: setattr(self, 'model_download_dialog', None))
        dlg.download_finished.connect(self._on_model_download_finished)
        
        dlg.show()
        self._apply_dark_titlebar(dlg)
        dlg.raise_()
        dlg.activateWindow()

    def _on_model_download_finished(self, ok, text):
        self.available_models = discover_models(self.local_model_dirs)
        self.model_download_dialog = None
        if ok: self.on_model_changed(self.current_model_id)

    def show_text_dialog(self, title, content):
        dlg = QDialog(self)
        dlg.setWindowTitle(title); dlg.resize(500, 400)
        l = QVBoxLayout(dlg)
        t = QTextEdit(); t.setReadOnly(True); t.setPlainText(content)
        l.addWidget(t)
        b = QPushButton("確定"); b.clicked.connect(dlg.accept); l.addWidget(b)
        dlg.exec()

    def show_qr_dialog(self, title, image_path, footer_text=""):
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.setMinimumWidth(320)
        l = QVBoxLayout(dlg)
        
        # QR Image
        lbl_img = QLabel()
        pix = QPixmap(image_path)
        if not pix.isNull():
            from dialogs import _fit_qr_pixmap, _qr_logical_size
            screen = self.screen() or QApplication.primaryScreen()
            dpr = screen.devicePixelRatio() if screen else 1.0
            fitted = _fit_qr_pixmap(pix, None, dpr)
            lbl_img.setPixmap(fitted)
            lbl_img.setFixedSize(*_qr_logical_size(fitted))
            lbl_img.setScaledContents(False)
            lbl_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
            l.addWidget(lbl_img, 0, Qt.AlignmentFlag.AlignCenter)
        else:
            l.addWidget(QLabel("無法載入收款碼圖片"))
            
        if footer_text:
            f = QLabel(footer_text)
            f.setAlignment(Qt.AlignmentFlag.AlignCenter)
            l.addWidget(f)
            
            btn_copy = QPushButton("複製 ID")
            btn_copy.clicked.connect(lambda: [QApplication.clipboard().setText(footer_text.replace("FPS ID: ", "")), QMessageBox.information(dlg, "已複製", "FPS ID 已複製")])
            l.addWidget(btn_copy)
            
        b = QPushButton("關閉")
        b.clicked.connect(dlg.accept)
        l.addWidget(b)
        dlg.exec()

    def _on_single_pkg_toggled(self, pkg_id, checked):
        # 預設包含所有官方優化包，確保第一次點擊時不會遺失其他包
        default_pkgs = ["user", "classic", "modern", "politics", "pro", "sensitive", "global"]
        pkgs = self._settings.get("hotword_packages", default_pkgs)
        if checked:
            if pkg_id not in pkgs: pkgs.append(pkg_id)
        else:
            if pkg_id in pkgs: pkgs.remove(pkg_id)
        
        # 確保 user 始終存在
        if "user" not in pkgs: pkgs.insert(0, "user")
        
        self._settings["hotword_packages"] = pkgs
        self._persist_settings()
        print(f"[Settings] 熱詞包狀態更新: {pkg_id} -> {checked}, 當前列表: {pkgs}")
        

    def _on_speed_changed_in_settings(self, mode):
        self.speed_mode = mode
        if self.stt_engine: self.stt_engine.decode_profile = mode
        self.refresh_status_pills()
        self._persist_settings()

    def on_custom_hotkey_in_settings(self, btn):
        dlg = HotkeyCaptureDialog(self, self.hotkey_combo)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._apply_hotkey_combo(dlg.captured_combo)
            hotkey_display = self.hotkey_combo.upper().replace("UP", "↑").replace("DOWN", "↓").replace("LEFT", "←").replace("RIGHT", "→")
            btn.setText(f"錄音快捷鍵  {hotkey_display}")
            self.setup_hotkeys()

    def _on_gain_changed(self, gain):
        self.input_gain = gain
        if hasattr(self, "recorder"): self.recorder.set_input_gain(gain)
        self._persist_settings()
        # 更新設定視窗內的 Label (如果存在)
        if self.settings_panel:
            for lbl in self.settings_panel.findChildren(QLabel):
                if "麥克風增益" in lbl.text():
                    lbl.setText(f"麥克風增益: {gain:.1f}x")

    def on_mic_changed(self, index):
        previous_index = self.selected_device_index
        previous_name = self.selected_device_name
        self.selected_device_index = index
        if not self.recorder:
            self._persist_settings()
            return
        try:
            ok = self.recorder.set_device(index)
        except Exception as e:
            ok = False
            print(f"切換輸入裝置失敗: {e}")
        if ok:
            self.selected_device_index = self.recorder.device_index
            self.selected_device_name = self.recorder.current_device_name
            shown = self.selected_device_name or "系統預設裝置"
            self.signals.status_changed.emit(f"已切換輸入：{shown}")
        else:
            self.selected_device_index = previous_index
            self.selected_device_name = previous_name
            err = getattr(self.recorder, "last_error", "") or "無法開啟該輸入裝置"
            self.signals.status_changed.emit(f"⚠ {err}")
        self._persist_settings()

    def on_gpu_changed(self, state):
        self.use_gpu = bool(state)
        self.stt_engine = None
        self._persist_settings()
        if not self.model_loading:
            threading.Thread(target=self.load_model, daemon=True).start()

    def on_compact_mode_changed(self, checked):
        checked = bool(checked)
        if checked == self.compact_mode:
            return
        anchor = self.pos()
        self._persist_geometry()
        self.compact_mode = checked
        self._apply_layout_mode(anchor=anchor)
        self._persist_geometry()

    def show_model_selection_menu(self):
        """點擊狀態標籤彈出模型選擇選單"""
        if self.is_recording or self.is_processing_audio:
            return
            
        menu = QMenu(self)
        menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        for m in self.available_models:
            m_id = m["id"]
            # 獲取基礎名稱
            display_name = self.get_cleaned_model_name(m_id)
            
            # 根據模型 ID 添加標記，確保選單中能清晰辨識 (僅在名稱中未包含時添加)
            if "cantonese" in m_id.lower() and "精準" not in display_name:
                display_name += " (精準)"
            elif "large-v3" in m_id.lower() and "多語" not in display_name:
                display_name += " (多語)"
            elif "medium" in m_id.lower() and "速記" not in display_name:
                display_name += " (速記)"
                
            action = QAction(display_name, self)
            action.setCheckable(True)
            action.setChecked(m_id == self.current_model_id)
            # 使用預設參數捕獲當前的 mid
            action.triggered.connect(lambda checked, mid=m_id: self.on_model_changed(mid))
            menu.addAction(action)
            
        # 在標籤按鈕下方彈出
        pos = self.status_pill.mapToGlobal(self.status_pill.rect().bottomLeft())
        # 稍微往上偏一點點，對齊感更好
        menu.exec(pos)

    def on_model_changed(self, model_id):
        """處理模型切換邏輯"""
        if self.current_model_id == model_id and self.stt_engine:
            return
            
        self.current_model_id = model_id
        self.target_model_path = self._path_for_model_id(model_id)
        self._persist_settings()
        
        # 如果正在錄音或處理中，不立即切換以防崩潰
        if self.is_recording or self.is_processing_audio:
            self.signals.status_changed.emit("等待當前任務結束後切換模型...")
            return
            
        self.update_status(f"正在切換模型: {self.get_cleaned_model_name()}...")
        if not self.model_loading:
            threading.Thread(target=self.load_model, daemon=True).start()

    def toggle_translate_mode(self):
        """由按鈕點擊觸發，執行 粵 -> 中 -> 英 循環切換"""
        modes = ["cantonese", "written", "english"]
        curr = modes.index(self.output_mode) if self.output_mode in modes else 0
        self.output_mode = modes[(curr + 1) % 3]
        self.is_translate = (self.output_mode == "english")
        self._sync_translate_ui()
        self.refresh_status_pills()

    def _sync_translate_ui(self):
        """同步所有 UI 狀態並持久化"""
        self.refresh_status_pills()
        self._persist_settings()
        
        # 強制處理所有 Pending 的 UI 事件
        QApplication.processEvents()
        
        mode_names = {"cantonese": "粵語口語", "written": "中文書面", "english": "英文翻譯"}
        msg = f"模式已切換至：{mode_names.get(self.output_mode, '')}"
        self.signals.status_changed.emit(msg)

    def on_custom_hotkey(self):
        dlg = HotkeyCaptureDialog(self, self.hotkey_combo)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._apply_hotkey_combo(dlg.captured_combo)
            self.setup_hotkeys()

    def refresh_status_pills(self, *args, **kwargs):
        """刷新底部狀態欄與藥丸標籤 - 藥丸標籤永遠固定顯示模型名稱"""
        override_stt = args[0] if args else kwargs.get("override_stt")
        try:
            # 1. 辨識模型標籤 (依用戶要求：永遠只顯示模型名稱，不顯示狀態)
            stt_label = self.get_cleaned_model_name()
            
            if hasattr(self, "status_pill"):
                self.status_pill.setText(stt_label)
                # 根據狀態顯示不同樣式 (統一調用新樣式管理函數)
                if self.model_loading:
                    self._apply_status_pill_style("loading")
                elif not self.stt_engine:
                    self._apply_status_pill_style("error")
                else:
                    self._apply_status_pill_style("ready")
            
            # 2. 速度模式標籤同步更新 (如果有顯示的話)
            if hasattr(self, "btn_lang"):
                self.btn_lang.setText({"fast": "速", "balanced": "衡", "accurate": "準"}.get(self.speed_mode, "速"))

            # 3. 辨識模式按鈕顏色
            mode_map = {"cantonese": ("粵", "#B8C2D9"), "written": ("中", "#3DDC97"), "english": ("英", "#A855F7")}
            short_text, color = mode_map.get(self.output_mode, ("粵", "#B8C2D9"))
            if hasattr(self, "btn_translate"):
                self.btn_translate.setText(short_text)
                self.btn_translate.setStyleSheet(f"color: {color}; font-weight: 800; font-size: 15px;")
            
            # 膠囊模式按鈕同步
            if hasattr(self, "btn_translate_mini"):
                self.btn_translate_mini.setText(short_text)
                self.btn_translate_mini.setStyleSheet(f"color: {color}; font-weight: 800; font-size: 15px;")
            
            # 3. 速度模式標籤
            if hasattr(self, "btn_lang"):
                self.btn_lang.setText({"fast": "速", "balanced": "衡", "accurate": "準"}.get(self.speed_mode, "速"))
                    
            # 4. 提示文字
            if not override_stt:
                hotkey_display = self.hotkey_combo.upper().replace("UP", "↑").replace("DOWN", "↓").replace("LEFT", "←").replace("RIGHT", "→")
                self.lbl_status_tip.setText(f"長按 {hotkey_display} 開始說話")
                self.lbl_status_tip.setStyleSheet("color: rgba(160, 180, 210, 180); font-size: 10px;")
        except Exception as e:
            print(f"刷新狀態標籤失敗: {e}")

    def setup_hotkeys(self):
        if self._hotkey_handler: keyboard.unhook(self._hotkey_handler)
        self._hotkey_handler = keyboard.hook(self._handle_hotkey_event)

    def _handle_hotkey_event(self, e):
        if e.name != self._hotkey_trigger_key: return
        if e.event_type == "down" and all(keyboard.is_pressed(m) for m in self._hotkey_modifiers):
            if not self.is_recording: self.signals.ui_start_recording.emit()
            self.hotkey_hold_active = True
        elif e.event_type == "up" and self.hotkey_hold_active:
            self.hotkey_hold_active = False
            threading.Timer(0.3, lambda: self.signals.ui_stop_recording.emit()).start()

    def toggle_recording(self):
        if self.is_recording: self.signals.ui_stop_recording.emit()
        else: self.signals.ui_start_recording.emit()

    def start_recording(self):
        if self.is_processing_audio or self.is_recording: return
        if not self.stt_engine: 
            if not self.model_loading:
                threading.Thread(target=self.load_model, daemon=True).start()
            return
        self.is_recording = True
        self.start_time = time.time()
        
        # UI 狀態：藥丸變紅，狀態欄變紅
        self.refresh_status_pills("錄音中")
        self.lbl_status_tip.setText("正在錄音...")
        self.lbl_status_tip.setStyleSheet("color: #FF4B4B; font-weight: bold; font-size: 10px;")
        
        self.btn_mic.setIcon(self.icon_stop)
        self.btn_mic.setProperty("recording", "true")
        self.btn_mic.style().unpolish(self.btn_mic)
        self.btn_mic.style().polish(self.btn_mic)
        self._set_capsule_status("recording")
        
        if hasattr(self, "btn_mic_mini"):
            self.btn_mic_mini.setIcon(self.icon_stop)
            self.btn_mic_mini.setProperty("recording", "true")
            self.btn_mic_mini.style().unpolish(self.btn_mic_mini)
            self.btn_mic_mini.style().polish(self.btn_mic_mini)
            
        started = False
        try:
            started = bool(self.recorder and self.recorder.start_recording())
        except Exception as e:
            print(f"開始錄音失敗: {e}")
            started = False
        if started:
            self.signals.start_timer.emit()
            return

        self.is_recording = False
        self.refresh_status_pills()
        self.lbl_status_tip.setText("⚠ 麥克風無法錄音")
        self.lbl_status_tip.setStyleSheet("color: #FF6B6B; font-size: 10px; font-weight: bold;")
        self._set_capsule_status("fail")
        self.btn_mic.setIcon(self.icon_record)
        self.btn_mic.setProperty("recording", "false")
        self.btn_mic.style().unpolish(self.btn_mic)
        self.btn_mic.style().polish(self.btn_mic)
        if hasattr(self, "btn_mic_mini"):
            self.btn_mic_mini.setIcon(self.icon_record)
            self.btn_mic_mini.setProperty("recording", "false")
            self.btn_mic_mini.style().unpolish(self.btn_mic_mini)
            self.btn_mic_mini.style().polish(self.btn_mic_mini)

    def stop_recording(self):
        if not self.is_recording: return
        self.is_recording = False; self.is_processing_audio = True
        self.signals.stop_timer.emit()
        self.refresh_status_pills("辨識中")
        
        # 狀態欄更新：紅圈位置保持不變，黃圈位置變黃色 "辨識中"
        self.lbl_status_tip.setText("辨識中...")
        self.lbl_status_tip.setStyleSheet("color: #FFFF00; font-weight: bold; font-size: 10px;")
        self._set_capsule_status("busy")
        
        self.btn_mic.setIcon(self.icon_record)
        self.btn_mic.setProperty("recording", "false")
        self.btn_mic.style().unpolish(self.btn_mic)
        self.btn_mic.style().polish(self.btn_mic)

        if hasattr(self, "btn_mic_mini"):
            self.btn_mic_mini.setIcon(self.icon_record)
            self.btn_mic_mini.setProperty("recording", "false")
            self.btn_mic_mini.style().unpolish(self.btn_mic_mini)
            self.btn_mic_mini.style().polish(self.btn_mic_mini)
            
        f = self.recorder.stop_recording()
        threading.Thread(target=self.process_audio, args=(f,)).start()

    def process_audio(self, f):
        try:
            # 防禦性檢查：確保引擎已就緒
            if not self.stt_engine:
                self.signals.status_changed.emit("⚠ 辨識引擎未就緒")
                return

            if not f or not os.path.exists(f):
                self.signals.status_changed.emit("⚠ 錄音檔讀取失敗")
                return

            # 1. 獲取用戶在設定中啟用的所有包 (預設全開)
            all_active = self._settings.get("hotword_packages", ["user", "classic", "modern", "politics", "pro", "sensitive", "global"])
            intensity = self._settings.get("hotword_intensity", 2)
            
            # 2. 根據模式實作過濾規則
            if self.output_mode == "written": # 「中」模式
                # 禁用 (忽略) 經典粵語 (classic) 及 現代詞包 (modern)
                filtered_packages = [p for p in all_active if p not in ["classic", "modern"]]
                print(f"[process_audio] 中模式：已過濾口語包，剩餘 {len(filtered_packages)} 個包")
            elif self.output_mode == "english": # 「英」模式
                # 禁用 (忽略) 所有詞包
                filtered_packages = []
                print("[process_audio] 英模式：已禁用所有熱詞包以避免中文干擾")
            else: # 「粵」模式
                # 對所有詞包都適用
                filtered_packages = all_active
                print(f"[process_audio] 粵模式：套用完整熱詞包 ({len(filtered_packages)} 個)")

            hw_settings = {
                "packages": filtered_packages,
                "intensity": intensity
            }
            # 語音辨識與轉換（粵/中/英）
            t = self.stt_engine.transcribe(f, output_mode=self.output_mode, hotword_settings=hw_settings)
            print(f"辨識結果 ({self.output_mode}): {t}")
            self.signals.transcription_done.emit(t)
        except Exception as e:
            err_msg = f"⚠ 辨識異常: {str(e)}"
            print(err_msg)
            self.signals.status_changed.emit(err_msg)
            self._set_capsule_status("fail")
        finally:
            self.signals.ui_reset.emit()

    def handle_transcription(self, t):
        if t:
            self.result_text.setPlainText(t)
            self.emulator.type_text(t)
            self._set_capsule_status("ok")
        else:
            self.update_status("⚠ 不能辨認")
            self._set_capsule_status("fail")

    def update_status(self, text):
        """控制底部狀態列顏色：成功(綠加粗)、失敗(紅加粗)、載入中/一般(綠色)"""
        self.lbl_status_tip.setText(text)
        
        # 1. 失敗或警告 -> 紅色加粗
        if any(k in text for k in ("⚠", "失敗", "錯誤", "警告")):
            self.lbl_status_tip.setStyleSheet("color: #FF6B6B; font-size: 10px; font-weight: bold;")
            self._set_capsule_status("fail")
            self._status_clear_timer.start(4000)
            return

        # 2. 成功或就緒 -> 鮮艷綠色加粗
        if any(k in text for k in ("成功", "就緒", "啟動", "完成")):
            self.lbl_status_tip.setStyleSheet("color: #3DDC97; font-size: 10px; font-weight: bold;")
        else:
            # 3. 載入中或一般訊息 -> 一般綠色
            self.lbl_status_tip.setStyleSheet("color: #3DDC97; font-size: 10px; font-weight: normal;")

        self._status_clear_timer.start(5000)
        


    def load_model(self):
        if self.model_loading: 
            print("[Debug] 模型正在載入中，跳過重複請求。")
            return
        with self._model_load_lock:
            self.model_loading = True
            # 立即更新 UI 顯示載入中
            QTimer.singleShot(0, self._clear_status)
            
            m_name = self.get_cleaned_model_name()
            print(f"[Debug] 開始執行 load_model 線程: {m_name}")
            self.signals.status_changed.emit(f"正在載入 {m_name}...")
            
            try:
                # 診斷檢查：確保模型資料夾存在必要文件
                if not self.target_model_path:
                    raise ValueError("模型路徑為空")
                    
                print(f"[Debug] 檢查模型路徑: {self.target_model_path}")
                if not os.path.exists(self.target_model_path):
                    raise FileNotFoundError(f"找不到路徑: {self.target_model_path}")
                
                # 必要文件檢查
                has_bin = os.path.exists(os.path.join(self.target_model_path, "model.bin"))
                has_safe = os.path.exists(os.path.join(self.target_model_path, "model.safetensors"))
                has_config = os.path.exists(os.path.join(self.target_model_path, "config.json"))
                
                print(f"[Debug] 文件檢查: bin={has_bin}, safe={has_safe}, config={has_config}")
                
                if not has_config:
                    raise FileNotFoundError(f"資料夾內缺少 config.json")
                if not (has_bin or has_safe):
                    raise FileNotFoundError(f"資料夾內缺少權重文件 (model.bin 或 .safetensors)")

                dev = "cuda" if self.use_gpu else "cpu"
                print(f"[Debug] 準備調用 STTEngine (設備: {dev})...")
                
                # 延遲 import
                from stt_engine import STTEngine
                self.stt_engine = STTEngine(
                    local_model_path=self.target_model_path, 
                    device=dev, 
                    decode_profile=self.speed_mode, 
                    model_slot=self.current_model_id
                )
                
                print(f"[Debug] STTEngine 初始化成功！")
                # 載入成功
                self.signals.status_changed.emit(f"模型已就緒 ({dev.upper()})")
                QTimer.singleShot(0, self.refresh_status_pills)
                QTimer.singleShot(1500, self._clear_status)
                
            except Exception as e:
                print(f"[Debug] 模型載入拋出異常: {str(e)}")
                self.stt_engine = None
                self.signals.status_changed.emit(f"載入失敗: {str(e)}")
                QTimer.singleShot(0, self.refresh_status_pills)
                QTimer.singleShot(0, lambda: self._apply_status_pill_style("error"))
            finally:
                self.model_loading = False
                print("[Debug] load_model 線程執行完畢。")

    def check_recording_progress(self):
        if not self.recorder: return
        self.signals.mic_level.emit(self.recorder.rms)
        if self.is_recording:
            self.signals.audio_feedback.emit(self.recorder.rms, time.time() - self.start_time)

    def update_audio_ui(self, rms, dur):
        v = min(int((rms/2000)*100), 100)
        self.vol_bar.setValue(v)
        if hasattr(self, "vol_bar_mini"): self.vol_bar_mini.setValue(v)



    def update_mic_level(self, l):
        v = min(int((l/2000)*100), 100)
        self.vol_bar.setValue(v)
        if hasattr(self, "vol_bar_mini"): self.vol_bar_mini.setValue(v)
        # 錄音時才更新藥丸狀態，閒置時不頻繁重繪以節省效能
        if self.is_recording:
            self.refresh_status_pills("錄音中")

    def on_start_timer(self): self.ui_timer.start(100)
    def on_stop_timer(self): self.ui_timer.stop()
    def reset_recording_ui(self):
        self.is_processing_audio = False
        self.status_pill.setText(self.get_cleaned_model_name())
        # 強制維持品牌紫色藥丸樣式 (統一調用)
        self._apply_status_pill_style("ready")
        
        # 只有在目前不是顯示「錯誤/警告」的情況下，才立即恢復預設狀態
        # 否則讓 update_status 的定時器來處理恢復
        current_text = self.lbl_status_tip.text()
        if not any(k in current_text for k in ("⚠", "失敗", "錯誤", "警告")):
            self._clear_status()
            if getattr(self, "_capsule_status", "idle") not in ("ok", "fail"):
                self._set_capsule_status("idle")

    def create_tray_icon(self):
        self.tray_icon = QSystemTrayIcon(self.app_icon, self)
        self.tray_icon.setToolTip("粵語語音輸入")
        m = QMenu()
        m.addAction("顯示", self.show_and_activate)
        m.addAction("結束", QApplication.instance().quit)
        self.tray_icon.setContextMenu(m)
        self.tray_icon.activated.connect(self.on_tray_icon_activated)
        self.tray_icon.show()

    def on_tray_icon_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_and_activate()

    def _apply_windows_taskbar_identity(self):
        """讓工作列使用粵字圖示，而不是 Python 或舊安裝檔的圖示。"""
        if sys.platform != "win32" or not self.app_icon_path:
            return
        try:
            hwnd = int(self.winId())
            if not hwnd:
                return
            icon_path = os.path.abspath(self.app_icon_path)
            user32 = ctypes.windll.user32
            image_icon = 1
            load_from_file = 0x0010
            wm_seticon = 0x0080
            handles = []
            for kind, size in ((1, 32), (0, 16), (2, 32)):
                handle = user32.LoadImageW(None, icon_path, image_icon, size, size, load_from_file)
                if handle:
                    user32.SendMessageW(hwnd, wm_seticon, kind, handle)
                    handles.append(handle)
            self._taskbar_icon_handles = handles
            _set_window_taskbar_properties(hwnd, "kanaoda.cantoflow.v1", icon_path, "CantoFlow - 粵語流輸入")
        except Exception as e:
            print(f"[Icon] 工作列圖示設定失敗: {e}")

    def show_and_activate(self):
        # 如果模型還沒準備好（還在引導期），禁止顯示主視窗
        if not self.available_models:
            print("[Debug] 模型尚未就緒，嘗試喚醒現有對話框。")
            # 優先嘗試喚醒啟動引導或下載視窗
            target = getattr(self, 'active_dialog', None) or getattr(self, 'model_download_dialog', None)
            if target:
                target.showNormal()
                target.raise_()
                target.activateWindow()
            return
            
        self.showNormal()
        self._apply_windows_taskbar_identity()
        self.activateWindow()
        self.raise_()
        # 針對無邊框視窗，有時需要額外確保它在最上層
        self._repair_frameless_if_needed()
        self._clamp_current_window()
        self._persist_geometry()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "_geometry_ready", False) and not self.compact_mode:
            self._geometry_save_timer.start(250)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton: self.drag_pos = e.globalPosition().toPoint()
    def mouseMoveEvent(self, e):
        if self.drag_pos:
            self.move(self.pos() + e.globalPosition().toPoint() - self.drag_pos)
            self.drag_pos = e.globalPosition().toPoint()
    def mouseReleaseEvent(self, e):
        self.drag_pos = None
        self._clamp_current_window()
        self._persist_geometry()

    def closeEvent(self, e):
        if self.tray_icon.isVisible(): self.hide(); e.ignore()
        else:
            if self.recorder:
                self.recorder.cleanup()
            e.accept()

def _set_window_taskbar_properties(hwnd, app_id, icon_path, display_name):
    """寫入工作列識別與重新啟動圖示，避免工作列繼續顯示直譯器圖示。"""
    ole32 = ctypes.windll.ole32
    shell32 = ctypes.windll.shell32

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", ctypes.c_uint32),
            ("Data2", ctypes.c_uint16),
            ("Data3", ctypes.c_uint16),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", ctypes.c_uint32)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [
            ("vt", ctypes.c_ushort),
            ("reserved1", ctypes.c_ushort),
            ("reserved2", ctypes.c_ushort),
            ("reserved3", ctypes.c_ushort),
            ("data", ctypes.c_void_p),
            ("data2", ctypes.c_void_p),
        ]

    def make_guid(text):
        guid = GUID()
        ole32.CLSIDFromString(text, ctypes.byref(guid))
        return guid

    iid = make_guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
    store = ctypes.c_void_p()
    hr = shell32.SHGetPropertyStoreForWindow(ctypes.c_void_p(hwnd), ctypes.byref(iid), ctypes.byref(store))
    if hr != 0 or not store.value:
        return

    vtbl = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    set_value = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))(vtbl[6])
    commit = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(vtbl[7])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])

    fmtid = make_guid("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}")
    kept = []

    def write_string(pid, value):
        key = PROPERTYKEY(fmtid, pid)
        variant = PROPVARIANT()
        variant.vt = 31
        buffer = ctypes.create_unicode_buffer(value)
        kept.append(buffer)
        variant.data = ctypes.cast(buffer, ctypes.c_void_p)
        set_value(store, ctypes.byref(key), ctypes.byref(variant))

    write_string(5, app_id)
    write_string(3, f'"{sys.executable}" "{os.path.abspath(sys.argv[0])}"')
    write_string(2, f"{icon_path},0")
    write_string(4, display_name)
    commit(store)
    release(store)


if __name__ == "__main__":
    # 凍結環境下 Hugging Face / requests 需 certifi 憑證路徑，否則模型下載會卡在 0%
    try:
        from app_config import configure_ssl_certificates
        configure_ssl_certificates()
    except Exception:
        pass

    # 盡早安裝當機 / 例外記錄（阻止 PyQt6 slot 例外觸發 abort，並寫入 crash.log）
    try:
        import crashlog
        crashlog.install()
    except Exception:
        pass

    # 設置 Windows 任務欄圖示識別碼
    try:
        myappid = 'kanaoda.cantoflow.v1'
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except Exception:
        pass

    # 啟用高 DPI 縮放支持
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv)
    
    # 全域統一 ToolTip 樣式：深色背景、清晰白字、細邊框 (Windows 簡約風格)
    app.setStyleSheet("QToolTip { color: #ffffff; background-color: #2b2b2b; border: 1px solid #767676; padding: 2px; }")

    icon_path = resolve_app_icon_path()
    if icon_path:
        app.setWindowIcon(QIcon(icon_path))
    
    app.setApplicationName("CantoFlow")
    app.setApplicationDisplayName("CantoFlow - 粵語流輸入")
    app.setQuitOnLastWindowClosed(False)
    win = CantoneseSTTApp()
    # win.show() # ✅ 移除此行，由 check_initial_setup 內部判斷顯示時機
    sys.exit(app.exec())
