import pyautogui
import time
import pyperclip

try:
    import win32api
    import win32con
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False

class KeyboardEmulator:
    def __init__(self):
        pyautogui.PAUSE = 0.01

    def type_text(self, text):
        if not text:
            return

        print(f"正在模擬輸入: {text}")

        time.sleep(0.5)

        try:
            old_clipboard = pyperclip.paste()
        except:
            old_clipboard = ""

        pyperclip.copy(text)
        time.sleep(0.2)

        if HAS_WIN32:
            win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
            win32api.keybd_event(ord('V'), 0, 0, 0)
            win32api.keybd_event(ord('V'), 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
        else:
            pyautogui.hotkey('ctrl', 'v')

if __name__ == "__main__":
    # 測試程式碼
    # time.sleep(3)
    # emulator = KeyboardEmulator()
    # emulator.type_text("你好，廣東話輸入法。")
    pass
