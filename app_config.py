import json
import os
import sys


def configure_ssl_certificates():
    """PyInstaller 凍結環境需明確指定 certifi 憑證，否則 Hugging Face 下載會卡住。"""
    ca = None
    if getattr(sys, "frozen", False):
        candidates = []
        if hasattr(sys, "_MEIPASS"):
            candidates.append(os.path.join(sys._MEIPASS, "certifi", "cacert.pem"))
        candidates.append(os.path.join(os.path.dirname(sys.executable), "_internal", "certifi", "cacert.pem"))
        for path in candidates:
            if os.path.isfile(path):
                ca = path
                break
    if not ca:
        try:
            import certifi
            ca = certifi.where()
        except Exception:
            ca = None
    if ca and os.path.isfile(ca):
        os.environ["SSL_CERT_FILE"] = ca
        os.environ["REQUESTS_CA_BUNDLE"] = ca
        return ca
    return None


def get_runtime_base_dir():
    # 支援 PyInstaller 打包後的資產路徑
    if hasattr(sys, '_MEIPASS'):
        return sys._MEIPASS
    if getattr(sys, "frozen", False):
        # 如果是打包後的環境 (PyInstaller)
        # 檢查是否存在 _internal 資料夾
        internal_dir = os.path.join(os.path.dirname(sys.executable), "_internal")
        if os.path.exists(internal_dir):
            return internal_dir
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def get_app_data_dir():
    r"""
    實思路徑隔離：
    - 安裝版 (frozen): 使用系統 %APPDATA%\CantoFlow (穩定路徑)
    - 開發版 (raw source): 使用項目目錄下的 _dev_data (隔離開發路徑)
    """
    if getattr(sys, "frozen", False):
        # 安裝版路徑
        base = os.getenv("APPDATA") or os.path.expanduser("~")
        path = os.path.join(base, "CantoFlow")
    else:
        # 開發版路徑：存放在源碼目錄下的 _dev_data
        # 這樣開發時的模型與設定就不會干擾到已經安裝好的軟體
        base = os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(base, "_dev_data")
        
    os.makedirs(path, exist_ok=True)
    return path


def get_models_dir():
    r"""
    模型目錄邏輯：
    - 安裝版: 僅使用系統 %APPDATA%\CantoFlow\models
    - 開發版: 優先使用 _dev_data\models，如果沒有，則嘗試借用安裝版已下載的模型。
    """
    app_data_path = os.path.join(os.getenv("APPDATA") or os.path.expanduser("~"), "CantoFlow", "models")
    
    if getattr(sys, "frozen", False):
        path = app_data_path
    else:
        # 開發模式
        dev_path = os.path.join(get_app_data_dir(), "models")
        os.makedirs(dev_path, exist_ok=True)
        
        # 如果開發目錄沒模型，但安裝目錄有，我們稍後在 discover_models 裡會同時掃描
        return dev_path
    
    os.makedirs(path, exist_ok=True)
    return path


def get_hotwords_path():
    """回傳用戶詞庫的路徑"""
    # 優先使用 AppData 下的 hotwords 目錄
    user_hotword_dir = os.path.join(get_app_data_dir(), "hotwords")
    if not os.path.exists(user_hotword_dir):
        try:
            os.makedirs(user_hotword_dir, exist_ok=True)
        except:
            pass
            
    # 獲取程式所在目錄下的 hotwords
    if getattr(sys, 'frozen', False):
        base_path = os.path.dirname(sys.executable)
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    
    install_path = os.path.join(base_path, "hotwords")
    
    # 如果安裝目錄不存在或不可寫，則使用 AppData 目錄
    if not os.path.exists(install_path) or not os.access(install_path, os.W_OK):
        path = os.path.join(user_hotword_dir, "cantonese_hotwords.txt")
    else:
        path = os.path.join(install_path, "cantonese_hotwords.txt")

    if not os.path.exists(path):
        # 建立一個空白詞庫
        with open(path, "w", encoding="utf-8") as f:
            f.write("# 在此輸入熱詞，每行一個\n")
    return path


def get_all_possible_model_dirs():
    """回傳所有可能存放模型的路徑 (包含 APPDATA 與 本地目錄)"""
    dirs = [get_models_dir()]
    
    # 獲取目前的執行檔/腳本所在目錄
    if getattr(sys, "frozen", False):
        # 打包環境：檢查 .exe 旁邊的 models 資料夾
        base_dir = os.path.dirname(sys.executable)
        local_path = os.path.join(base_dir, "models")
        if os.path.exists(local_path) and local_path not in dirs:
            dirs.append(local_path)
            
        # 額外檢查 _internal 內的 models (如果有)
        internal_path = os.path.join(base_dir, "_internal", "models")
        if os.path.exists(internal_path) and internal_path not in dirs:
            dirs.append(internal_path)
    else:
        # 開發環境：加入安裝版的路徑作為備選
        stable_path = os.path.join(os.getenv("APPDATA") or os.path.expanduser("~"), "CantoFlow", "models")
        if os.path.exists(stable_path) and stable_path not in dirs:
            dirs.append(stable_path)
            
    return dirs


SETTINGS_FILE = os.path.join(get_app_data_dir(), "settings.json")
ICON_CANDIDATE_PATHS = [
    os.path.join(get_runtime_base_dir(), "assets", "app_icon.ico"),
    os.path.join(get_runtime_base_dir(), "assets", "app_icon.png"),
]
NORMAL_WINDOW_SIZE = (360, 71)
COMPACT_WINDOW_SIZE = (250, 50)

# 主列 / 膠囊底色。全部用深色，確保白字可讀，同時跟常見深灰黑 App 分開。
UI_BG_THEMES = {
    "gray": {
        "label": "深灰",
        "bg": "rgba(22, 25, 32, 242)",
        "capsule": "rgba(28, 30, 38, 235)",
        "border": "rgba(170, 186, 210, 110)",
        "swatch": "#161920",
    },
    "blue": {
        "label": "深藍",
        "bg": "rgba(12, 34, 74, 242)",
        "capsule": "rgba(14, 38, 82, 235)",
        "border": "rgba(120, 176, 255, 140)",
        "swatch": "#0C224A",
    },
    "green": {
        "label": "深綠",
        "bg": "rgba(12, 46, 36, 242)",
        "capsule": "rgba(14, 52, 40, 235)",
        "border": "rgba(110, 214, 168, 140)",
        "swatch": "#0C2E24",
    },
    "purple": {
        "label": "深紫",
        "bg": "rgba(42, 22, 72, 242)",
        "capsule": "rgba(48, 26, 82, 235)",
        "border": "rgba(196, 154, 255, 140)",
        "swatch": "#2A1648",
    },
    "brown": {
        "label": "深啡",
        "bg": "rgba(58, 38, 24, 242)",
        "capsule": "rgba(66, 44, 28, 235)",
        "border": "rgba(214, 176, 128, 140)",
        "swatch": "#3A2618",
    },
    "red": {
        "label": "深紅",
        "bg": "rgba(68, 18, 24, 242)",
        "capsule": "rgba(78, 22, 28, 235)",
        "border": "rgba(255, 140, 140, 140)",
        "swatch": "#441218",
    },
}
UI_BG_THEME_DEFAULT = "gray"

MODEL_LABELS = {
    "cantonese": "廣東話加強版",
    "large-v3": "通用加強版",
    "medium": "通用輕量版",
}

MODEL_TOOLTIPS = {
    "cantonese": "口語廣東話最準。轉譯書面語或英文時可能退回廣東話。",
    "large-v3": "平衡速度與準確度，可以還原中英夾雜語句，翻譯品質穩定。",
    "medium": "速度優先。適用於辨認書面語。辨識準確度一般。",
}

PRIVACY_POLICY_TEXT = """資料處理原則
本產品預設於本機離線執行語音辨識，不會主動將您的語音內容或轉寫文字上傳至伺服器。

在「首次下載模型」模式下，程式僅會連線下載語言模型檔案；下載完成後可離線使用。
除模型下載所需連線外，程式不會主動上傳語音或轉寫內容。"""

TROUBLESHOOTING_TEXT = """排難解疑／使用說明

為什麼辨識未必 100% 準確？
語音輸出受模型、收音環境、口音、語速及背景噪音影響，任何語音模型都可能出現誤字、漏字或語意偏差。

提升準確度建議
1) 儘量在安靜環境錄音，減少背景聲。
2) 麥克風靠近嘴部約 10-20cm。
3) 一句一句講，避免過長句子。
4) 中英夾雜較多時，建議切換「通用加強版」。
5) 純廣東話口語建議使用「廣東話加強版（推薦）」。

常見問題
- 無輸出／只輸出部分句子：提高音量、放慢語速，或改用較穩定模型。
- 英文詞被中文化：切換到通用加強版。
- 有時出現錯字：屬模型限制，建議錄音後快速人工確認。"""

MODEL_LIMITATION_TEXT = """模型限制與免責提示
本工具為輔助輸入用途，辨識結果未必與原句完全一致，請自行覆核後再用於正式文件。

不同模型有不同取捨：
- 廣東話加強版：地道口語極準，但英文及書面語輸出可能退回成廣東話。
- 通用加強版：中英夾雜與英文翻譯最穩定，是跨語言工作首選。
- 通用輕量版：速度極快但細節準確度較低，英文辨識屬中等水平。"""

SUPPORT_DESC = """支持 CantoFlow 研發
感謝大家使用。本程式專為香港人及粵語使用者研發，並採用自由定價模式。

我們開發的目的，是希望用戶可以在完全離線的情況下，依然用到高品質的語音輸入及翻譯功能。這不僅能保障數據私隱，更希望能：
• 為不方便打字的用戶提供另一個輸入選擇。
• 為一般文書用戶大幅提高輸入效率。

本程式的所有核心功能均可免費使用。如果您覺得這項工具有所幫助，歡迎透過以下方式支持作者，您的支持是我們持續更新與優化模型的動力。"""

SUPPORT_NOTE_TEXT = """支持研發（自願）
本產品為免費開源，所有核心功能可免費使用。
是否贊助，全憑自願，不會影響功能使用。"""

SUPPORT_LINKS = [
    ("PayMe", "https://payme.hsbc/kanaoda", "qr:payme"),
    ("轉數快 FPS", "qr:fps"),
    ("GitHub Sponsors", "https://github.com/sponsors/Kanaoda", "qr:github"),
    ("Buy Me a Coffee", "https://buymeacoffee.com/Kanaoda", "qr:bmc"),
    ("USDT (TRC20)", "qr:usdt"),
]

HOTWORD_PACKAGES = [
    {"id": "user", "label": "用戶自定義詞庫", "file": "user.txt", "desc": "您手動編輯的個人常用詞"},
    {"id": "classic", "label": "老香港俗語包", "file": "classic.txt", "desc": "吳昊研究之經典粵語、傳統俚語"},
    {"id": "modern", "label": "現代潮語包", "file": "modern.txt", "desc": "近年流行語、Gen-Z 社交用語"},
    {"id": "politics", "label": "時事與政治包", "file": "politics.txt", "desc": "香港政經、時事評論相關詞彙"},
    {"id": "pro", "label": "新聞與專業包", "file": "pro.txt", "desc": "財經股市、法律、傳媒術語"},
    {"id": "sensitive", "label": "體制與敏感詞包", "file": "sensitive.txt", "desc": "深入辨識敏感话题討論"},
    {"id": "global", "label": "國際與軍事包", "file": "global.txt", "desc": "全球地緣政治、AI 科技、軍備用語"},
]

HOTWORD_INTENSITY_LEVELS = [
    {"value": 1, "label": "輕微", "desc": "僅作參考"},
    {"value": 2, "label": "標準", "desc": "推薦設置"},
    {"value": 3, "label": "強效", "desc": "強力引導 (可能導致誤字)"},
]

HOTWORD_OVERLOAD_WARNING = "⚠️ 提示：啟用過多詞庫或強度過高可能會導致模型過度矯正（Over-correction），導致正常對話出現誤辨，或因超出模型 Prompt 窗口而失效。"

MODEL_DEFAULT_PRIORITY = ["cantonese", "large-v3", "medium"]
HOTKEY_PRESETS = [
    "ctrl+down",
    "ctrl+up",
    "ctrl+left",
    "ctrl+right",
    "ctrl+space",
    "ctrl+z",
    "ctrl+f8",
]

MODEL_DOWNLOAD_CARDS = [
    {
        "id": "cantonese",
        "title": "廣東話加強版 (精準)",
        "size": "~3.0 GB",
        "style": "地道廣東話／抗噪強",
        "punct": "✅ 有標點",
        "best_for": "口語廣東話最準。轉譯書面語或英文時可能退回廣東話。",
    },
    {
        "id": "large-v3",
        "title": "通用加強版 (多語)",
        "size": "~3.1 GB",
        "style": "高準確度／中英夾雜",
        "punct": "✅ 有標點",
        "best_for": "平衡速度與準確度，可以還原中英夾雜語句，翻譯品質穩定。",
    },
    {
        "id": "medium",
        "title": "通用輕量版 (速記)",
        "size": "~1.5 GB",
        "style": "較貼合書面語／極速",
        "punct": "✅ 有標點",
        "best_for": "速度優先。適用於辨認書面語。辨識準確度一般。",
    },
]

LLM_DOWNLOAD_CARDS = []


def discover_models(base_dirs):
    """
    掃描模型資料夾。
    base_dirs: 可以是單一路徑字串，也可以是路徑列表。
    """
    result = []
    # 統一轉為列表處理
    if isinstance(base_dirs, str):
        search_dirs = [base_dirs]
    else:
        search_dirs = base_dirs

    seen_ids = set()
    seen_labels = set()
    
    def is_valid_model_dir(d):
        has_config = os.path.exists(os.path.join(d, "config.json"))
        has_weight = any(os.path.exists(os.path.join(d, f)) for f in ["model.bin", "model.safetensors", "pytorch_model.bin"])
        return has_config and has_weight

    for base_dir in search_dirs:
        if not os.path.isdir(base_dir):
            continue
            
        # 排序：優先處理非 _root 的資料夾
        dirs = sorted(os.listdir(base_dir), key=lambda x: (x.startswith("_"), x))
        
        for name in dirs:
            if name.startswith(".") or (name.startswith("_") and name != "_root"):
                continue
            
            # 如果已經發現了同名模型，則跳過後續目錄（實現優先級）
            if name in seen_ids:
                continue
                
            full = os.path.join(base_dir, name)
            if os.path.isdir(full) and is_valid_model_dir(full):
                if any(k in name.lower() for k in ["translator", "qwen", "llm"]):
                    continue
                    
                label = MODEL_LABELS.get(name, name)
                if label not in seen_labels:
                    result.append({"id": name, "path": full, "label": label})
                    seen_ids.add(name)
                    seen_labels.add(label)

    return result


def load_settings():
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        print(f"讀取 settings.json 失敗: {e}")
    return {}


def save_settings(data):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"寫入 settings.json 失敗: {e}")



def resolve_app_icon_path():
    for path in ICON_CANDIDATE_PATHS:
        if os.path.exists(path):
            return path
    return None


def detect_hardware_capability():
    """
    偵測硬體能力，回傳 (has_cuda, vram_gb, ram_gb)
    """
    import psutil
    ram_gb = psutil.virtual_memory().total / (1024**3)
    
    has_cuda = False
    vram_gb = 0
    
    try:
        import ctranslate2
        # 檢查是否有 CUDA 設備
        if ctranslate2.get_cuda_device_count() > 0:
            has_cuda = True
            # 嘗試獲取 VRAM (Windows 下較難透過 ctranslate2 獲取，可以用 nvidia-smi 輔助或簡單判斷)
            # 這裡簡化處理：如果有 CUDA，我們先假設至少有 4GB
            vram_gb = 4.0 
            try:
                import subprocess
                res = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"], encoding="utf-8")
                vram_gb = float(res.strip()) / 1024.0
            except:
                pass
    except:
        pass
        
    return has_cuda, vram_gb, ram_gb


def get_recommended_model_id(has_cuda, vram_gb, ram_gb):
    """
    根據硬體回傳建議的模型 ID（僅限 MODEL_DOWNLOAD_CARDS 內的項目）
    """
    valid_ids = {card["id"] for card in MODEL_DOWNLOAD_CARDS}
    if has_cuda:
        if vram_gb >= 6.0:
            candidate = "cantonese"
        elif vram_gb >= 3.0:
            candidate = "medium"
        else:
            candidate = "medium"
    else:
        if ram_gb >= 16.0:
            candidate = "cantonese"
        elif ram_gb >= 8.0:
            candidate = "medium"
        else:
            candidate = "medium"

    if candidate in valid_ids:
        return candidate
    return MODEL_DEFAULT_PRIORITY[0]


def get_temp_audio_path():
    """獲取錄音暫存檔的絕對路徑，確保在安裝目錄無權限時也能寫入"""
    app_data = get_app_data_dir()
    if not os.path.exists(app_data):
        try:
            os.makedirs(app_data, exist_ok=True)
        except:
            # 如果連 AppData 都寫唔到（極罕見），先退回當前目錄
            return "temp_recording.wav"

    return os.path.join(app_data, "temp_recording.wav")
