import threading
import os
import sys
import traceback
import time
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, 
                             QProgressBar, QCheckBox, QDialogButtonBox, QStyle, QApplication, 
                             QFrame, QGridLayout, QScrollArea, QWidget, QMessageBox, QSystemTrayIcon,
                             QStackedWidget, QToolButton, QSizePolicy)
from PyQt6.QtGui import QKeyEvent, QPixmap, QIcon, QDesktopServices, QImage
from PyQt6.QtCore import Qt, pyqtSignal, QSize, QTimer, QUrl
from app_config import (MODEL_DOWNLOAD_CARDS, LLM_DOWNLOAD_CARDS, get_runtime_base_dir, 
                        get_models_dir, SUPPORT_LINKS, SUPPORT_DESC)
import shutil
from app_styles import get_dialog_style, get_wizard_style

try:
    from crashlog import guard as _guard, write as _crashwrite
except Exception:
    def _guard(func):
        return func

    def _crashwrite(tag, message):
        print(f"[{tag}] {message}")

def _qr_logical_size(pix):
    ratio = max(1.0, float(pix.devicePixelRatio() or 1.0))
    return max(1, int(round(pix.width() / ratio))), max(1, int(round(pix.height() / ratio)))


SPONSOR_DIALOG_SIZE = (620, 780)
SPONSOR_QR_FRAME = 520
SPONSOR_LINK_ROW_HEIGHT = 46
PAYME_QR_FALLBACK_SIDE = 268


def _payme_qr_side():
    """贊助 QR 的顯示上限跟 PayMe 原圖走，避免把小圖放大。"""
    path = os.path.join(get_runtime_base_dir(), "assets", "payme_qr.png")
    pix = QPixmap(path)
    if pix.isNull():
        return PAYME_QR_FALLBACK_SIDE
    return max(1, pix.width(), pix.height())


def _sponsor_dialog_metrics():
    """所有贊助彈窗共用同一尺寸；螢幕不夠高時一起縮小，不因 QR 原圖大小而變。"""
    dialog_w, dialog_h = SPONSOR_DIALOG_SIZE
    frame = min(SPONSOR_QR_FRAME, _payme_qr_side())
    screen = QApplication.primaryScreen()
    if screen:
        avail = screen.availableGeometry()
        dialog_w = min(dialog_w, max(460, avail.width() - 48))
        dialog_h = min(dialog_h, max(560, avail.height() - 48))
    frame = min(frame, dialog_w - 88, dialog_h - 250)
    frame = max(180, frame)
    return dialog_w, dialog_h, frame


def _image_luma(image, x, y):
    color = image.pixelColor(x, y)
    if color.alpha() < 20:
        return 255
    return (color.red() + color.green() + color.blue()) / 3.0


def _crop_card_qr(pix):
    """深色付款卡會把真正的 QR 留在卡片中段。只裁出這塊，避免整張卡縮進框後碼本身變小。"""
    image = pix.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    width = image.width()
    height = image.height()
    if width < 40 or height < 40:
        return pix
    corners = (
        _image_luma(image, 1, 1),
        _image_luma(image, width - 2, 1),
        _image_luma(image, 1, height - 2),
        _image_luma(image, width - 2, height - 2),
    )
    if sum(1 for value in corners if value < 70) < 3:
        return pix

    row_hits = []
    for y in range(height):
        bright = 0
        for x in range(width):
            if _image_luma(image, x, y) > 210:
                bright += 1
        row_hits.append(bright)
    col_hits = []
    for x in range(width):
        bright = 0
        for y in range(height):
            if _image_luma(image, x, y) > 210:
                bright += 1
        col_hits.append(bright)

    rows = [y for y, count in enumerate(row_hits) if count > width * 0.28]
    cols = [x for x, count in enumerate(col_hits) if count > height * 0.22]
    if not rows or not cols:
        return pix
    left, right = cols[0], cols[-1]
    top, bottom = rows[0], rows[-1]
    plate_w = right - left + 1
    plate_h = bottom - top + 1
    if plate_w < width * 0.45 or plate_h < height * 0.35:
        return pix
    if abs(plate_w - plate_h) > max(plate_w, plate_h) * 0.18:
        return pix
    pad = max(8, int(round(max(plate_w, plate_h) * 0.04)))
    left = max(0, left - pad)
    top = max(0, top - pad)
    right = min(width - 1, right + pad)
    bottom = min(height - 1, bottom + pad)
    cropped = pix.copy(left, top, right - left + 1, bottom - top + 1)
    return cropped if not cropped.isNull() else pix


def _scale_qr_pixmap(pix, pixel_w, pixel_h):
    """放大時先整數倍最近鄰，再平滑對齊目標尺寸，模組邊緣比較整齊。縮小時直接平滑縮小。"""
    width = max(1, pix.width())
    height = max(1, pix.height())
    if pixel_w == width and pixel_h == height:
        return pix
    current = pix
    if pixel_w > width or pixel_h > height:
        factor = 1
        while width * (factor + 1) <= pixel_w * 1.08 and height * (factor + 1) <= pixel_h * 1.08:
            factor += 1
        if factor > 1:
            current = pix.scaled(
                width * factor,
                height * factor,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
    if current.width() == pixel_w and current.height() == pixel_h:
        return current
    return current.scaled(
        pixel_w,
        pixel_h,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def _fit_qr_pixmap(pix, max_side=None, device_pixel_ratio=1.0):
    """顯示尺寸跟 PayMe 原圖對齊。小於這個尺寸的圖保持原大，大圖才平滑縮小。"""
    payme_side = _payme_qr_side()
    if max_side is None:
        max_side = payme_side
    else:
        max_side = min(int(max_side), payme_side)
    source = _crop_card_qr(pix)
    width = max(1, source.width())
    height = max(1, source.height())
    dpr = max(1.0, float(device_pixel_ratio or 1.0))
    logical_scale = min(1.0, max_side / max(width, height))
    logical_w = max(1, int(round(width * logical_scale)))
    logical_h = max(1, int(round(height * logical_scale)))
    pixel_w = max(1, int(round(logical_w * dpr)))
    pixel_h = max(1, int(round(logical_h * dpr)))
    fitted = _scale_qr_pixmap(source, pixel_w, pixel_h)
    fitted.setDevicePixelRatio(dpr)
    return fitted


def show_sponsor_dialog(parent, title, qr_key, link_url=None):
    """
    統一的贊助彈窗：結合 QR Code 與 跳轉按鈕。
    視覺對齊「支持研發」琥珀色 (Amber) 風格。
    """
    qr_type = qr_key.split(":")[1] if ":" in qr_key else qr_key
    filename = f"{qr_type}_qr.png"
    
    dlg = QDialog(parent)
    dlg.setWindowTitle(f"支持 CantoFlow - {title}")
    dialog_w, dialog_h, qr_frame = _sponsor_dialog_metrics()
    dlg.setFixedSize(dialog_w, dialog_h)
    
    dlg.setStyleSheet("""
        QDialog {
            background: #111318;
            border: 1px solid #2A2F3A;
        }
        QLabel { color: #E4E4E7; }
    """)
    
    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(28, 24, 28, 24)
    layout.setSpacing(14)
    
    # 標題
    header = QLabel(title)
    header.setStyleSheet("font-size: 20px; font-weight: 650; color: #FAFAFA; margin-bottom: 2px;")
    header.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(header)
    
    # 圖片容器跟 PayMe 顯示尺寸走，大圖縮小、小圖不放大。
    img_container = QFrame()
    img_container.setStyleSheet("background: white; border: 1px solid #343A46; border-radius: 12px;")
    img_container.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    img_lay = QVBoxLayout(img_container)
    img_lay.setContentsMargins(14, 14, 14, 14)
    img_lay.setSpacing(0)
    
    img_label = QLabel()
    img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    img_label.setScaledContents(False)
    img_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    
    qr_path = os.path.join(get_runtime_base_dir(), "assets", filename)
    fitted = None
    logical_size = None
    if os.path.exists(qr_path):
        pix = QPixmap(qr_path)
        if not pix.isNull():
            screen = dlg.screen() or QApplication.primaryScreen()
            dpr = screen.devicePixelRatio() if screen else 1.0
            fitted = _fit_qr_pixmap(pix, min(qr_frame, _payme_qr_side()), dpr)
            logical_size = _qr_logical_size(fitted)
            img_label.setPixmap(fitted)
            img_label.setFixedSize(*logical_size)
        else:
            img_label.setText("圖片格式錯誤")
    else:
        img_label.setText(f"未能載入 QR Code\n{filename}")
        img_label.setStyleSheet("color: #A1A1AA; font-size: 14px;")
    
    img_lay.addWidget(img_label, 0, Qt.AlignmentFlag.AlignCenter)
    img_container.setFixedSize(qr_frame + 34, qr_frame + 34)
    layout.addWidget(img_container, 0, Qt.AlignmentFlag.AlignCenter)
    
    # 如果有網址，顯示亮眼的跳轉按鈕
    if link_url and str(link_url).startswith("http"):
        btn_link = QPushButton("打開網址")
        btn_link.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_link.setStyleSheet("""
            QPushButton {
                background: #F4F4F5;
                color: #111318;
                border: none;
                border-radius: 10px;
                font-size: 14px;
                font-weight: 650;
                min-height: 46px;
            }
            QPushButton:hover {
                background: #FFFFFF;
            }
        """)
        
        def safe_open():
            try:
                if link_url:
                    QDesktopServices.openUrl(QUrl(str(link_url)))
            except Exception as e:
                print(f"[Error] Failed to open URL: {e}")
                
        btn_link.clicked.connect(safe_open)
        btn_link.setFixedHeight(SPONSOR_LINK_ROW_HEIGHT)
        layout.addWidget(btn_link)
    else:
        link_spacer = QWidget()
        link_spacer.setFixedHeight(SPONSOR_LINK_ROW_HEIGHT)
        layout.addWidget(link_spacer)
    
    hint = QLabel("感謝您的支持！您的贊助是我們持續優化粵語辨識模型的唯一動力。")
    hint.setStyleSheet("color: #A1A1AA; font-size: 12px;")
    hint.setWordWrap(True)
    hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(hint)
    
    btn_close = QPushButton("完成")
    # 基礎按鈕樣式
    btn_close.setStyleSheet("""
        QPushButton {
            background: #23262E;
            color: #F4F4F5;
            border: 1px solid #343A46;
            border-radius: 8px;
            min-height: 38px;
            font-weight: 650;
        }
        QPushButton:hover {
            background: #2C313B;
            color: white;
        }
    """)
    btn_close.clicked.connect(dlg.accept)
    layout.addWidget(btn_close)

    dlg.setFixedSize(dialog_w, dialog_h)
    screen = dlg.screen() or QApplication.primaryScreen()
    if screen:
        geom = dlg.frameGeometry()
        geom.moveCenter(screen.availableGeometry().center())
        dlg.move(geom.topLeft())
    
    dlg.exec()

class ModelDownloadDialog(QDialog):
    progress_changed = pyqtSignal(int, str, str)
    download_finished = pyqtSignal(bool, str)

    def __init__(self, parent=None, installed_model_ids=None, local_model_dir=None):
        super().__init__(parent)
        self.local_model_dir = local_model_dir or get_models_dir()
        self._is_downloading = False
        self.setWindowTitle("模型下載管理")
        try:
            from app_config import resolve_app_icon_path
            icon_path = resolve_app_icon_path()
            if icon_path:
                self.setWindowIcon(QIcon(icon_path))
        except Exception:
            pass
        self.resize(620, 600)
        self.setMinimumWidth(600)
        self.setModal(False)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowMinimizeButtonHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(get_dialog_style())
        self._installed = set(installed_model_ids or [])
        self._checks = {}
        self._delete_btns = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        try:
            from app_config import resolve_app_icon_path
            icon_path = resolve_app_icon_path()
            if icon_path:
                title_icon = QLabel()
                title_icon.setPixmap(QIcon(icon_path).pixmap(28, 28))
                title_row.addWidget(title_icon)
        except Exception:
            pass
        title = QLabel("模型管理")
        title.setObjectName("dialog_title")
        title_row.addWidget(title)
        title_row.addStretch(1)
        root.addLayout(title_row)
        
        # 修正：強制居中
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(
                geo.x() + (geo.width() - self.width()) // 2,
                geo.y() + (geo.height() - self.height()) // 2
            )

        # Scroll Area for models
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 10, 0) # 預留滾動條空間
        scroll_layout.setSpacing(10)

        desc = QLabel("可勾選下載新模型，或移除已安裝模型以節省空間。")
        desc.setWordWrap(True)
        root.addWidget(desc)

        def add_model_card(card, layout_to_add):
            frame = QFrame()
            frame.setStyleSheet("QFrame{border:1px solid #2A2F3A; border-radius:12px; background:#181B22;}")
            
            # 使用 QHBoxLayout 作為頂層，左側為文本，右側為按鈕
            card_layout = QHBoxLayout(frame)
            card_layout.setContentsMargins(15, 12, 15, 12)
            card_layout.setSpacing(10)

            # 左側文本容器
            text_container = QVBoxLayout()
            text_container.setSpacing(4)

            # 第一行：標題與標籤
            title_row = QHBoxLayout()
            is_installed = card["id"] in self._installed
            cb = QCheckBox(card['title'])
            cb.setStyleSheet("font-weight: 650; font-size: 14px; color: #FAFAFA;")
            cb.setChecked(not is_installed)
            if is_installed:
                cb.setEnabled(False) # 已安裝則不可再勾選下載
            title_row.addWidget(cb, 1)
            size_lbl = QLabel(card['size'])
            size_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            size_lbl.setStyleSheet("color: #A1A1AA; font-size: 12px;")
            title_row.addWidget(size_lbl)
            text_container.addLayout(title_row)

            # 第二行：風格與標點
            info_row = QHBoxLayout()
            style_lbl = QLabel(f"風格：{card['style']}")
            style_lbl.setStyleSheet("color: #D4D4D8; font-size: 12px;")
            info_row.addWidget(style_lbl, 1)
            punct_text = card['punct'].replace("✅", "").strip()
            punct_lbl = QLabel(punct_text)
            punct_lbl.setStyleSheet("color: #3DDC97;" if "有標點" in punct_text else "color: #FF4D4D;")
            punct_lbl.setToolTip("標點符號支援狀態")
            punct_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            info_row.addWidget(punct_lbl)
            text_container.addLayout(info_row)

            # 第三行：適用場景
            best_lbl = QLabel(f"適用：{card['best_for']}")
            best_lbl.setStyleSheet("color: #A1A1AA; font-size: 12px; font-weight: 600;")
            best_lbl.setWordWrap(True)
            text_container.addWidget(best_lbl)

            card_layout.addLayout(text_container, 1)

            if card["id"] in self._installed:
                frame.setStyleSheet("QFrame{border:1px solid #2A2F3A; border-radius:12px; background:#16181E;}")
                cb.setStyleSheet("font-weight: 650; font-size: 14px; color: #A1A1AA;")
                style_lbl.setStyleSheet("color: #71717A; font-size: 12px;")
                best_lbl.setStyleSheet("color: #71717A; font-size: 12px; font-weight: 600;")
                
                action_container = QVBoxLayout()
                action_container.setAlignment(Qt.AlignmentFlag.AlignCenter)
                installed_lbl = QLabel("已安裝")
                installed_lbl.setStyleSheet("color:#A1A1AA; font-weight:650; font-size:11px;")
                action_container.addWidget(installed_lbl, 0, Qt.AlignmentFlag.AlignCenter)
                
                btn_del = QPushButton("移除")
                btn_del.setFixedSize(50, 24)
                btn_del.setStyleSheet("""
                    QPushButton { background: #23262E; color: #D4D4D8; border: 1px solid #343A46; border-radius: 6px; font-size: 11px; }
                    QPushButton:hover { background: rgba(255, 60, 60, 40); border-color: #FF4D4D; color: white; }
                """)
                btn_del.clicked.connect(lambda checked, c=card: self.delete_model(c))
                action_container.addWidget(btn_del)
                card_layout.addLayout(action_container)
                cb.setChecked(False)
            
            layout_to_add.addWidget(frame)
            self._checks[card["id"]] = cb

        # 1. 語音辨識模型 (STT)
        stt_header = QLabel("語音辨識模型")
        stt_header.setStyleSheet("font-weight: 650; color: #F4F4F5; font-size: 14px; margin-top: 4px;")
        scroll_layout.addWidget(stt_header)
        for card in MODEL_DOWNLOAD_CARDS:
            add_model_card(card, scroll_layout)

        # 2. AI 翻譯與文本校對模型 (LLM) - 已移除

        scroll_layout.addStretch(1)
        scroll.setWidget(scroll_content)
        root.addWidget(scroll)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        root.addWidget(self.progress)
        self.lbl_progress = QLabel("等待開始")
        root.addWidget(self.lbl_progress)
        self.lbl_detail = QLabel("尚未開始")
        self.lbl_detail.setStyleSheet("color:#A1A1AA; font-size:12px;")
        root.addWidget(self.lbl_detail)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_start = QPushButton("開始下載所選模型")
        self.btn_start.setObjectName("btn_primary")
        self.btn_start.setMinimumHeight(36)
        self.btn_close = QPushButton("關閉")
        self.btn_close.setMinimumHeight(36)
        self.btn_close.setMinimumWidth(76)
        self.btn_start.clicked.connect(self.start_download)
        self.btn_close.clicked.connect(self.close)
        btns.addWidget(self.btn_start)
        btns.addWidget(self.btn_close)
        root.addLayout(btns)

        self.progress_changed.connect(self._on_progress)
        self.download_finished.connect(self._on_finished)

    def selected_models(self):
        return [mid for mid, cb in self._checks.items() if cb.isChecked()]

    def start_download(self):
        models = self.selected_models()
        if not models:
            self.lbl_progress.setText("請先勾選至少一個模型")
            return
        self.btn_start.setEnabled(False)
        self._is_downloading = True
        self.btn_close.setEnabled(True)
        threading.Thread(target=self._worker, args=(models,), daemon=True).start()

    def _worker(self, models):
        from download_model import pre_download_model
        ok_count = 0
        total = len(models)
        for idx, mid in enumerate(models, start=1):
            self.progress_changed.emit(int(((idx - 1) / total) * 100), f"下載中：{mid}", "準備中…")
            last_error = {"msg": ""}
            def _capture_error(msg):
                last_error["msg"] = msg or ""
            result = pre_download_model(
                mid,
                self.local_model_dir,
                progress_callback=lambda p, _idx=idx, _total=total, _mid=mid: self._on_model_progress(_idx, _total, _mid, p),
                error_callback=_capture_error,
            )
            if result:
                ok_count += 1
                self.progress_changed.emit(int((idx / total) * 100), f"完成：{mid}", "已完成")
            else:
                reason = last_error["msg"].strip() or "下載失敗（未知原因）"
                self.progress_changed.emit(int((idx / total) * 100), f"失敗：{mid}", reason)
        if ok_count == total:
            self.download_finished.emit(True, "所選模型已完成下載")
        elif ok_count == 0:
            self.download_finished.emit(False, "下載失敗，請檢查網路後重試")
        else:
            self.download_finished.emit(False, f"部分完成：{ok_count}/{total}")

    def _on_model_progress(self, idx, total, mid, payload):
        model_ratio = (idx - 1) / total
        model_span = 1 / total
        inner = max(0.0, min(1.0, float(payload.get("percent", 0)) / 100.0))
        overall = int((model_ratio + model_span * inner) * 100)
        downloaded = self._fmt_size(payload.get("downloaded_bytes", 0))
        all_size = self._fmt_size(payload.get("total_bytes", 0))
        speed = self._fmt_speed(payload.get("speed_bps", 0))
        eta = self._fmt_eta(payload.get("eta_seconds", 0))
        detail = f"{downloaded} / {all_size}  ·  {speed}  ·  ETA {eta}"
        text = payload.get("text") or f"下載中：{mid}"
        self.progress_changed.emit(overall, text, detail)

    def _on_progress(self, value, text, detail):
        self.progress.setValue(value)
        self.lbl_progress.setText(text)
        self.lbl_detail.setText(detail)

    def _on_finished(self, ok, text):
        self._is_downloading = False
        self.lbl_progress.setText(text)
        self.lbl_detail.setText("完成" if ok else "失敗")
        self.btn_start.setEnabled(True)
        self.btn_close.setEnabled(True)
        self.btn_close.setText("關閉")

    @staticmethod
    def _fmt_size(size):
        v = float(size or 0.0)
        units = ["B", "KB", "MB", "GB", "TB"]
        idx = 0
        while v >= 1024 and idx < len(units) - 1:
            v /= 1024.0
            idx += 1
        return f"{v:.1f} {units[idx]}"

    @staticmethod
    def _fmt_speed(speed_bps):
        return f"{ModelDownloadDialog._fmt_size(speed_bps)}/s"

    @staticmethod
    def _fmt_eta(seconds):
        s = int(max(0, seconds or 0))
        if s < 60:
            return f"{s}s"
        m, ss = divmod(s, 60)
        if m < 60:
            return f"{m}m {ss:02d}s"
        h, mm = divmod(m, 60)
        return f"{h}h {mm:02d}m"

    def _hide_to_background(self):
        """下載中則隱藏，否則關閉"""
        if self._is_downloading:
            self.hide()
        else:
            self.close()

    def delete_model(self, card):
        from PyQt6.QtWidgets import QMessageBox
        ret = QMessageBox.question(self, "確認移除", f"確定要移除模型「{card['title']}」嗎？\n這將釋放約 {card['size']} 的空間。", 
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ret == QMessageBox.StandardButton.Yes:
            target_path = os.path.join(self.local_model_dir, card["id"])
            try:
                if os.path.exists(target_path):
                    shutil.rmtree(target_path)
                    QMessageBox.information(self, "已移除", f"模型 {card['id']} 已成功移除。")
                    self._installed.discard(card["id"])
                    self.parent().on_models_updated() # 通知主視窗更新列表
                    self.close() # 關閉視窗以強制重新打開時更新 UI (簡單處理)
                else:
                    QMessageBox.warning(self, "錯誤", "找不到模型檔案目錄。")
            except Exception as e:
                QMessageBox.critical(self, "移除失敗", f"無法刪除目錄：{str(e)}")

    def closeEvent(self, event):
        if self._is_downloading:
            self.hide()
            event.ignore()
            return
        super().closeEvent(event)


class HotkeyCaptureDialog(QDialog):
    """按鍵擷取視窗：只接受 Ctrl + 一個鍵。"""

    def __init__(self, parent=None, current_combo="ctrl+down"):
        super().__init__(parent)
        self.setWindowTitle("選擇錄音快捷鍵")
        self.setModal(True)
        self.setFixedSize(420, 170)
        self.captured_combo = current_combo
        self._is_capturing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        title_row = QHBoxLayout()
        self.lbl_icon = QLabel("⌨")
        self.lbl_icon.setStyleSheet("font-size: 20px;")
        self.lbl_hint = QLabel("按「開始擷取」，然後按住 Ctrl 再按一個鍵")
        self.lbl_hint.setStyleSheet("font-size: 13px;")
        title_row.addWidget(self.lbl_icon)
        title_row.addWidget(self.lbl_hint, 1)
        root.addLayout(title_row)

        hotkey_display = current_combo.upper().replace("UP", "↑").replace("DOWN", "↓").replace("LEFT", "←").replace("RIGHT", "→")
        self.lbl_value = QLabel(f"目前：{hotkey_display}")
        self.lbl_value.setStyleSheet("font-size: 14px; font-weight: 600;")
        root.addWidget(self.lbl_value)

        self.btn_capture = QPushButton("開始擷取")
        self.btn_capture.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        self.btn_capture.clicked.connect(self.start_capture)
        root.addWidget(self.btn_capture, alignment=Qt.AlignmentFlag.AlignLeft)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        # 確保在螢幕中央彈出
        self._center_on_screen()

    def _center_on_screen(self):
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + (geo.height() - self.height()) // 2
            self.move(x, y)

    def start_capture(self):
        self._is_capturing = True
        self.lbl_hint.setText("請按住 Ctrl，再按一個鍵…")
        self.btn_capture.setText("擷取中…")
        self.btn_capture.setEnabled(False)
        self.setFocus()

    def keyPressEvent(self, event: QKeyEvent):
        if not self._is_capturing:
            super().keyPressEvent(event)
            return
        combo = self._combo_from_event(event)
        if combo:
            self.captured_combo = combo
            hotkey_display = combo.upper().replace("UP", "↑").replace("DOWN", "↓").replace("LEFT", "←").replace("RIGHT", "→")
            self.lbl_value.setText(f"已選：{hotkey_display}")
            self.lbl_hint.setText("已擷取快捷鍵")
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)
            self._is_capturing = False
            self.btn_capture.setText("重新擷取")
            self.btn_capture.setEnabled(True)

    def _combo_from_event(self, event: QKeyEvent):
        if not (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.lbl_hint.setText("請按住 Ctrl 再按鍵")
            return None
        key = event.key()
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
            return None
        trigger = self._qt_key_to_name(key)
        if not trigger:
            self.lbl_hint.setText("此按鍵暫不支援，請換一個")
            return None
        return f"ctrl+{trigger}"

    def _qt_key_to_name(self, key):
        if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            return chr(key).lower()
        if Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            return chr(key)
        if Qt.Key.Key_F1 <= key <= Qt.Key.Key_F24:
            return f"f{key - Qt.Key.Key_F1 + 1}"

        mapping = {
            Qt.Key.Key_Space: "space",
            Qt.Key.Key_Up: "up",
            Qt.Key.Key_Down: "down",
            Qt.Key.Key_Left: "left",
            Qt.Key.Key_Right: "right",
            Qt.Key.Key_Return: "enter",
            Qt.Key.Key_Enter: "enter",
            Qt.Key.Key_Tab: "tab",
            Qt.Key.Key_Backspace: "backspace",
            Qt.Key.Key_Delete: "delete",
            Qt.Key.Key_Home: "home",
            Qt.Key.Key_End: "end",
            Qt.Key.Key_PageUp: "pageup",
            Qt.Key.Key_PageDown: "pagedown",
            Qt.Key.Key_Escape: "esc",
            Qt.Key.Key_Minus: "-",
            Qt.Key.Key_Equal: "=",
            Qt.Key.Key_BracketLeft: "[",
            Qt.Key.Key_BracketRight: "]",
            Qt.Key.Key_Backslash: "\\",
            Qt.Key.Key_Semicolon: ";",
            Qt.Key.Key_Apostrophe: "'",
            Qt.Key.Key_Comma: ",",
            Qt.Key.Key_Period: ".",
            Qt.Key.Key_Slash: "/",
            Qt.Key.Key_QuoteLeft: "`",
        }
        return mapping.get(key)


class SupportTile(QFrame):
    """支持卡片：採用與模型卡片一致的 Tickbox 語法。"""
    clicked = pyqtSignal(str, str, str) # name, url, qr_key

    def __init__(self, name, desc, url, qr_key=None, parent=None):
        super().__init__(parent)
        self.setObjectName("support_tile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_url = url
        self.qr_key = qr_key
        self.is_selected = False
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)
        
        # 強制注入琥珀色卡片視覺樣式 (對齊支持研發風格)
        self.setStyleSheet("""
            QFrame#support_tile {
                background: #181B22;
                border: 1px solid #2A2F3A;
                border-radius: 12px;
            }
            QFrame#support_tile:hover {
                background: #1C1F26;
                border: 1px solid #525866;
            }
            QFrame#support_tile[selected="true"] {
                border: 1px solid #E4E4E7;
                background: #23262E;
            }
            QLabel { color: #F4F4F5; }
            QLabel#card_desc { color: #A1A1AA; }
        """)
        
        # 左側：Tickbox (Windows Native Style)
        self.tick_box = QCheckBox()
        self.tick_box.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.tick_box.setStyleSheet("QCheckBox { margin-right: 5px; }")
        layout.addWidget(self.tick_box)
        
        # 根據名稱設置圖標 (Icon Prefix)
        self.icon_lbl = QLabel(name[:1])
        self.icon_lbl.setFixedSize(32, 32)
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_lbl.setStyleSheet("background:#23262E; color:#F4F4F5; border:1px solid #343A46; border-radius:8px; font-size:13px; font-weight:650;")
        layout.addWidget(self.icon_lbl)
        
        # 中間：資訊
        info_container = QVBoxLayout()
        info_container.setSpacing(6)
        
        title_row = QHBoxLayout()
        self.title_lbl = QLabel(name)
        self.title_lbl.setObjectName("card_title")
        self.title_lbl.setStyleSheet("font-size: 15px; font-weight: 650; color: #FAFAFA;")
        title_row.addWidget(self.title_lbl)
        
        title_row.addStretch()
        info_container.addLayout(title_row)
        
        self.desc_lbl = QLabel(desc)
        self.desc_lbl.setObjectName("card_desc")
        self.desc_lbl.setWordWrap(True)
        self.desc_lbl.setStyleSheet("color: #94A3B8; font-size: 12px;")
        info_container.addWidget(self.desc_lbl)
        
        layout.addLayout(info_container, 1)
        
        # 右側：實體動作按鈕 (暗示這是可點擊的)
        self.btn_action = QPushButton("支持")
        self.btn_action.setFixedSize(60, 32)
        self.btn_action.setStyleSheet("""
            QPushButton {
                background: #23262E;
                color: #F4F4F5;
                border: 1px solid #343A46;
                border-radius: 8px;
                font-weight: 650;
                font-size: 13px;
            }
            QPushButton:hover {
                background: #2C313B;
                color: white;
            }
        """)
        # 點擊按鈕也觸發 Tile 點擊
        self.btn_action.clicked.connect(lambda: self.clicked.emit(self.title_lbl.text(), self.action_url, self.qr_key))
        layout.addWidget(self.btn_action)

    def set_selected(self, selected):
        self.is_selected = selected
        self.tick_box.setChecked(selected)
        self.setProperty("selected", "true" if selected else "false")
        self.update()

    def mouseReleaseEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self.set_selected(True)
                # 使用 QTimer 延遲觸發，避免阻塞事件循環導致 UI 鎖死
                QTimer.singleShot(10, lambda: self.clicked.emit(self.title_lbl.text(), self.action_url, self.qr_key))
                event.accept()
        except Exception:
            _crashwrite("SLOT", f"SupportTile.mouseReleaseEvent:\n{traceback.format_exc()}")
        super().mouseReleaseEvent(event)


class ModelCard(QFrame):
    """精美模型選擇卡片 - 徹底還原附圖之 Tickbox 與 資訊佈局。"""
    clicked = pyqtSignal(str)

    def __init__(self, model_data, is_recommended=False, parent=None):
        super().__init__(parent)
        self.model_id = model_data["id"]
        self.setObjectName("model_card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.is_selected = False
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(14)
        
        # 強制注入模型卡片視覺樣式 (一致性)
        self.setStyleSheet("""
            QFrame#model_card {
                background: #181B22;
                border: 1px solid #2A2F3A;
                border-radius: 12px;
            }
            QFrame#model_card:hover {
                background: #1C1F26;
                border: 1px solid #525866;
            }
            QFrame#model_card[selected="true"] {
                background: #23262E;
                border: 1px solid #E4E4E7;
            }
        """)
        
        # 左側：Tickbox (Windows Native Style)
        self.tick_box = QCheckBox()
        self.tick_box.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.tick_box.setStyleSheet("QCheckBox { margin-right: 5px; }")
        layout.addWidget(self.tick_box)
        
        # 右側：內容區
        content_layout = QVBoxLayout()
        content_layout.setSpacing(6)
        
        # 第一列：標題 + 推薦 Tag
        self.title_row = QHBoxLayout()
        self.title_row.setSpacing(10)
        title = QLabel(model_data["title"])
        title.setObjectName("card_title")
        self.title_row.addWidget(title)
        
        self.title_row.addStretch()
        content_layout.addLayout(self.title_row)
        
        # 第二列：描述 + 大小
        info_row = QHBoxLayout()
        info_row.setSpacing(15)
        desc = QLabel(model_data.get("style", ""))
        desc.setObjectName("card_desc")
        info_row.addWidget(desc)
        
        size = QLabel(model_data.get("size", "未知"))
        size.setObjectName("card_desc")
        info_row.addWidget(size)
        info_row.addStretch()
        content_layout.addLayout(info_row)
        
        # 第三列：適用場景 (🎯 適用)
        best_lbl = QLabel(f"適用：{model_data.get('best_for', '未知')}")
        best_lbl.setObjectName("card_desc")
        best_lbl.setStyleSheet("color: #A1A1AA; font-weight: 600; font-size: 12px;")
        best_lbl.setWordWrap(True)
        content_layout.addWidget(best_lbl)
        
        layout.addLayout(content_layout, 1)
        
        self.set_selected(is_recommended)

    def set_selected(self, selected):
        self.is_selected = selected
        self.tick_box.setChecked(selected)
        self.setProperty("selected", "true" if selected else "false")
        self.update()

    def mousePressEvent(self, event):
        try:
            self.clicked.emit(self.model_id)
            event.accept()
        except Exception:
            _crashwrite("SLOT", f"ModelCard.mousePressEvent:\n{traceback.format_exc()}")


class OnboardingWizard(QDialog):
    """兩階段導航引導：支持作者 -> 模型配置。"""
    WIZARD_W, WIZARD_H = 720, 800

    def __init__(self, parent=None):
        super().__init__(parent)
        from app_config import detect_hardware_capability, get_recommended_model_id

        self._support_acknowledged = False
        
        self.setWindowTitle("CantoFlow - 初始化設定")
        try:
            from app_config import resolve_app_icon_path
            icon_path = resolve_app_icon_path()
            if icon_path:
                self.setWindowIcon(QIcon(icon_path))
        except Exception:
            pass
        # 無邊框（保留自訂拖曳 + header banner），但不使用透明背景，
        # 避免 frameless + 透明 + 高 DPI 縮放下按鈕「看得到卻按不到」的命中錯位。
        # 注意：setWindowFlags 會重建原生視窗並清掉尺寸約束，故 setFixedSize 必須放在它之後。
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowMinimizeButtonHint | Qt.WindowType.WindowSystemMenuHint)
        self.setFixedSize(self.WIZARD_W, self.WIZARD_H)
        
        # 設置主佈局
        main_dlg_layout = QVBoxLayout(self)
        main_dlg_layout.setContentsMargins(0, 0, 0, 0)
        
        self.main_frame = QFrame()
        self.main_frame.setObjectName("main_wizard_frame")
        main_dlg_layout.addWidget(self.main_frame)
        
        # 動態注入 check_white.png（file:// URL，避免 Program Files 空格路徑導致 Qt 崩潰）
        self.setStyleSheet(get_wizard_style())
        self.has_cuda, self.vram, self.ram = detect_hardware_capability()
        self.recommended_id = get_recommended_model_id(self.has_cuda, self.vram, self.ram)
        self.selected_ids = {self.recommended_id}
        
        self.layout = QVBoxLayout(self.main_frame)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        
        # 1. Header Banner (改為透明容器，以利主背景圖無縫顯示)
        self.header = QFrame()
        self.header.setObjectName("wizard_header")
        self.header.setFixedHeight(56)
        self.header.setStyleSheet("QFrame#wizard_header { background: #111318; border: none; border-bottom: 1px solid #2A2F3A; }")
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(28, 0, 16, 0)
        brand_icon = QLabel()
        try:
            from app_config import resolve_app_icon_path
            icon_path = resolve_app_icon_path()
            if icon_path:
                brand_icon.setPixmap(QIcon(icon_path).pixmap(26, 26))
        except Exception:
            pass
        brand = QLabel("CantoFlow")
        brand.setStyleSheet("color: #FAFAFA; font-size: 15px; font-weight: 650; background: transparent; border: none;")
        self.lbl_step = QLabel("1 / 2")
        self.lbl_step.setObjectName("wizard_step")
        self._btn_minimize = QToolButton()
        self._btn_minimize.setText("—")
        self._btn_minimize.setFixedSize(28, 22)
        self._btn_minimize.setStyleSheet("QToolButton{background:transparent;color:#E4E4E7;border:none;border-radius:6px;font-size:14px;} QToolButton:hover{background:#23262E;}")
        self._btn_minimize.clicked.connect(self.showMinimized)
        header_layout.addWidget(brand_icon)
        header_layout.addWidget(brand)
        header_layout.addStretch(1)
        header_layout.addWidget(self.lbl_step)
        header_layout.addSpacing(10)
        header_layout.addWidget(self._btn_minimize)
        self.layout.addWidget(self.header)

        # 2. Stacked Pages
        self.stack = QStackedWidget()
        self.layout.addWidget(self.stack, 1)
        
        self._init_support_page()
        self._init_model_page()
        
        self._is_downloading = False
        self._last_progress_ts = 0.0
        self._download_watchdog = QTimer(self)
        self._download_watchdog.setInterval(30000)  # 每 30 秒檢查一次是否停滯
        self._download_watchdog.timeout.connect(self._on_download_stalled)
        self._stall_timeout_sec = 90  # 90 秒無「真實進度」才判定逾時

    def sizeHint(self):
        return QSize(self.WIZARD_W, self.WIZARD_H)

    def minimumSizeHint(self):
        return QSize(self.WIZARD_W, self.WIZARD_H)

    def _init_support_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 5, 40, 15) # 減少邊距，釋放空間
        layout.setSpacing(5) # 減少間距
        
        title = QLabel("支持作者")
        title.setObjectName("header_title")
        layout.addWidget(title)
        
        # 建立一個容器來裝描述文字，增加呼吸感
        desc_container = QFrame()
        desc_container.setObjectName("desc_card")
        # 直接 inline 強制白底：放進滾動區後，container 的 transparent 樣式會蓋過
        # wizard QSS 的 #desc_card 規則，必須在自身 inline 指定才能保證白底黑字可讀。
        desc_container.setStyleSheet("QFrame#desc_card { background: #181B22; border: 1px solid #2A2F3A; border-radius: 12px; }")
        desc_layout = QVBoxLayout(desc_container)
        desc_layout.setContentsMargins(16, 10, 16, 10)
        
        purpose_lines = SUPPORT_DESC.strip().splitlines()
        purpose_title = QLabel(purpose_lines[0])
        purpose_title.setStyleSheet("color: #FAFAFA; font-size: 16px; font-weight: 650; background: transparent;")
        purpose_body = QLabel("\n".join(purpose_lines[1:]).strip())
        purpose_body.setWordWrap(True)
        purpose_body.setStyleSheet("color: #D4D4D8; font-size: 13px; background: transparent;")
        desc_layout.addWidget(purpose_title)
        desc_layout.addWidget(purpose_body)
        intro = QHBoxLayout()
        intro.setSpacing(12)
        intro.addWidget(desc_container, 1)
        calligraphy_path = os.path.join(get_runtime_base_dir(), "assets", "cantoflow_calligraphy.png")
        if os.path.exists(calligraphy_path):
            mark = QLabel()
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            mark.setPixmap(QPixmap(calligraphy_path).scaled(96, 132, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            mark.setStyleSheet("background: transparent; border: none;")
            intro.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(intro)

        scroll = QScrollArea()
        scroll.setObjectName("wizard_scroll")
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(300)  # 保證支持方式區域有足夠可視高度
        # 垂直 Ignored：不把內容高度往上傳播成視窗 sizeHint，避免視窗被撐大、按鈕被推出
        scroll.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Ignored)
        
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        scroll_layout = QVBoxLayout(container)
        scroll_layout.setContentsMargins(10, 10, 10, 10)
        scroll_layout.setSpacing(12) # 減少卡片間距，讓排版更緊湊

        for item in SUPPORT_LINKS:
            s_title = item[0]
            s_url = item[1]
            s_qr = item[2] if len(item) > 2 else None
            
            # 處理純 QR 模式 (例如 FPS, USDT)
            if s_url.startswith("qr:"):
                s_qr = s_url
                s_url = None

            info_text = "支持作者，讓粵語 AI 走得更遠"
            if "PayMe" in s_title: info_text = "香港最便捷的支持方式"
            elif "轉數快" in s_title: info_text = "免手續費，支持本地銀行轉帳"
            elif "Buy Me a Coffee" in s_title: info_text = "全球開發者贊助平台"
            elif "GitHub" in s_title: info_text = "追蹤開發進度並支持作者"
            elif "USDT" in s_title: info_text = "加密貨幣贊助（TRC-20）"
            
            tile = SupportTile(s_title, info_text, s_url, s_qr)
            tile.clicked.connect(self._on_support_clicked)
            # 強制設置固定寬度，確保在黑色背景中央顯示
            scroll_layout.addWidget(tile)
        
        scroll.setWidget(container)
        layout.addWidget(scroll, 1)  # 吸收彈性空間，把導航按鈕固定在底部、永遠可見可按
        
        # 導航按鈕
        nav = QVBoxLayout()
        nav.setSpacing(10)
        
        self.btn_next = QPushButton("下一步")
        self.btn_next.setObjectName("btn_primary")
        self.btn_next.clicked.connect(self._go_to_model_page)
        nav.addWidget(self.btn_next)
        
        self.btn_skip = QPushButton("先免費使用")
        self.btn_skip.setObjectName("ghost_button")
        self.btn_skip.clicked.connect(self._skip_support_page)
        nav.addWidget(self.btn_skip)
        
        layout.addLayout(nav)
        self.stack.addWidget(page)

    @_guard
    def _skip_support_page(self, *args):
        self._support_acknowledged = True
        self._go_to_model_page()

    @_guard
    def _validate_support_selection(self, *args):
        """支持是自願的，下一步直接進入模型設定。"""
        self._go_to_model_page()

    def _go_to_model_page(self):
        """延遲切頁，避免在按鈕 handler 內同步切換 stacked widget 造成重入崩潰。"""
        QTimer.singleShot(0, self._switch_to_model_page)

    @_guard
    def _switch_to_model_page(self):
        self.lbl_step.setText("2 / 2")
        self.stack.setCurrentIndex(1)

    def _go_back_to_support_page(self):
        """延遲切頁回上一頁 (支持頁面)"""
        QTimer.singleShot(0, self._switch_to_support_page)

    @_guard
    def _switch_to_support_page(self):
        self.lbl_step.setText("1 / 2")
        self.stack.setCurrentIndex(0)

    def _init_model_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 12, 40, 12)
        layout.setSpacing(10)
        
        title = QLabel("選擇模型")
        title.setObjectName("header_title")
        layout.addWidget(title)
        
        subtitle = QLabel(f"硬體偵測：{'NVIDIA GPU' if self.has_cuda else 'CPU 模式'}  ·  RAM {self.ram:.1f} GB")
        subtitle.setObjectName("header_subtitle")
        layout.addWidget(subtitle)
        
        scroll = QScrollArea()
        scroll.setObjectName("wizard_scroll")
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(280)  # 三個模型卡片應大致可見，不足時可捲動
        # 垂直 Ignored：不把內容高度往上傳播成視窗 sizeHint，避免視窗被撐大、按鈕被推出
        scroll.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Ignored)
        
        container = QWidget()
        self.model_grid = QVBoxLayout(container)
        self.model_grid.setSpacing(8)
        
        self.cards = {}
        all_installed = True
        for mdata in MODEL_DOWNLOAD_CARDS:
            is_downloaded = self._check_model_exists(mdata["id"])
            card = ModelCard(mdata, is_recommended=(mdata["id"] == self.recommended_id))
            card.clicked.connect(self.toggle_selection)
            self.cards[mdata["id"]] = card
            # 強制設置固定寬度與居中，與支持頁面保持一致
            self.model_grid.addWidget(card)

            if is_downloaded:
                card.set_selected(False)
                card.setEnabled(False)
                card.setToolTip("此模型已安裝，無需重複下載")
                badge = QLabel("已安裝")
                badge.setStyleSheet("background:#23262E;color:#E4E4E7;font-size:11px;font-weight:650;border:1px solid #343A46;border-radius:6px;padding:2px 8px;")
                card.layout().addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
            else:
                all_installed = False
        self._all_models_installed = all_installed
        
        scroll.setWidget(container)
        layout.addWidget(scroll, 1)  # 吸收彈性空間，把下方按鈕固定在底部、永遠可見可按
        
        # 自動啟動
        self.cb_autostart = QCheckBox("在電腦啟動時自動運行 CantoFlow")
        self.cb_autostart.setObjectName("autostart_checkbox")
        self.cb_autostart.setChecked(self._check_autostart())
        layout.addWidget(self.cb_autostart)

        # 下載進度
        self.progress_container = QWidget()
        prog_layout = QVBoxLayout(self.progress_container)
        self.progress_label = QLabel("正在下載模型...")
        self.progress_label.setStyleSheet("color: #CBD5E1; font-size: 13px;")
        self.progress_bar = QProgressBar()
        prog_layout.addWidget(self.progress_label)
        prog_layout.addWidget(self.progress_bar)
        self.progress_container.hide()
        layout.addWidget(self.progress_container)
        
        # 動作按鈕：全部已安裝則直接「繼續使用」，否則顯示下載按鈕
        if self._all_models_installed:
            self.btn_start = QPushButton("所有模型已安裝，繼續使用")
            self.btn_start.setObjectName("btn_primary")
            self.btn_start.clicked.connect(self.accept)
        else:
            self.btn_start = QPushButton("確認並開始下載")
            self.btn_start.setObjectName("btn_primary")
            self.btn_start.clicked.connect(self.start_initialization)
        layout.addWidget(self.btn_start)

        exit_layout = QHBoxLayout()
        exit_layout.setSpacing(10)
        
        self.btn_back = QPushButton("返回")
        self.btn_back.setFixedWidth(72)
        self.btn_back.setObjectName("ghost_button")
        self.btn_back.clicked.connect(self._go_back_to_support_page)
        
        self.btn_exit = QPushButton("退出")
        self.btn_exit.setObjectName("ghost_button")
        self.btn_exit.clicked.connect(self.reject)
        
        exit_layout.addWidget(self.btn_back)
        exit_layout.addWidget(self.btn_exit)
        layout.addLayout(exit_layout)
        
        self.stack.addWidget(page)

    @_guard
    def _on_support_clicked(self, name, url, qr_key):
        self._support_acknowledged = True
        if qr_key:
            show_sponsor_dialog(self, name, qr_key, url)
        elif url and url.startswith("http"):
            import webbrowser
            webbrowser.open(url)

    @_guard
    def toggle_selection(self, model_id):
        if self._is_downloading: return
        
        card = self.cards[model_id]
        if model_id in self.selected_ids:
            # 如果已經選中，嘗試取消選中 (但必須至少選一個)
            if len(self.selected_ids) > 1:
                self.selected_ids.remove(model_id)
                card.set_selected(False)
            else:
                # 只有一個選中時不允許取消，提示用戶
                # 或者乾脆不做反應，因為用戶要求 "至少要選一個"
                pass
        else:
            # 如果未選中，則加入選中列表
            self.selected_ids.add(model_id)
            card.set_selected(True)
            
        self.btn_start.setEnabled(len(self.selected_ids) > 0)

    @_guard
    def start_initialization(self, *args):
        if not self.selected_ids: return
        self._is_downloading = True
        self.btn_start.setEnabled(False)
        self.btn_start.setText("準備下載中...")
        self.progress_container.show()
        self.btn_exit.hide()
        self.btn_back.hide()
        
        self.download_queue = list(self.selected_ids)
        self.current_download_idx = 0

        # 下載前先同步檢查連線，連不上就立刻顯示原因（不再空等）
        from download_model import verify_model_download_access
        self.progress_label.setText("正在檢查網路連線…")
        QApplication.processEvents()
        for mid in self.download_queue:
            ok, err = verify_model_download_access(mid)
            if not ok:
                self._fail_download_start(mid, err)
                return

        self._last_progress_ts = time.time()
        self._download_watchdog.start()
        self.process_next_download()

    def _fail_download_start(self, model_id, err):
        self._is_downloading = False
        self._download_watchdog.stop()
        self.btn_start.setEnabled(True)
        self.btn_start.setText("重試下載")
        self.progress_label.setText(f"無法連線：{err}")
        QMessageBox.critical(
            self,
            "無法下載模型",
            f"模型「{model_id}」無法連線 Hugging Face。\n\n{err}\n\n"
            "請檢查：\n"
            "1) 瀏覽器能否開啟 https://huggingface.co\n"
            "2) VPN / 防火牆 / 防毒是否攔截\n"
            "3) 公司代理或 SSL 設定"
        )

    def process_next_download(self):
        if self.current_download_idx >= len(self.download_queue):
            self.show_notification("初始化完成", "歡迎使用 CantoFlow！")
            self.accept()
            return
            
        model_id = self.download_queue[self.current_download_idx]
        self.progress_label.setText(f"正在下載 ({self.current_download_idx+1}/{len(self.download_queue)}): {model_id}")
        
        from download_model import DownloadManager
        self.download_manager = DownloadManager(model_id, get_models_dir(), parent=self)
        self.download_manager.progress.connect(self._on_download_progress)
        self.download_manager.finished.connect(self.on_download_finished)
        self.download_manager.error.connect(self.on_download_error)
        self.download_manager.start()

    def _on_download_progress(self, percent, title, detail):
        self.progress_bar.setValue(max(0, int(percent)))
        parts = [p for p in (title, detail) if p]
        if parts:
            self.progress_label.setText("  ·  ".join(parts))
        if percent > 0:
            self.btn_start.setText(f"下載中 {int(percent)}%...")
        # 心跳「連線中…」只更新文字；只有真實進度才重置逾時計時
        detail_s = str(detail or "")
        if percent > 0 or (detail_s and not detail_s.startswith("連線中…")):
            self._last_progress_ts = time.time()

    def _on_download_stalled(self):
        if not self._is_downloading:
            self._download_watchdog.stop()
            return
        if self._last_progress_ts <= 0:
            return
        if time.time() - self._last_progress_ts < self._stall_timeout_sec:
            return

        # 逾時：停止當前下載並給出可行錯誤指引
        self._is_downloading = False
        self._download_watchdog.stop()
        try:
            if hasattr(self, "download_manager") and self.download_manager is not None:
                self.download_manager.cancel()
        except Exception:
            pass
        self.btn_start.setEnabled(True)
        self.btn_start.setText("重試下載")
        self.progress_label.setText(f"下載逾時：超過 {self._stall_timeout_sec} 秒未收到進度")
        QMessageBox.warning(
            self,
            "下載逾時",
            f"無法連接模型伺服器或下載中斷（{self._stall_timeout_sec} 秒無進度）。\n\n"
            "可能原因：\n"
            "1) 網路不穩定 / VPN\n"
            "2) 公司防火牆或防毒攔截 huggingface.co\n"
            "3) SSL 憑證或代理設定問題\n\n"
            "請檢查網路後按「重試下載」。"
        )

    def on_download_finished(self, success, msg):
        self._download_watchdog.stop()
        if not success:
            self._is_downloading = False
            self.btn_start.setEnabled(True)
            self.btn_start.setText("重試下載")
            self.progress_label.setText(msg or "下載失敗")
            QMessageBox.warning(self, "下載失敗", msg or "下載失敗，請重試。")
            return
            
        # 獲取下載的模型名稱
        model_id = self.download_queue[self.current_download_idx]
        from app_config import MODEL_LABELS
        label = MODEL_LABELS.get(model_id, model_id)
        self.show_notification("下載完成", f"模型 【{label}】 已安裝完畢。")
        
        self.current_download_idx += 1
        self.process_next_download()

    def on_download_error(self, err):
        self._download_watchdog.stop()
        QMessageBox.critical(self, "下載錯誤", f"模型下載失敗：{err}\n請檢查網路連線。")
        self._is_downloading = False
        self.btn_start.setEnabled(True)
        self.btn_start.setText("重試下載")

    def _check_model_exists(self, model_id):
        path = os.path.join(get_models_dir(), model_id)
        # 嚴格檢查是否存在關鍵檔案，確保模型可用性
        has_dir = os.path.isdir(path)
        if not has_dir: return False
        
        has_bin = os.path.exists(os.path.join(path, "model.bin"))
        has_safe = os.path.exists(os.path.join(path, "model.safetensors"))
        has_config = os.path.exists(os.path.join(path, "config.json"))
        
        return (has_bin or has_safe) and has_config

    def show_notification(self, title, message):
        """
        發送系統通知。
        優化：優先使用主程式的托盤圖示，避免在對話框關閉時因銷毀暫時圖示而導致崩潰。
        """
        try:
            from PyQt6.QtWidgets import QApplication
            from PyQt6.QtGui import QIcon
            from app_config import resolve_app_icon_path
            
            app = QApplication.instance()
            tray = None
            
            # 優先搜尋主程式的托盤圖示
            for widget in app.topLevelWidgets():
                if hasattr(widget, 'tray_icon') and widget.tray_icon:
                    tray = widget.tray_icon
                    break
            
            # 如果找不到，嘗試使用父視窗屬性
            if not tray and self.parent() and hasattr(self.parent(), 'tray_icon'):
                tray = self.parent().tray_icon
            
            if tray:
                icon_path = resolve_app_icon_path()
                icon = QIcon(icon_path) if icon_path else QIcon()
                tray.showMessage(title, message, icon, 5000)
            else:
                # 僅在找不到托盤時輸出日誌，不再建立 temp_tray 以防生命週期衝突
                print(f"[System Notification] {title}: {message}")
        except Exception as e:
            print(f"[Notification Error] {e}")

    def _check_autostart(self):
        """檢查 Windows 註冊表是否有開機啟動項"""
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ)
            winreg.QueryValueEx(key, "CantoFlow")
            winreg.CloseKey(key)
            return True
        except:
            return False

    def _set_autostart(self, enabled):
        """設置或移除 Windows 註冊表開機啟動項"""
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
            if enabled:
                exe_path = sys.executable
                # 如果是 python.exe 運行的話，可能需要調整，但對於打包後的 exe 沒問題
                winreg.SetValueEx(key, "CantoFlow", 0, winreg.REG_SZ, f'"{exe_path}"')
            else:
                try: winreg.DeleteValue(key, "CantoFlow")
                except: pass
            winreg.CloseKey(key)
        except Exception as e:
            print(f"設置啟動項失敗：{e}")

    def accept(self):
        try:
            self._set_autostart(self.cb_autostart.isChecked())
        except Exception:
            _crashwrite("SLOT", f"OnboardingWizard.accept/_set_autostart:\n{traceback.format_exc()}")
        super().accept()

    def mousePressEvent(self, event):
        # 使用 OS 原生拖移，完全避免 setGeometry 衝突導致按鈕失效
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                child = self.childAt(event.position().toPoint())
                is_draggable = child is None or child == self.main_frame
                widget = child
                while widget is not None and not is_draggable:
                    if widget == self._btn_minimize:
                        break
                    if widget == self.header:
                        is_draggable = True
                        break
                    widget = widget.parentWidget()
                if is_draggable:
                    handle = self.windowHandle()
                    if handle is not None:
                        handle.startSystemMove()
                    event.accept()
                    return
        except Exception:
            _crashwrite("SLOT", f"OnboardingWizard.mousePressEvent:\n{traceback.format_exc()}")
        super().mousePressEvent(event)
