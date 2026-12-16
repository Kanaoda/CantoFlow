"""
集中式當機 / 例外記錄。

重點：在凍結 (PyInstaller --windowed) 環境下，slot 內未捕捉的 Python 例外會令
PyQt6 直接呼叫 abort()，在 Windows 事件檢視器顯示為 Qt6Core.dll 0xc0000409。
安裝自訂 sys.excepthook 可阻止該 abort 並把 traceback 寫入記錄檔，方便定位。
"""
import os
import sys
import time
import traceback


def _log_dir():
    try:
        from app_config import get_app_data_dir
        d = get_app_data_dir()
    except Exception:
        d = os.path.join(os.getenv("APPDATA") or os.path.expanduser("~"), "CantoFlow")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.path.expanduser("~")
    return d


def log_path():
    return os.path.join(_log_dir(), "crash.log")


def write(tag, message):
    try:
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [{tag}] {message}\n"
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def _excepthook(exc_type, exc_value, exc_tb):
    text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    write("PYEXC", text)
    # 不重新拋出、不結束程式：避免 PyQt6 因 slot 例外而 abort
    try:
        sys.__stderr__ and sys.__stderr__.write(text)
    except Exception:
        pass


def _qt_message_handler(mode, context, message):
    try:
        from PyQt6.QtCore import QtMsgType
        level = {
            QtMsgType.QtDebugMsg: "QT_DEBUG",
            QtMsgType.QtInfoMsg: "QT_INFO",
            QtMsgType.QtWarningMsg: "QT_WARNING",
            QtMsgType.QtCriticalMsg: "QT_CRITICAL",
            QtMsgType.QtFatalMsg: "QT_FATAL",
        }.get(mode, "QT")
    except Exception:
        level = "QT"
    write(level, str(message))


def install():
    """安裝所有記錄鉤子。應在建立 QApplication 之前盡早呼叫。"""
    sys.excepthook = _excepthook

    try:
        import faulthandler
        fault_file = open(os.path.join(_log_dir(), "crash_native.log"), "a", encoding="utf-8")
        faulthandler.enable(file=fault_file, all_threads=True)
    except Exception as e:
        write("INIT", f"faulthandler unavailable: {e}")

    try:
        from PyQt6.QtCore import qInstallMessageHandler
        qInstallMessageHandler(_qt_message_handler)
    except Exception as e:
        write("INIT", f"qInstallMessageHandler unavailable: {e}")

    write("INIT", f"crashlog installed (frozen={getattr(sys, 'frozen', False)})")


def guard(func):
    """裝飾器：包裹 Qt slot，記錄並吞掉例外，避免 PyQt6 abort。"""
    def wrapper(*args, **kwargs):
        try:
            # QPushButton.clicked 會附帶 checked:bool；若原 slot 只收 self，剝掉多餘參數
            if len(args) >= 2 and isinstance(args[-1], bool):
                args = args[:-1]
            return func(*args, **kwargs)
        except Exception:
            write("SLOT", f"{getattr(func, '__name__', func)} raised:\n{traceback.format_exc()}")
            return None
    wrapper.__name__ = getattr(func, "__name__", "guarded")
    return wrapper
