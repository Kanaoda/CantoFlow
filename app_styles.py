"""
Cantonese Note Stylesheet Constants
"""
import os


def _checkbox_checked_image_rule(asset_filename="check_white.png", color="#3DDC97"):
    """Build a QSS rule with a path safe for Windows paths containing spaces."""
    try:
        from app_config import get_runtime_base_dir

        path = os.path.join(get_runtime_base_dir(), "assets", asset_filename)
        if os.path.exists(path):
            local_path = os.path.abspath(path).replace("\\", "/")
            return (
                "QCheckBox::indicator:checked {"
                f" border-color: {color}; background: {color};"
                f' image: url("{local_path}"); }}'
            )
    except Exception as e:
        print(f"[Style] checkbox image rule skipped: {e}")
    return (
        "QCheckBox::indicator:checked {"
        f" border-color: {color}; background: {color}; }}"
    )


def get_dialog_style():
    return DIALOG_STYLE + "\n" + _checkbox_checked_image_rule()


def _combo_arrow_rule():
    try:
        from app_config import get_runtime_base_dir

        path = os.path.join(get_runtime_base_dir(), "assets", "combo_chevron.png")
        if os.path.exists(path):
            local_path = os.path.abspath(path).replace("\\", "/")
            return (
                "QComboBox::down-arrow {"
                f' image: url("{local_path}"); width: 10px; height: 10px; }}'
            )
    except Exception as e:
        print(f"[Style] combo arrow skipped: {e}")
    return ""


def get_settings_style():
    return SETTINGS_STYLE + "\n" + _checkbox_checked_image_rule() + "\n" + _combo_arrow_rule()


def get_wizard_style():
    return WIZARD_STYLE + "\n" + _checkbox_checked_image_rule(color="#E4E4E7")

# 對話框通用樣式
DIALOG_STYLE = """
    QDialog { background:#111318; color:#F4F4F5; }
    QToolTip {
        background-color: #1C1F26;
        color: #F4F4F5;
        border: 1px solid #343A46;
        border-radius: 6px;
        padding: 5px;
        font-size: 13px;
    }
    QLabel { color:#F4F4F5; font-size:13px; }
    QCheckBox { color:#F4F4F5; font-size:13px; spacing:8px; }
    QCheckBox::indicator {
        width: 18px;
        height: 18px;
        border: 1px solid #525866;
        border-radius: 4px;
        background: #1A1D24;
    }
    QCheckBox::indicator:hover {
        border-color: #A1A1AA;
        background: #23262E;
    }
    QCheckBox::indicator:checked {
        border-color: #E4E4E7;
        background: #E4E4E7;
    }
    QProgressBar {
        border: 1px solid #343A46;
        border-radius: 6px;
        background: #1A1D24;
        color: #F4F4F5;
        text-align: center;
    }
    QProgressBar::chunk {
        background: #E4E4E7;
        border-radius: 5px;
    }
    QPushButton {
        background:#23262E;
        color:#F4F4F5;
        border:1px solid #343A46;
        border-radius:8px;
        padding:6px 12px;
    }
    QPushButton:hover { background:#2C313B; border-color:#525866; }
    QPushButton:pressed { background:#1A1D24; }
    QPushButton#btn_primary {
        background:#F4F4F5;
        color:#111318;
        border:1px solid #F4F4F5;
        font-weight:650;
        min-height:34px;
    }
    QPushButton#btn_primary:hover { background:#FFFFFF; color:#111318; }
    QLabel#dialog_title {
        color:#FAFAFA;
        font-size:20px;
        font-weight:650;
    }
    QScrollBar:vertical {
        background: transparent;
        width: 8px;
        margin: 2px;
    }
    QScrollBar::handle:vertical {
        background: #3F4654;
        min-height: 28px;
        border-radius: 4px;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        height: 0px;
    }
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
        background: none;
    }
"""

# 設定面板樣式
SETTINGS_STYLE = """
    QDialog {
        background: #111318;
        color: #F4F4F5;
        font-family: "Segoe UI", "Microsoft JhengHei UI";
    }
    QToolTip {
        background-color: #1C1F26;
        color: #F4F4F5;
        border: 1px solid #343A46;
        border-radius: 6px;
        padding: 5px;
        font-size: 13px;
    }
    QScrollArea {
        background: #111318;
        border: none;
    }
    QWidget#scroll_content {
        background: #111318;
    }
    QLabel {
        color: #E4E4E7;
        font-size: 13px;
    }
    QLabel#page_title {
        color: #FAFAFA;
        font-size: 22px;
        font-weight: 650;
        padding-bottom: 2px;
    }
    QLabel#page_subtitle {
        color: #A1A1AA;
        font-size: 12px;
        padding-bottom: 8px;
    }
    QFrame#group_box {
        border: 1px solid #2A2F3A;
        border-radius: 12px;
        background: #181B22;
        margin-top: 2px;
    }
    QLabel#section_title {
        color: #F4F4F5;
        font-weight: 650;
        font-size: 13px;
        margin-top: 8px;
        margin-bottom: 2px;
        padding-left: 2px;
    }
    QCheckBox {
        color: #F4F4F5;
        spacing: 8px;
        font-size: 13px;
    }
    QCheckBox::indicator {
        width: 18px;
        height: 18px;
        border: 1px solid #525866;
        border-radius: 4px;
        background: #111318;
    }
    QCheckBox::indicator:hover {
        border-color: #A1A1AA;
        background: #23262E;
    }
    QCheckBox::indicator:checked {
        border-color: #E4E4E7;
        background: #E4E4E7;
    }
    QComboBox {
        background: #111318;
        color: #F4F4F5;
        border: 1px solid #343A46;
        border-radius: 8px;
        padding: 6px 10px;
        min-height: 28px;
    }
    QComboBox QAbstractItemView {
        background: #181B22;
        color: #F4F4F5;
        selection-background-color: #2C313B;
        selection-color: #FFFFFF;
        border: 1px solid #343A46;
    }
    QLineEdit {
        background: #111318;
        color: #F4F4F5;
        border: 1px solid #343A46;
        border-radius: 8px;
        padding: 6px 10px;
        min-height: 28px;
    }
    QPushButton {
        background: #23262E;
        color: #F4F4F5;
        border: 1px solid #343A46;
        border-radius: 8px;
        padding: 6px 12px;
        min-height: 28px;
        font-weight: 600;
    }
    QPushButton:hover {
        background: #2C313B;
        border: 1px solid #525866;
        color: #FFFFFF;
    }
    QPushButton:pressed {
        background: #1A1D24;
        border: 1px solid #343A46;
    }
    QPushButton[hint="true"] {
        border: 1px solid #525866;
        background: #2C313B;
    }
    QPushButton#btn_primary {
        background: #F4F4F5;
        color: #111318;
        border: 1px solid #F4F4F5;
    }
    QPushButton#btn_primary:hover {
        background: #FFFFFF;
        border: 1px solid #FFFFFF;
        color: #111318;
    }
    QFrame#box_support {
        border: 1px solid #2A2F3A;
        background: #181B22;
        border-radius: 12px;
        padding: 4px;
    }
    QLabel#lbl_support_title {
        color: #F4F4F5;
        font-weight: 650;
        font-size: 13px;
        margin-bottom: 4px;
    }
    QPushButton#btn_support {
        background: #111318;
        color: #F4F4F5;
        border: 1px solid #343A46;
        border-radius: 8px;
        padding: 9px 12px;
        text-align: left;
    }
    QPushButton#btn_support:hover {
        background: #23262E;
        border: 1px solid #525866;
        color: #FFFFFF;
    }
    /* 覆蓋原本的紫色 ID，確保在支持區內不顯現紫色 */
    QFrame#box_support QPushButton#btn_github, 
    QFrame#box_support QPushButton#btn_coffee, 
    QFrame#box_support QPushButton#btn_payme {
        background: #2D2412;
        color: #FFE082;
        border: 1px solid #5A491A;
    }
    QFrame#box_support QPushButton#btn_github:hover, 
    QFrame#box_support QPushButton#btn_coffee:hover, 
    QFrame#box_support QPushButton#btn_payme:hover {
        background: #4A3C1E;
        border: 1px solid #FFBF00;
        color: #FFFFFF;
    }
    QListWidget::item {
        background: #23262E;
        color: #F4F4F5;
        border: 1px solid #343A46;
        border-radius: 8px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: normal;
    }
    QListWidget::item:hover {
        background: #3A2424;
        border: 1px solid #7F1D1D;
        color: #FECACA;
    }

    QSlider::groove:horizontal {
        border: none;
        height: 4px;
        background: #2A2F3A;
        margin: 2px 0;
        border-radius: 2px;
    }
    QSlider::handle:horizontal {
        background: #F4F4F5;
        border: none;
        width: 14px;
        height: 14px;
        margin: -5px 0;
        border-radius: 7px;
    }
    QFrame#settings_nav {
        background: #0E1014;
        border: none;
        border-right: 1px solid #2A2F3A;
    }
    QLabel#settings_brand {
        color: #FAFAFA;
        font-size: 18px;
        font-weight: 650;
        padding: 4px 8px 0px 8px;
    }
    QLabel#settings_caption {
        color: #71717A;
        font-size: 12px;
        padding: 2px 8px 12px 8px;
    }
    QLabel#settings_calligraphy {
        background: transparent;
        border: none;
        padding: 0px;
    }
    QPushButton#settings_nav_btn {
        background: transparent;
        color: #A1A1AA;
        border: none;
        border-radius: 8px;
        padding: 9px 12px;
        text-align: left;
        font-weight: 600;
        min-height: 20px;
    }
    QPushButton#settings_nav_btn:hover {
        background: #1C1F26;
        color: #F4F4F5;
        border: none;
    }
    QPushButton#settings_nav_btn:checked {
        background: #23262E;
        color: #FAFAFA;
        border: none;
    }
    QLabel#empty_hint {
        color: #71717A;
        font-size: 12px;
        padding: 8px 2px;
    }
    QComboBox::drop-down {
        border: none;
        width: 28px;
        background: transparent;
    }
    QScrollBar:vertical {
        background: transparent;
        width: 8px;
        margin: 2px;
    }
    QScrollBar::handle:vertical {
        background: #3F4654;
        min-height: 28px;
        border-radius: 4px;
    }
    QScrollBar::handle:vertical:hover {
        background: #71717A;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        height: 0px;
        border: none;
        background: none;
    }
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
        background: none;
    }
    QScrollBar:horizontal {
        background: transparent;
        height: 8px;
        margin: 2px;
    }
    QScrollBar::handle:horizontal {
        background: #3F4654;
        min-width: 28px;
        border-radius: 4px;
    }
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
        width: 0px;
        border: none;
        background: none;
    }
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
        background: none;
    }
"""

def resolve_ui_bg_theme(theme_id):
    from app_config import UI_BG_THEMES, UI_BG_THEME_DEFAULT
    if theme_id not in UI_BG_THEMES:
        theme_id = UI_BG_THEME_DEFAULT
    return theme_id, UI_BG_THEMES[theme_id]


def get_main_outer_style(theme_id=None):
    _theme_id, theme = resolve_ui_bg_theme(theme_id)
    return MAIN_OUTER_STYLE + f"""
    QWidget#outer {{
        background-color: {theme["bg"]};
        border: 1px solid {theme["border"]};
    }}
    """


def get_mini_capsule_style(theme_id=None):
    _theme_id, theme = resolve_ui_bg_theme(theme_id)
    # 預設樣式含深灰底色，主題必須寫在後面才會蓋過。
    # 狀態外框再放最後，辨識中／成功／失敗仍顯示原本的提示色。
    return MINI_CAPSULE_STYLE + f"""
    QWidget#minimal_capsule {{
        background: {theme["capsule"]};
        border: 1px solid {theme["border"]};
        border-radius: 18px;
    }}
    QWidget#minimal_capsule[status="recording"] {{
        border: 2px solid #FF4B4B;
    }}
    QWidget#minimal_capsule[status="busy"] {{
        border: 2px solid #FBBF24;
    }}
    QWidget#minimal_capsule[status="ok"] {{
        border: 2px solid #3DDC97;
    }}
    QWidget#minimal_capsule[status="fail"] {{
        border: 2px solid #FF6B6B;
    }}
    """


# 主視窗外框樣式
MAIN_OUTER_STYLE = """
    QWidget#outer {
        background-color: rgba(22, 25, 32, 242);
        border-radius: 12px;
        border: 1px solid rgba(120, 140, 170, 60);
    }
    QWidget#title_bar {
        background: rgba(255,255,255,8);
        border-top-left-radius: 12px;
        border-top-right-radius: 12px;
        border-bottom: 1px solid rgba(120, 140, 170, 15);
    }
    QLabel#app_title {
        color: #F4F8FF;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.4px;
    }
    QPushButton#status_pill {
        color: #C9B5FF;
        background: rgba(124, 58, 237, 24);
        border: 1px solid rgba(124, 58, 237, 62);
        border-radius: 9px;
        padding: 1px 7px;
        font-size: 9px;
        font-weight: 600;
    }
    QPushButton#status_pill:hover {
        background: rgba(124, 58, 237, 45);
        border: 1px solid rgba(124, 58, 237, 100);
        color: #FFFFFF;
    }
    QPushButton#status_pill:pressed {
        background: rgba(124, 58, 237, 80);
        padding-top: 2px;
        padding-bottom: 0px;
    }
    QPushButton#trans_pill {
        color: #FFE082;
        background: rgba(255, 191, 0, 24);
        border: 1px solid rgba(255, 191, 0, 62);
        border-radius: 9px;
        padding: 1px 7px;
        font-size: 9px;
        font-weight: 600;
    }
    QPushButton#trans_pill:hover {
        background: rgba(255, 191, 0, 45);
        border: 1px solid rgba(255, 191, 0, 100);
        color: #FFFFFF;
    }
    QPushButton#trans_pill:pressed {
        background: rgba(255, 191, 0, 80);
        padding-top: 2px;
        padding-bottom: 0px;
    }
    QLabel {
        color: #E9EEF8;
        background: transparent;
        font-family: "Microsoft JhengHei", "Segoe UI";
    }
    QPushButton#icon_btn {
        background: transparent;
        border: none;
        color: #B8C2D9;
        font-size: 15px;
    }
    QPushButton#icon_btn:hover { color: #FFFFFF; }
    
    /* 專門針對錄音狀態下的圖標按鈕 (綠圈發光) */
    QPushButton#icon_btn[recording="true"] {
        background: rgba(61, 220, 151, 30);
        border: 1px solid rgba(61, 220, 151, 100);
        border-radius: 13px;
    }
    
    QPushButton#win_min_btn, QPushButton#win_close_btn {
        background: transparent;
        border: none;
        color: #B8C2D9;
    }
    QPushButton#win_min_btn:hover, QPushButton#win_close_btn:hover {
        color: #FFFFFF;
    }
    QPushButton#win_min_btn {
        font-size: 10px;
        padding-bottom: 2px;
    }
    QPushButton#win_close_btn {
        font-size: 14px;
    }
    QPushButton#icon_btn::menu-indicator {
        image: none;
        width: 0px;
    }
    QTextEdit {
        background: transparent;
        border: none;
        color: #F4F8FF;
        font-size: 12px;
        font-weight: 600;
        font-family: "Microsoft JhengHei", "Segoe UI";
    }
    #mic_status {
        font-size: 8px;
        font-weight: bold;
    }
    #status_bar {
        color: rgba(160, 180, 210, 180);
        font-size: 9px;
        font-family: "Microsoft JhengHei", "Segoe UI";
    }
    #divider {
        background: rgba(120, 140, 170, 40);
    }
    #copyright {
        color: rgba(255, 255, 255, 60);
        font-size: 10px;
        font-weight: 400;
        margin-top: 4px;
        background: transparent;
    }
    #oss_note {
        color: rgba(255, 255, 255, 35);
        font-size: 8px;
        margin-top: 0px;
        margin-bottom: 5px;
        background: transparent;
    }
    QSizeGrip {
        background-color: transparent;
        width: 14px;
        height: 14px;
        image: none;
        /* 直接畫兩條明顯但纖細的斜線，這是最穩定的做法 */
        background-image: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0.65 transparent,
            stop:0.66 rgba(255, 255, 255, 60),
            stop:0.68 transparent,
            stop:0.82 transparent,
            stop:0.83 rgba(255, 255, 255, 60),
            stop:0.85 transparent
        );
        margin: 2px;
    }
    QSizeGrip:hover {
        background-color: rgba(255, 255, 255, 12);
        border-radius: 2px;
    }
"""

# 膠囊模式樣式
MINI_CAPSULE_STYLE = """
    QWidget#minimal_capsule {
        background: rgba(28, 30, 38, 235);
        border: 1px solid rgba(255, 255, 255, 0.15);
        border-radius: 18px;
    }
    QWidget#minimal_capsule[status="recording"] {
        border: 2px solid #FF4B4B;
    }
    QWidget#minimal_capsule[status="busy"] {
        border: 2px solid #FBBF24;
    }
    QWidget#minimal_capsule[status="ok"] {
        border: 2px solid #3DDC97;
    }
    QWidget#minimal_capsule[status="fail"] {
        border: 2px solid #FF6B6B;
    }
    QPushButton#btn_mic_mini {
        background: transparent;
        border: none;
        padding: 0;
    }
    QPushButton#btn_mic_mini[recording="true"] {
        background: rgba(61, 220, 151, 30);
        border: 1px solid rgba(61, 220, 151, 100);
        border-radius: 13px;
    }
    QProgressBar#vol_bar_mini {
        background: rgba(255, 255, 255, 15);
        border: none;
        border-radius: 1px;
    }
    QProgressBar#vol_bar_mini::chunk {
        background: #3DDC97;
        border-radius: 1px;
    }
    QPushButton#btn_settings_mini {
        background: transparent;
        border: none;
        color: rgba(255, 255, 255, 120);
        font-size: 14px;
    }
    QPushButton#btn_settings_mini:hover {
        color: #FFFFFF;
    }
    QPushButton#btn_translate_mini {
        background: transparent;
        border: none;
        color: #B8C2D9;
        font-size: 13px;
        font-weight: 700;
        font-family: "Microsoft JhengHei", "Segoe UI";
    }
    QPushButton#btn_translate_mini:hover {
        color: #FFFFFF;
    }

    /* 選單樣式 */
    QMenu {
        background-color: #1A142E;
        border: 1px solid #5B4A7F;
        color: #F2ECFF;
        padding: 4px;
    }
    QMenu::item {
        padding: 6px 24px;
        border-radius: 4px;
        background: transparent;
    }
    QMenu::item:selected {
        background-color: #4B3284;
        color: #FFFFFF;
    }
    QMenu::item:checked {
        color: #7C3AED;
        font-weight: bold;
    }
    QMenu::separator {
        height: 1px;
        background: rgba(120, 140, 170, 40);
        margin: 4px 8px;
    }
"""

# 啟動引導樣式 (WIZARD_STYLE)
WIZARD_STYLE = """
    QDialog {
        background: #111318;
        font-family: "Segoe UI", "Microsoft JhengHei UI";
    }
    QFrame#main_wizard_frame { 
        background: #111318; 
        border-radius: 0px; 
        border: 1px solid #2A2F3A; 
    }
    QToolTip {
        background-color: #0d131f;
        color: #F8FAFC;
        border: 1px solid #1a2233;
        border-radius: 6px;
        padding: 5px;
        font-size: 13px;
    }
    QLabel {
        border: none;
    }
    QLabel#header_title {
        font-size: 24px;
        font-weight: 650;
        color: #FAFAFA;
        background: transparent;
    }
    QLabel#header_subtitle {
        font-size: 13px;
        color: #A1A1AA;
        background: transparent;
    }
    QFrame#card_container {
        background: #181B22;
        border: 1px solid #2A2F3A;
        border-radius: 12px;
    }
    QFrame#model_card {
        background: #181B22;
        border: 1px solid #2A2F3A;
        border-radius: 12px;
        padding: 12px 16px;
        margin: 2px 0;
    }
    QFrame#support_tile {
        background: #181B22;
        border: 1px solid #2A2F3A;
        border-radius: 12px;
        padding: 12px 16px;
        margin: 4px 0;
    }
    QFrame#model_card:hover {
        background: #1C1F26;
        border: 1px solid #525866;
    }
    QFrame#support_tile:hover {
        background: #1C1F26;
        border: 1px solid #525866;
    }
    QFrame#model_card[selected="true"], QFrame#support_tile[selected="true"] {
        border: 1px solid #E4E4E7;
        background: #23262E;
    }
    QFrame#desc_card {
        background: #181B22;
        border: 1px solid #2A2F3A;
        border-radius: 12px;
    }
    QCheckBox {
        color: #F8FAFC;
        font-size: 14px;
        spacing: 10px;
    }
    QCheckBox::indicator {
        width: 18px;
        height: 18px;
        border: 1px solid #525866;
        border-radius: 4px;
        background: #111318;
    }
    QCheckBox::indicator:hover {
        border-color: #A1A1AA;
        background: #23262E;
    }
    QCheckBox::indicator:checked {
        border-color: #E4E4E7;
        background: #E4E4E7;
    }
    QFrame#model_card:disabled {
        background: #16181E;
        opacity: 0.7;
    }
    QLabel#card_title {
        font-size: 16px;
        font-weight: 800;
        color: #FFFFFF;
        background: transparent;
        border: none;
    }
    QLabel#card_desc {
        font-size: 13px;
        color: #E2E8F0;
        background: transparent;
        border: none;
    }
    QLabel#card_tag {
        background: #F4F4F5;
        color: #111318;
        border-radius: 4px;
        padding: 2px 6px;
        font-size: 10px;
        font-weight: 650;
        border: none;
    }
    QPushButton#btn_primary {
        background: #F4F4F5;
        color: #111318;
        border: none;
        border-radius: 10px;
        font-size: 15px;
        font-weight: 650;
        min-height: 44px;
    }
    QPushButton#btn_primary:disabled {
        background: #2A2F3A;
        color: #71717A;
    }
    QPushButton#btn_primary:hover {
        background: #FFFFFF;
        color: #111318;
    }
    QPushButton#ghost_button {
        background: transparent;
        border: 1px solid #343A46;
        border-radius: 8px;
        color: #E4E4E7;
        font-size: 13px;
        font-weight: 600;
        min-height: 36px;
        padding: 6px 12px;
    }
    QPushButton#ghost_button:hover {
        color: #FAFAFA;
        background: #1C1F26;
        border: 1px solid #525866;
    }
    QScrollArea#wizard_scroll {
        background: transparent;
        border: none;
        border-radius: 0px;
    }
    QScrollArea#wizard_scroll > QWidget {
        background: transparent;
    }
    QScrollArea#wizard_scroll > QWidget > QWidget {
        background: transparent;
    }
    QCheckBox#autostart_checkbox {
        color: #F4F4F5;
        background: #181B22;
        border: 1px solid #2A2F3A;
        border-radius: 8px;
        padding: 8px 16px;
        font-weight: 600;
    }
    QCheckBox#autostart_checkbox:hover {
        background: #1C1F26;
        border-color: #525866;
    }
    QProgressBar {
        border: 1px solid #343A46;
        background: #181B22;
        border-radius: 6px;
        text-align: center;
        height: 12px;
        color: #F4F4F5;
        font-size: 10px;
    }
    QProgressBar::chunk {
        background: #E4E4E7;
        border-radius: 5px;
    }
    QScrollBar:vertical {
        background: transparent;
        width: 8px;
        margin: 0px;
    }
    QScrollBar::handle:vertical {
        background: #3F4654;
        min-height: 20px;
        border-radius: 4px;
    }
    QScrollBar::handle:vertical:hover {
        background: #71717A;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        height: 0px;
        border: none;
        background: none;
    }
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
        background: none;
    }
    QLabel#wizard_step {
        color: #A1A1AA;
        font-size: 12px;
        background: transparent;
    }
"""
