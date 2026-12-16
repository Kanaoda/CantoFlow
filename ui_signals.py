from PyQt6.QtCore import QObject, pyqtSignal

class SignalManager(QObject):
    """用於在執行緒之間發送信號"""
    status_changed = pyqtSignal(str)
    transcription_done = pyqtSignal(str)
    audio_feedback = pyqtSignal(float, float)
    mic_level = pyqtSignal(float)
    start_timer = pyqtSignal()
    stop_timer = pyqtSignal()
    ui_start_recording = pyqtSignal()
    ui_stop_recording = pyqtSignal()
    ui_reset = pyqtSignal()
