import os
import shutil
import sys
from setuptools import setup
from Cython.Build import cythonize

# Force UTF-8 to prevent CP950 UnicodeEncodeError on Windows terminals
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

def encrypt_and_build():
    print("==================================================")
    print("[1/5] CantoFlow 軍工級 Cython 加密編譯流程啟動...")
    print("==================================================")

    src_dir = os.path.dirname(os.path.abspath(__file__))
    build_enc_dir = os.path.join(src_dir, "build_encrypted")

    modules_to_compile = [
        "app_config.py",
        "app_styles.py",
        "audio_recorder.py",
        "crashlog.py",
        "dialogs.py",
        "download_model.py",
        "keyboard_emulator.py",
        "stt_engine.py",
        "ui_signals.py"
    ]

    # 0. 清理專案根目錄殘留的 .pyd（避免開發時覆蓋 .py，亦確保重新編譯）
    print("\n[0/5] 清理專案根目錄殘留 .pyd ...")
    for mod in modules_to_compile:
        base = mod.replace(".py", "")
        for fname in os.listdir(src_dir):
            if fname.startswith(base) and fname.endswith(".pyd"):
                stale = os.path.join(src_dir, fname)
                try:
                    os.remove(stale)
                    print(f"   已刪除殘留: {fname}")
                except OSError as e:
                    print(f"   [WARN] 無法刪除 {fname}: {e}")

    # 1. 建立並清理加密構建目錄
    if os.path.exists(build_enc_dir):
        print(f"-> 清理舊加密目錄: {build_enc_dir}")
        shutil.rmtree(build_enc_dir)
    os.makedirs(build_enc_dir, exist_ok=True)

    print("\n[2/5] 複製原始碼到加密目錄...")
    for mod in modules_to_compile:
        src = os.path.join(src_dir, mod)
        if not os.path.exists(src):
            print(f"[WARN] 找不到 {mod}，跳過。")
            continue
        shutil.copy2(src, os.path.join(build_enc_dir, mod))
        print(f"   已複製: {mod}")

    # main.py 保留為 .py（PyInstaller 需要 .py 入口）
    shutil.copy2(os.path.join(src_dir, "main.py"), os.path.join(build_enc_dir, "main.py"))
    print("   已複製入口: main.py")

    # 3. 執行 Cython 編譯
    print("\n[3/5] Cython 編譯：Python -> 原生機器碼 .pyd ...")

    original_cwd = os.getcwd()
    os.chdir(build_enc_dir)

    try:
        setup(
            ext_modules=cythonize(modules_to_compile, language_level="3", annotate=False),
            script_args=["build_ext", "--inplace"]
        )
        print("\n[SUCCESS] Cython 機器碼編譯成功！")
    except Exception as e:
        print(f"\n[ERROR] Cython 編譯失敗: {e}")
        os.chdir(original_cwd)
        sys.exit(1)

    # 4. 清除所有 .py 原始碼與 .c 中間碼
    print("\n[4/5] 粉碎原始碼殘留物...")
    for mod in modules_to_compile:
        py_file = mod
        c_file = mod.replace(".py", ".c")
        if os.path.exists(py_file):
            os.remove(py_file)
        if os.path.exists(c_file):
            os.remove(c_file)
    shutil.rmtree("build", ignore_errors=True)
    print("[CLEAN] 完成！build_encrypted/ 內現在只有 main.py + .pyd 機器碼")

    os.chdir(original_cwd)

    # 5. 調用 PyInstaller 打包
    print("\n[5/5] 調用 PyInstaller 打包加密版本...")

    # 清理舊 dist/CantoFlow 和 build 目錄，但保留舊安裝檔
    for d in [os.path.join("dist", "CantoFlow"), "build"]:
        if os.path.exists(d):
            print(f"   清理: {d}")
            shutil.rmtree(d)

    params = [
        os.path.join(build_enc_dir, 'main.py'),  # 使用絕對路徑
        '--name=CantoFlow',
        '--windowed',
        '--noconfirm',
        '--clean',

        # --- 資產打包 ---
        f'--add-data={os.path.join(src_dir, "assets")}{os.pathsep}assets',
        f'--add-data={os.path.join(src_dir, "hotwords")}{os.pathsep}hotwords',
        f'--icon={os.path.join(src_dir, "assets", "app_icon.ico")}',

        # --- 核心依賴收集 ---
        '--collect-all=faster_whisper',
        '--collect-all=huggingface_hub',
        '--collect-all=ctranslate2',
        '--collect-all=opencc',
        '--collect-all=pyautogui',
        '--collect-submodules=pyperclip',

        # --- HuggingFace Hub 與 STT 語音引擎運行必須依賴 ---
        '--collect-all=filelock',
        '--collect-all=tqdm',
        '--collect-all=httpx',
        '--collect-all=httpcore',
        '--collect-all=h11',
        '--collect-all=anyio',
        '--collect-all=idna',
        '--collect-all=sniffio',
        '--collect-all=typing_extensions',
        '--collect-all=fsspec',
        '--collect-all=rich',
        '--collect-all=colorama',
        '--collect-all=click',
        '--collect-all=pygments',
        '--collect-all=requests',
        '--collect-all=urllib3',
        '--collect-all=certifi',
        '--collect-all=charset_normalizer',

        # --- 排除無用重型包，防止 isolated 導入崩潰，加速打包，縮小體積 ---
        '--exclude-module=pandas',
        '--exclude-module=matplotlib',
        '--exclude-module=scipy',
        '--exclude-module=sympy',
        '--exclude-module=sklearn',
        '--exclude-module=networkx',
        '--exclude-module=jinja2',
        '--exclude-module=markupsafe',
        '--exclude-module=contourpy',
        '--exclude-module=kiwisolver',
        '--exclude-module=h5py',
        '--exclude-module=lxml',
        '--exclude-module=sqlalchemy',
        # 執行時不會用到：STT 走 CTranslate2，貼上文字也不做截圖比對。
        '--exclude-module=torch',
        '--exclude-module=transformers',
        '--exclude-module=cv2',
        '--exclude-module=numba',
        '--exclude-module=llvmlite',
        '--exclude-module=pyarrow',
        '--exclude-module=Pythonwin',

        # --- 隱藏導入 ---
        '--hidden-import=download_model',
        '--hidden-import=pyaudio',
        '--hidden-import=wave',
        '--hidden-import=psutil',
        '--hidden-import=keyboard',
        '--hidden-import=win32api',
        '--hidden-import=win32con',
        '--hidden-import=PyQt6.QtCore',
        '--hidden-import=PyQt6.QtGui',
        '--hidden-import=PyQt6.QtWidgets',
        '--hidden-import=filelock',
        '--hidden-import=tqdm',
        '--hidden-import=tqdm.auto',
        '--hidden-import=httpx',
        '--hidden-import=httpcore',
        '--hidden-import=h11',
        '--hidden-import=anyio',
        '--hidden-import=idna',
        '--hidden-import=sniffio',
        '--hidden-import=typing_extensions',
        '--hidden-import=fsspec',
        '--hidden-import=rich',
        '--hidden-import=colorama',
        '--hidden-import=click',
        '--hidden-import=pygments',
        '--hidden-import=requests',
        '--hidden-import=urllib3',
        '--hidden-import=certifi',
        '--hidden-import=charset_normalizer',

        # 告知 PyInstaller 在 build_encrypted 目錄尋找 .pyd 模組
        f'--paths={build_enc_dir}',

        # 關閉 UPX 壓縮（防止 ctranslate2 DLL 在新機器崩潰）
        '--noupx',
    ]

    import PyInstaller.__main__
    PyInstaller.__main__.run(params)

    dist_path = os.path.join(src_dir, 'dist', 'CantoFlow')
    if os.path.exists(dist_path):
        print("\n==================================================")
        print("[SUCCESS] CantoFlow 加密版打包完成！")
        print(f"輸出目錄: {os.path.abspath(dist_path)}")
        print("==================================================")
    else:
        print("\n[ERROR] PyInstaller 打包失敗，請查看以上錯誤日誌。")
        sys.exit(1)

if __name__ == "__main__":
    encrypt_and_build()
