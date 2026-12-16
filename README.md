# CantoFlow 粵語流

專為香港人而設的離線廣東話語音輸入。

本程式的目的，是讓你在沒有網絡的情況下，仍可在任何輸入欄用語音輸入，並可用自定義熱詞庫提高常用詞的辨識。講完就出字，語音和文字都留在自己電腦。

介紹與下載：

[https://kanaoda.github.io/CantoFlow/](https://kanaoda.github.io/CantoFlow/)

下載一鍵安裝檔：

[CantoFlow_Setup_v1.0.0.exe](https://github.com/Kanaoda/CantoFlow/releases/download/v1.0.0/CantoFlow_Setup_v1.0.0.exe)

## 為甚麼適合香港人

- 廣東話口語優先，適合日常說話。
- 模型下載完成後，可以完全離線使用。
- 可在 Word、瀏覽器、對話框等任何輸入欄直接輸入。
- 支援自定義熱詞庫，人名、公司名、常用詞都可以自己加入。
- 可選中英夾雜較穩的模型，也保留翻譯模式。
- 免費使用全部核心功能。

## 支持這個項目

CantoFlow 由 Kanaoda 開發，目的是讓香港人在不上傳語音的情況下，仍然用得到高品質的廣東話輸入。

如果你覺得它幫到你，歡迎支持。支持與否都不影響功能。你的支持會用來繼續優化模型和更新。

- PayMe：https://payme.hsbc/kanaoda
- GitHub Sponsors：https://github.com/sponsors/Kanaoda
- Buy Me a Coffee：https://buymeacoffee.com/Kanaoda
- 轉數快 FPS、USDT：安裝後可在「關於與支持」查看

## 安裝環境

- Windows 10 或 Windows 11，64 位元
- 不需要另外安裝 Python
- 建議記憶體 8 GB 或以上
- NVIDIA 顯示卡可選。沒有 CUDA 時會改用 CPU
- 建議預留至少 5 GB 可用空間

空間如下：

- 安裝檔：103.1 MB
- 安裝後主程式：372.5 MB
- 廣東話加強版語音模型：約 3.0 GB
- 通用加強版語音模型：約 3.1 GB
- 通用輕量版語音模型：約 1.5 GB

第一次下載模型需要網絡。下載完成後即可離線使用。

## 安裝

1. 下載 `CantoFlow_Setup_v1.0.0.exe`
2. 執行安裝檔，可自選安裝位置
3. 預設位置是 `C:\Program Files\Kanaoda\CantoFlow`
4. 安裝完成後啟動 CantoFlow
5. 如果本機還沒有模型，程式會引導下載。程式可以免費使用，想支持才支持。

解除安裝時，可以選擇保留已下載的模型。保留的話，下次安裝可直接使用。

## 資料放在哪裡

| 內容 | 位置 |
|---|---|
| 主程式 | 安裝時選擇的資料夾 |
| 設定 | `%APPDATA%\CantoFlow\settings.json` |
| 語音模型 | `%APPDATA%\CantoFlow\models\` |
| 用戶熱詞庫 | 安裝目錄不能寫入時，放在 `%APPDATA%\CantoFlow\hotwords\cantonese_hotwords.txt` |

`%APPDATA%` 一般是 `C:\Users\你的用戶名稱\AppData\Roaming`。

## 兩種介面

### 標準模式

完整主列。可以看到目前模型、錄音提示、設定，以及輸出模式。辨識完成後，句子會留在主列上，方便覆核。

![標準模式](website/assets/ui-standard.png)

![標準模式辨識結果](website/assets/ui-standard-result.png)

### 膠囊模式

縮成小膠囊，只保留錄音、狀態和設定。適合一直開著，需要說話時再按。

![膠囊模式](website/assets/ui-capsule.png)

## 怎樣使用

1. 打開要輸入文字的地方，例如 Word、瀏覽器或對話框。
2. 長按 `Ctrl + ↓` 開始講。
3. 放開按鍵後，程式會辨識並把文字輸入游標位置。
4. 主列上的齒輪可打開設定，用來改模型、麥克風、熱鍵、詞庫和介面。
5. 可切換成小膠囊模式。關閉主視窗後，程式仍可留在系統匣。

轉成書面語或英文時，質素受所選模型影響。不同模型和輸出模式的效果可以差很遠，建議多試幾個組合，再選最啱自己用法的。

## 怎樣更改熱鍵

預設熱鍵是 `Ctrl + ↓`。熱鍵必須是 `Ctrl` 加另一個鍵。

1. 按主列上的齒輪，打開設定。
2. 進入「音訊」。
3. 按「錄音快捷鍵」。
4. 按「開始擷取」。
5. 按住 `Ctrl`，再按你想用的鍵，例如 `Ctrl + Space`。
6. 按確定。
7. 按「儲存並關閉」，保留這次更改。

之後長按新熱鍵即可錄音，放開後開始辨識。

## 怎樣加入自定義熱詞

1. 打開設定，進入「詞庫」。
2. 在「自定義熱詞庫」輸入詞語，按「+」。
3. 點一下已加入的詞，即可移除。
4. 按「儲存並關閉」。

也可直接編輯用戶熱詞庫檔，一行一個詞。以 `#` 開頭的行不會被當成熱詞。

## 更換自己的模型

CantoFlow 使用 faster-whisper / CTranslate2 格式的語音模型，不是任意一個 Hugging Face 資料夾都能直接用。

1. 完全退出 CantoFlow。
2. 打開 `%APPDATA%\CantoFlow\models\`
3. 為模型建立一個資料夾，例如 `my-canto-model`
4. 把模型檔放進這個資料夾。資料夾內至少要有：
   - `config.json`
   - 以及 `model.bin`、`model.safetensors` 或 `pytorch_model.bin` 其中之一
5. 重新啟動 CantoFlow
6. 打開設定 → 辨識，在模型列表選擇新模型，再按「切換模型」

注意：

- 資料夾名稱就是模型名稱。
- 名稱含有 `translator`、`qwen` 或 `llm` 的資料夾不會被當成語音模型。
- 如果要覆蓋內建模型，保持原本資料夾名稱，例如 `cantonese`、`large-v3`、`medium`，並先備份舊檔。
- 也可以把模型放在主程式旁邊的 `models` 資料夾。程式會一併掃描，但日常建議放在 `%APPDATA%\CantoFlow\models\`。

## 已知限制

- 辨識結果仍需自己覆核，不適合不經檢查就用於正式文件。
- 廣東話加強版最啱口語，但轉書面語或英文時，有機會仍輸出廣東話。翻譯質素受模型影響，可以多試不同模型和輸出模式的組合。
- 沒有獨立顯示卡時，辨識會較慢。
- 熱詞開得太多，或強度過高，可能影響正常辨認。

---

# CantoFlow

Offline Cantonese voice typing for people in Hong Kong.

The purpose of this app is to let you dictate into any text field without an internet connection, and to support your own hotword list. After the language model is downloaded, recognition stays on your computer.

CantoFlow is free to use. If it helps you, voluntary support is welcome and does not unlock extra features.

Website:

[https://kanaoda.github.io/CantoFlow/](https://kanaoda.github.io/CantoFlow/)

Download the installer:

[CantoFlow_Setup_v1.0.0.exe](https://github.com/Kanaoda/CantoFlow/releases/download/v1.0.0/CantoFlow_Setup_v1.0.0.exe)

**Size:** installer 103.1 MB. Installed app 372.5 MB. Cantonese voice model about 3.0 GB. Multilingual voice model about 3.1 GB. Lightweight voice model about 1.5 GB.

**Install:** Windows 10/11 64-bit. Run `CantoFlow_Setup_v1.0.0.exe`. Python is not required. Default folder: `C:\Program Files\Kanaoda\CantoFlow`.

**Interface:** standard bar for prompts and recognised text, or a compact capsule.

**Use:** focus a text field, hold `Ctrl + ↓`, speak, then release.

**Translation:** quality depends on the selected model. Try different model and output-mode combinations.

**Change hotkey:** Settings → 音訊 → 錄音快捷鍵 → 開始擷取, then hold `Ctrl` and press one other key. Save before closing.

**Hotwords:** Settings → 詞庫, add words to 自定義熱詞庫.

**Models:** `%APPDATA%\CantoFlow\models\`. A custom faster-whisper model folder needs `config.json` plus `model.bin`, `model.safetensors`, or `pytorch_model.bin`. Restart the app, then select the model in Settings.

**Support:** [PayMe](https://payme.hsbc/kanaoda), [GitHub Sponsors](https://github.com/sponsors/Kanaoda), [Buy Me a Coffee](https://buymeacoffee.com/Kanaoda).

## Build

The official Windows package is produced with:

```text
python encrypt_build.py
"C:\Program Files\Inno Setup 7\ISCC.exe" installer\CantoneseVoiceInput.iss
```

The installer is published as a GitHub Release file. Voice models are downloaded after install and are not packed inside the installer.
