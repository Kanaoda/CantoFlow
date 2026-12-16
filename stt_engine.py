import os
import sys
import wave

import numpy as np
from faster_whisper import WhisperModel
from opencc import OpenCC
from typing import List
import re

class STTEngine:
    def __init__(
        self,
        model_size="base",
        device="cpu",
        compute_type="int8",
        local_model_path=None,
        hotwords_path="cantonese_hotwords.txt",
        decode_profile="balanced",
        model_slot=None,
    ):
        """
        初始化 Whisper 模型。

        model_slot: 用嚟識別模型類型（"cantonese" 表示 Common Voice fine-tuned，
                    需要用短 chunk 及激進 VAD；其他值當作一般 Whisper）。
        """
        model_to_load = local_model_path if local_model_path and os.path.exists(local_model_path) else model_size
        print(f"正在載入模型: {model_to_load}...")

        # [核心修復] compute_type 兜底機制：
        # 不同 CPU/GPU 對 compute_type 支援程度不同 (如 int8 需要 AVX2)。
        # 若首選類型不被支援，自動降級重試，確保跨硬體相容性。
        _ct_fallbacks = {
            "cpu":  [compute_type, "int8_float32", "float32"],
            "cuda": [compute_type, "int8_float16", "float32"],
        }
        _types_to_try = list(dict.fromkeys(_ct_fallbacks.get(device, ["float32"]) + ["float32"]))

        _last_err = None
        self.model = None
        for _ct in _types_to_try:
            try:
                self.model = WhisperModel(
                    model_to_load,
                    device=device,
                    compute_type=_ct,
                    local_files_only=bool(local_model_path),
                    cpu_threads=max(1, (os.cpu_count() or 4) - 1),
                    num_workers=1,
                )
                compute_type = _ct  # 更新為實際成功的類型
                print(f"  [OK] compute_type={_ct} 成功")
                break
            except Exception as _e:
                print(f"  [Skip] compute_type={_ct} 不支援: {_e}")
                _last_err = _e

        if self.model is None:
            raise RuntimeError(
                f"所有 compute_type 均失敗，此裝置可能不相容。最後錯誤: {_last_err}"
            )

        self.device = device
        self.compute_type = compute_type
        self.cc = OpenCC('s2hk')
        # v3.0: 不再載入單一的大熱詞檔，改為動態模組化加載
        self.hotwords = []
        # 如果有舊檔，嘗試兼容載入作為「用戶自定義」的補充（可選）
        if os.path.exists(hotwords_path):
            self.hotwords = self._load_hotwords(hotwords_path)
            
        self.decode_profile = decode_profile
        self.model_slot = model_slot
        # Common Voice fine-tuned 模型訓練資料全部係 5-10 秒短句，
        # 要強制將長音訊切做小段，否則 decoder 會提早放 EOS（只認到頭一句）。
        self.is_short_clip_ft = (model_slot == "cantonese")
        print(f"模型與轉換器載入完成。slot={model_slot}  device={self.device}  short_clip_ft={self.is_short_clip_ft}")

    def _supports_yue(self) -> bool:
        """大致判斷模型是否 large-v3+（有 yue token）。"""
        try:
            tokenizer = self.model.hf_tokenizer
            if tokenizer is not None and hasattr(tokenizer, 'convert_tokens_to_ids'):
                yue_id = tokenizer.convert_tokens_to_ids("<|yue|>")
                return yue_id != tokenizer.unk_token_id
        except Exception:
            pass
        try:
            return "yue" in (self.model.supported_languages or [])
        except Exception:
            return False

    def transcribe(
        self, 
        audio_path, 
        is_preview=False, 
        output_mode="cantonese",
        hotword_settings=None
    ):
        """
        將音訊轉為文字。
        hotword_settings: {"packages": ["classic"], "intensity": 2}
        """
        # 0. 決定語言與任務
        task = "translate" if output_mode == "english" else "transcribe"
        lang = "yue" if self._supports_yue() else "zh"

        # 1. 短引導句即可。長 prompt 會令模型覆述提示，而唔再聽實際錄音。
        if output_mode == "cantonese":
            prompt = "廣東話口語。"
        elif output_mode == "written":
            prompt = "書面語。"
        else:
            prompt = "Translate Cantonese speech to English. Output only English."

        hotwords_content = ""
        if hotword_settings:
            hotwords_content = self._assemble_hotword_prompt(hotword_settings) or ""
            if self.model_slot == "medium" and len(hotwords_content) > 120:
                hotwords_content = hotwords_content[:120]
            elif len(hotwords_content) > 180:
                hotwords_content = hotwords_content[:180]
        final_prompt = prompt

        # 1. 執行 Whisper
        vad_params, chunk_length = self._resolve_decoding_window(is_preview)
        # 恢復 1438OK 的穩定 Beam Size 設定
        # 優化版 (cantonese) 為了速度可以用較小的 beam，但通用版 (medium) 必須維持 beam=5 才能穩定
        beam = 5 if self.model_slot == "medium" else {"fast": 1, "balanced": 3, "accurate": 5}.get(self.decode_profile, 3)
        
        # 恢復 1438OK 的 transcribe 參數分配
        transcribe_kwargs = {
            "task": task,
            "language": lang,
            "beam_size": beam,
            "best_of": beam,
            "initial_prompt": final_prompt,
            "condition_on_previous_text": False if self.is_short_clip_ft else True,
            "vad_filter": True,
            "vad_parameters": vad_params,
            "without_timestamps": True,
        }
        
        # 恢復 1438OK 的自動溫度迴歸 (如果不傳 temperature 參數，faster-whisper 預設就是 [0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
        # 我們只在 cantonese 優化版模型中固定為 0.0 以維持其特定的準確度
        if self.model_slot == "cantonese":
            transcribe_kwargs["temperature"] = [0.0]

        if chunk_length is not None:
            transcribe_kwargs["chunk_length"] = chunk_length

        if hotwords_content:
            transcribe_kwargs["hotwords"] = hotwords_content

        audio = self._prepare_audio(audio_path)
        print(f"[Whisper Call] slot={self.model_slot} task={task} lang={lang} beam={beam} chunk={chunk_length}")

        full_text = self._decode_audio(audio if audio is not None else audio_path, transcribe_kwargs)
        if not full_text and transcribe_kwargs.get("vad_filter"):
            print("  [VAD Fallback] 第一次無結果，改為關閉 VAD 再辨識")
            retry_kwargs = dict(transcribe_kwargs)
            retry_kwargs["vad_filter"] = False
            full_text = self._decode_audio(audio if audio is not None else audio_path, retry_kwargs)
        if not full_text:
            return ""

        # 3. 簡繁轉換與標點清理
        text = self.cc.convert(full_text)
        
        # [核心修復] 處理高密度的標點幻覺 (針對 medium 模型的碎標點)
        if self.model_slot == "medium":
            # 1. 物理移除連續噴發的垃圾標點 (例如 ﹑﹑﹑ 或 ﹖﹖﹖)
            text = re.sub(r'[﹑‧﹖?]{2,}', '', text)
            
            # 2. 強力過濾「碎標點」：處理空格逗號組合
            for punc_pattern in ["， ", ", ", "，", ","]:
                if punc_pattern in text:
                    comma_count = text.count(punc_pattern)
                    # 比例過高則移除
                    if (len(text) < 25 and comma_count >= 2) or (comma_count > len(text) / 4):
                        text = text.replace(punc_pattern, "")

            # 3. 如果清理後只剩標點符號，則判定為噪音幻覺，直接清空
            if text and all(c in '，。！？﹑‧﹖?,. ‧' for c in text.strip()):
                print(f"  [Post-Process] 偵測到純標點幻覺，強制清空")
                text = ""

        # [智能句尾補償]
        text = text.strip()
        if text and not text[-1] in "。！？!?.,":
            text += "。"
        
        # 移除 Whisper 產生的註釋型幻覺 (Noise Cleaning)
        noise_tags = [
            "[no audio]", "(我聽不懂)", "[Music]", "[BLANK_AUDIO]", 
            "(聽不清楚)", "(微弱的聲音)", "[SILENCE]", "[laughter]"
        ]
        for tag in noise_tags:
            text = text.replace(tag, "")
            
        text = self._remove_repeated_phrases(text)

        if not self._has_linguistic_content(text):
            return ""
        
        if self._looks_like_hallucination(text):
            return ""

        # 智能標點
        text = apply_smart_punctuation(text)

        # 習慣用語替換
        text = text.replace("噉", "咁")

        # 移除引號
        quotes = [('「', '」'), ('『', '』'), ('"', '"'), ("'", "'"), ('[', ']')]
        for start_q, end_q in quotes:
            if text.startswith(start_q) and text.endswith(end_q):
                text = text[1:-1].strip()
                break

        # 書面語轉換
        if output_mode == "written":
            text = self._force_written_conversion(text)

        # 4. 最終日誌
        log_tag = "[TRANSLATE]" if output_mode == "english" else "[transcribe]"
        print(f"{log_tag} 原始串接={full_text!r} -> 最終輸出={text!r}")
        
        return text

    def _force_written_conversion(self, text: str) -> str:
        """強制的粵語口語詞替換，作為模型輸出的最後一道防線。"""
        replacements = {
            "係咪": "是否",
            "唔係": "不是",
            "佢哋": "他們",
            "呢度": "這裡",
            "嗰度": "那裡",
            "邊度": "哪裡",
            "唔該": "謝謝",
            "一齊": "一起",
            "聽日": "明天",
            "尋日": "昨天",
            "而家": "現在",
            "噉樣": "這樣",
            "點樣": "怎樣",
        }
        # 擴展黑名單：過濾 Whisper 產生的註釋型幻覺
        blacklist = [
            "謝謝觀看", "大家下次再見", "請訂閱", "字幕組", "轉載請註明",
            "大家再見", "多謝收看", "歡迎收看", "大家分享",
            "[no audio]", "(我聽不懂)", "[Music]", "[BLANK_AUDIO]",
            "(聽不清楚)", "影片", "頻道", "訂閱", "謝謝"
        ]
        for slang, formal in replacements.items():
            text = text.replace(slang, formal)
        
        for phrase in blacklist:
            text = text.replace(phrase, "")
            
        return text

    def _resolve_decoding_window(self, is_preview: bool):
        """
        按 model_slot 返回 (vad_parameters, chunk_length)。

        cantonese FT 模型訓練資料短，要：
          - max_speech_duration_s 強制切段（連續講 >8s 都會被切）
          - min_silence_duration_ms 降低，令更多自然停頓被視為分段位
          - chunk_length 由 30 改 15（縮細每個 decoder window）

        其他（原版 Whisper）保持現有長窗口設定。
        """
        # 如果是 cantonese FT 加強版模型，使用激進的切段策略
        if self.model_slot == "cantonese":
            vad_params = {
                "threshold": 0.28,
                "min_silence_duration_ms": 200 if is_preview else 250,
                "speech_pad_ms": 400,
                "max_speech_duration_s": 8
            }
            return vad_params, 15
        
        # 原版 Whisper (如 medium)：恢復 1438OK 的動態 VAD 設定
        vad_silence = {"fast": 500, "balanced": 700, "accurate": 900}.get(
            self.decode_profile, 700
        )
        vad_params = {
            "threshold": 0.30,
            "min_silence_duration_ms": 300 if is_preview else vad_silence,
            "speech_pad_ms": 500,
        }
        return vad_params, None

    def _prepare_audio(self, audio_path):
        """把錄音轉成 16kHz float32，並做高通與自動增益，減少矇聲同細聲造成的空白結果。"""
        try:
            with wave.open(audio_path, "rb") as wf:
                channels = wf.getnchannels()
                rate = wf.getframerate()
                raw = wf.readframes(wf.getnframes())
            audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            if channels > 1:
                usable = (audio.size // channels) * channels
                audio = audio[:usable].reshape(-1, channels).mean(axis=1)
            if rate != 16000 and audio.size > 1:
                dst_len = max(1, int(round(audio.size * 16000.0 / float(rate))))
                x_old = np.linspace(0.0, 1.0, num=audio.size, endpoint=False)
                x_new = np.linspace(0.0, 1.0, num=dst_len, endpoint=False)
                audio = np.interp(x_new, x_old, audio).astype(np.float32)
            audio = audio / 32768.0
            audio = self._highpass(audio, 16000, 80.0)
            peak = float(np.max(np.abs(audio))) if audio.size else 0.0
            if peak > 1e-4:
                audio = np.clip(audio * (0.90 / peak), -1.0, 1.0)
            rms = float(np.sqrt(np.mean(audio * audio))) if audio.size else 0.0
            print(f"  [Audio] samples={audio.size} peak={peak:.3f} rms={rms:.3f}")
            return audio.astype(np.float32)
        except Exception as e:
            print(f"  [Audio] 前處理失敗，改用原檔: {e}")
            return None

    def _highpass(self, audio, rate, cutoff):
        if audio.size < 16:
            return audio
        spec = np.fft.rfft(audio)
        freqs = np.fft.rfftfreq(audio.size, 1.0 / float(rate))
        spec[freqs < cutoff] *= 0.15
        return np.fft.irfft(spec, n=audio.size).astype(np.float32)

    def _decode_audio(self, audio, transcribe_kwargs):
        try:
            segments, info = self.model.transcribe(audio, **transcribe_kwargs)
        except Exception as e:
            if "vad" in str(e).lower() or "onnx" in str(e).lower():
                print(f"  [VAD Fallback] VAD model error, retrying without VAD: {e}")
                retry_kwargs = dict(transcribe_kwargs)
                retry_kwargs["vad_filter"] = False
                try:
                    segments, info = self.model.transcribe(audio, **retry_kwargs)
                except Exception as e2:
                    print(f"  [Error] Whisper transcribe failed even without VAD: {e2}")
                    return ""
            else:
                print(f"  [Error] Whisper transcribe failed: {e}")
                return ""

        raw_texts = []
        junk = set('，。！？﹑‧﹖?,. ‧「」『』"\'[]（）()')
        for s in segments:
            cleaned = s.text.strip()
            is_junk_only = bool(cleaned) and all(c in junk for c in cleaned)
            if is_junk_only:
                continue
            if s.no_speech_prob < 0.90:
                print(f"  > Segment: {s.text!r} (no_speech={s.no_speech_prob:.2f})")
                raw_texts.append(s.text)
        return "".join(raw_texts).strip()

    def _load_hotwords(self, hotwords_path: str) -> List[str]:
        if not hotwords_path or not os.path.exists(hotwords_path):
            return []
        words = []
        try:
            with open(hotwords_path, "r", encoding="utf-8") as f:
                for line in f:
                    w = line.strip()
                    if w and not w.startswith("#"):
                        words.append(w)
        except Exception:
            return []
        return words

    def reload_hotwords(self, hotwords_path: str = "cantonese_hotwords.txt"):
        """重新載入熱詞庫，無需重啟模型"""
        self.hotwords = self._load_hotwords(hotwords_path)
        print(f"[STTEngine] 熱詞已重新載入，共 {len(self.hotwords)} 個詞彙")

    def _assemble_hotword_prompt(self, settings: dict) -> str:
        """
        根據設置動態從各處讀取啟用的包並組裝成字串。
        """
        active_packages = settings.get("packages", [])
        if not active_packages:
            return ""
            
        from app_config import get_hotwords_path, get_runtime_base_dir
        
        base = get_runtime_base_dir()
        # [核心修正] 修正打包路徑：get_runtime_base_dir() 已經包含 _internal (onedir) 或 _MEIPASS (onefile)
        # 直接在 base 下尋找 hotwords 目錄即可，避免出現 _internal/_internal/hotwords
        official_hotwords_dir = os.path.join(base, "hotwords")
        
        # 備選路徑：如果 base 是執行檔目錄而非 _internal
        if not os.path.exists(official_hotwords_dir):
            parent_dir = os.path.dirname(base)
            official_hotwords_dir = os.path.join(parent_dir, "hotwords")
        
        all_words = []
        package_order = ["user", "classic", "modern", "politics", "pro", "sensitive", "global"]
        
        print(f"[STTEngine] 正在組裝熱詞 Prompt, 啟用包: {active_packages}")
        
        for pkg_id in package_order:
            if pkg_id in active_packages:
                if pkg_id == "user":
                    file_path = get_hotwords_path()
                else:
                    file_path = os.path.join(official_hotwords_dir, f"{pkg_id}.txt")
                
                if os.path.exists(file_path):
                    try:
                        with open(file_path, "r", encoding="utf-8") as f:
                            count = 0
                            for line in f:
                                w = line.strip()
                                if w and not w.startswith("#"):
                                    all_words.append(w)
                                    count += 1
                            print(f"  - 載入 {pkg_id} 包: {count} 個詞")
                    except Exception as e:
                        print(f"讀取詞庫包 {pkg_id} 失敗: {e}")
        
        # [核心修正] 必須使用空格或逗號分隔，否則模型會將其視為一個巨大的未知單詞
        result = " ".join(all_words[:200])
        if result:
            print(f"[STTEngine] 熱詞組裝完成, 長度: {len(result)} 字元")
        return result


    def _remove_repeated_phrases(self, text: str) -> str:
        """
        只處理極端幻覺：整段音訊輸出變成「同一句重覆 N 次」。
        一般重複（強調／口語重講）絕對保留原樣，避免刪用家真實講嘅字。
        """
        if not text:
            return text
        parts = [p.strip() for p in re.split(r"[，,。！？!?；;]", text) if p.strip()]
        if len(parts) < 6:
            return text  # 唔夠長，當正常講嘢，完全唔掂
        # 幻覺 pattern：全段幾乎係同一兩句重複 6 次以上。
        if len(set(parts)) <= 2:
            return parts[0]
        # 其餘情況原文照舊，唔做任何 dedupe。
        return text

    def _has_linguistic_content(self, text: str) -> bool:
        if not text:
            return False
        for ch in text:
            if ch.isalnum() or ("\u4e00" <= ch <= "\u9fff"):
                return True
        return False

    def _looks_like_hallucination(self, text: str) -> bool:
        """只過濾已知的模型廣告幻覺，其餘一律保留（包括英文、粗口、書面語）。"""
        if not text or len(text.strip()) < 1:
            return True
        t = text.strip().lower()
        # 只過濾這些 Whisper 已知會自動生成的廣告字幕幻覺
        bad_patterns = [
            "字幕由 amara", "amara.org", "subtitles by the amara",
        ]
        for pattern in bad_patterns:
            if pattern in t:
                return True
        return False


def clean_unwanted_phrases(text: str) -> str:
    """移除常見模型幻覺廣告句。"""
    if not text:
        return text

    blacklist = [
        "字幕由 Amara.org 社群提供",
        "字幕由 Amara.org 社羣提供",
        "字幕由Amara.org社群提供",
        "字幕由Amara.org社羣提供",
        "Amara.org",
    ]
    cleaned = text
    for phrase in blacklist:
        cleaned = cleaned.replace(phrase, "")
    return cleaned.strip()

def apply_smart_punctuation(text: str) -> str:
    """
    智能標點處理邏輯：
    1. 標點前後有中文 (CJK) -> 使用全形標點。
    2. 標點前後均為英文/數字/空格 -> 使用半形標點。
    """
    if not text:
        return text

    # 定義標點映射
    mapping = {
        ',': '，', '.': '。', '?': '？', '!': '！',
        ':': '：', ';': '；', '(': '（', ')': '）'
    }
    # 反向映射 (全形 -> 半形)
    rev_mapping = {v: k for k, v in mapping.items()}

    def is_cjk(ch):
        if not ch: return False
        # 涵蓋常用中文字、粵語字、日韓字等
        return '\u4e00' <= ch <= '\u9fff' or '\u3400' <= ch <= '\u4dbf'

    def is_en_num_space(ch):
        if not ch: return True # 字串邊界視為非中文環境
        # ASCII 範圍內的字母、數字、空格
        return ch.isascii() and (ch.isalnum() or ch.isspace())

    chars = list(text)
    for i in range(len(chars)):
        char = chars[i]
        # 如果是已知需要處理的標點（無論半形或全形）
        if char in mapping or char in rev_mapping:
            half = char if char in mapping else rev_mapping[char]
            full = mapping[half]

            # 尋找前後非空白的文字環境
            prev_char = None
            for j in range(i - 1, -1, -1):
                if not chars[j].isspace():
                    prev_char = chars[j]
                    break
            
            next_char = None
            for j in range(i + 1, len(chars)):
                if not chars[j].isspace():
                    next_char = chars[j]
                    break

            # 判斷邏輯：只要前後有一邊是中文，就用全形
            if is_cjk(prev_char) or is_cjk(next_char):
                chars[i] = full
            # 只有當兩邊都是英文/數字/邊界時，才用半形
            elif is_en_num_space(prev_char) and is_en_num_space(next_char):
                chars[i] = half

    return "".join(chars)

if __name__ == "__main__":
    # 測試程式碼
    # engine = STTEngine()
    # print(engine.transcribe("test.wav"))
    pass
