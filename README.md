<p align="center">
  <img src="launcher/plan-sequence.png" width="112" alt="Plan-Séquence">
</p>

<h1 align="center">Plan-Séquence</h1>

<p align="center">
  <b>A title. A story. A film.</b><br>
  A local film studio for Windows: a language model writes the story,<br>
  a video model shoots it shot by shot, with continuity between shots, and the studio edits the film.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0b0a09?style=flat-square" alt="Windows">
  <img src="https://img.shields.io/badge/ComfyUI-portable-0b0a09?style=flat-square" alt="ComfyUI">
  <img src="https://img.shields.io/badge/100%25-local-e2a447?style=flat-square" alt="Local">
</p>

---

<p align="center"><img src="docs/images/create.png" alt="New film" width="100%"></p>

## What it does

| | |
|---|---|
| **Story** | You give a title, a genre and a length. The text model writes the synopsis, the film's bible (visual style, characters, places) and a breakdown into 10-second shots. A film can also start from an image you upload: the model looks at it and the first shot opens on it. |
| **Review** | Edit any shot by hand, or have it rewritten with an instruction ("more tension", "a twist"). Shots can be moved, added and deleted. |
| **Shooting** | Each shot is shot with MiniMax-H3 from the **last frame of the previous shot**, so shots follow on without a cut. An opening image can set the film's look first. Sound (ambience, dialogue) is generated with the picture. |
| **Editing** | The shots are joined into one MP4 (H.264 video + AAC audio). |
| **One queue** | Writing, shooting, editing, images and videos all go through the same queue in the server, so two models never fight over the graphics card. You can close the window: a Windows notification tells you when it is done. |
| **Costs** | Tokens written, compute time, energy (graphics card power **measured**, plus an estimate for the rest of the PC) and electricity cost with your peak / off-peak rates, per film, per image and in total. |
| **Home** | All your libraries in rows: the latest film large, then films, videos and images. Anything can be deleted in one click (files go to the Recycle Bin). |
| **Video & Images** | Two more workshops: video only (text or image to video, MiniMax-H3 or LTX-2.5) and images with editing (Qwen-Image 2.1). **Retouch ideas**: the text model looks at an image and suggests edits to take it further. **Panorama**: all your videos and images as a scrolling wall and slideshow. |
| **Private playlists** | Put images, videos and films in playlists encrypted with a password (AES-256-GCM, key derived with PBKDF2, 600 000 rounds). The originals are wiped from the disk. Playlists open from **Réglages** (Settings); there is no button for them in the top bar. **Private mode** shows only the playlist on every page, and whatever you generate goes straight into it, encrypted. It locks itself after 20 minutes idle. Without the password, nobody can get the files back, not even you. |
| **Engine** | Top right: VRAM in use, loaded models (size and precision), the text model, and buttons to load or unload each of them. |
| **Settings** | Edit the writer's system prompt, the shot breakdown format, the instructions added to each shot and to the opening image, the retouch ideas prompt, the text model's temperature, length, context and reasoning, your electricity rates and the model paths. One rule stays fixed: adult, fictional characters only, never real people. |

The interface is in French.

<table>
  <tr>
    <td width="50%"><img src="docs/images/video.png" alt="Video workshop"></td>
    <td width="50%"><img src="docs/images/images.png" alt="Image workshop"></td>
  </tr>
  <tr>
    <td align="center"><sub>Video workshop</sub></td>
    <td align="center"><sub>Image workshop and library</sub></td>
  </tr>
</table>

## A real application

- **Loading screen** while the engine starts, then a native window (WebView2): no browser, no tabs, no pop-ups.
- **Tray icon**: reopen the studio, open the films folder, shut everything down.
- **Closing the window** during a shoot hides it: the work goes on. Closing it when nothing is running shuts everything down and frees the graphics card.
- One model at a time on the graphics card: the studio unloads the video model before writing, and stops the text model before shooting.

## Hardware

Tested on an NVIDIA card with **16 GB of VRAM** and 64 GB of RAM. At 480p a 10-second shot takes about 2 min 30; at 768p, count 6 to 7 minutes. The models below take about **150 GB** of disk space (a little over 100 GB without LTX-2.5).

## Installation

Every command below runs in **PowerShell**. Each step reuses the folder set in step 1, so keep the same PowerShell window open from start to end.

### 1. Choose the install folder

```powershell
$C = "D:\ComfyUI"
New-Item -ItemType Directory -Force $C | Out-Null
```

### 2. Install 7-Zip and Git

ComfyUI portable is a `.7z` archive, and Git is used to download Plan-Séquence.

```powershell
winget install --id 7zip.7zip -e
winget install --id Git.Git -e
```

Close and reopen PowerShell after this step so that `git` is found, then run step 1 again.

### 3. ComfyUI portable (NVIDIA)

```powershell
curl.exe -L -o "$env:TEMP\comfyui.7z" https://github.com/Comfy-Org/ComfyUI/releases/latest/download/ComfyUI_windows_portable_nvidia.7z
& "C:\Program Files\7-Zip\7z.exe" x "$env:TEMP\comfyui.7z" -o"$env:TEMP\comfyui" -y
Move-Item "$env:TEMP\comfyui\ComfyUI_windows_portable\*" $C
Remove-Item -Recurse -Force "$env:TEMP\comfyui.7z", "$env:TEMP\comfyui"
```

Check that it worked: `$C\python_embeded\python.exe` must exist.

```powershell
Test-Path "$C\python_embeded\python.exe"
```

### 4. llama.cpp (llama-server, CUDA build)

This takes the latest release:

```powershell
$rel = Invoke-RestMethod https://api.github.com/repos/ggml-org/llama.cpp/releases/latest
$zip = $rel.assets | Where-Object name -like "llama-*-bin-win-cuda-13*-x64.zip" | Select-Object -First 1
$rt  = $rel.assets | Where-Object name -like "cudart-llama-bin-win-cuda-13*-x64.zip" | Select-Object -First 1
curl.exe -L -o "$env:TEMP\llama.zip" $zip.browser_download_url
curl.exe -L -o "$env:TEMP\cudart.zip" $rt.browser_download_url
Expand-Archive -Force "$env:TEMP\llama.zip" "$C\llama.cpp"
Expand-Archive -Force "$env:TEMP\cudart.zip" "$C\llama.cpp"
Remove-Item "$env:TEMP\llama.zip", "$env:TEMP\cudart.zip"
```

If your NVIDIA driver is older (CUDA 12), replace `cuda-13*` with `cuda-12*` in both lines.

### 5. The Hugging Face download tool

```powershell
& "$C\python_embeded\python.exe" -m pip install -U "huggingface_hub[cli]"
$hf = "$C\python_embeded\Scripts\hf.exe"
function Get-Model($repo, $file, $dest) {
  $tmp = "$C\ComfyUI\models\_download"
  & $hf download $repo $file --local-dir $tmp
  if ($LASTEXITCODE -ne 0) { throw "Download failed: $repo $file" }
  $to = Join-Path "$C\ComfyUI\models" $dest
  New-Item -ItemType Directory -Force (Split-Path $to) | Out-Null
  Move-Item -Force (Join-Path $tmp $file) $to
}
```

`Get-Model` downloads one file and puts it under `ComfyUI\models\` with the name the studio expects. If a download stops, run the same line again: it resumes.

### 6. Video models (MiniMax-H3, Sulphur-3)

```powershell
Get-Model SulphurAI/Sulphur-3 quantized/s3_w4a8.safetensors diffusion_models\minimax\sulphur3_s3_w4a8.safetensors
Get-Model Comfy-Org/MiniMax-H3 text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors text_encoders\minimax\qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors
Get-Model Comfy-Org/MiniMax-H3 vae/minimax_h3_video_vae_int8_convrot.safetensors vae\minimax\minimax_h3_video_vae_int8_convrot.safetensors
Get-Model Comfy-Org/MiniMax-H3 vae/minimax_h3_audio_vae_fp32.safetensors vae\minimax\minimax_h3_audio_vae_fp32.safetensors
Get-Model Comfy-Org/MiniMax-H3 loras/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors loras\minimax\minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors
```

### 7. Image models (Qwen-Image 2.1)

```powershell
Get-Model chatrlabs/Qwen-Image-2.1-Uncensored-Omni-Quantized qwen-image-2.1-step90000-FP8-comfy.safetensors diffusion_models\qwen-image-2.1-uncensored-omni-FP8-comfy.safetensors
Get-Model Comfy-Org/Qwen-Image-2.1 text_encoders/qwen3vl_8b_int8_convrot.safetensors text_encoders\qwen3vl_8b_int8_convrot.safetensors
Get-Model Comfy-Org/Qwen-Image-2.1 vae/qwen_image_2.1_vae_bf16.safetensors vae\qwen_image_2.1_vae_bf16.safetensors
Get-Model chatrlabs/Qwen-Image-2.1-Uncensored-Omni-LoRA-v0.1 chatrlabs-omni-turbo-8step-fp32.safetensors loras\chatrlabs-omni-turbo-8step-fp32.safetensors
```

### 8. LTX-2.5 (optional, second video engine)

```powershell
$ltx = "ChrisColeTech/LTX-2.5-uncensored-v1.1-FP8"
Get-Model $ltx split/diffusion_models/ltx25_uncensored_v1.1-fp8_scaled.safetensors diffusion_models\ltx25\ltx25_uncensored_v1.1-fp8_scaled.safetensors
Get-Model $ltx split/text_encoders/gemma4_12b_ltx25_uncensored-int8.safetensors text_encoders\ltx25\gemma4_12b_ltx25_uncensored-int8.safetensors
Get-Model $ltx split/vae/ltx25_uncensored_video_vae.safetensors vae\ltx25\ltx25_uncensored_video_vae.safetensors
Get-Model $ltx split/vae/ltx25_uncensored_audio_vae.safetensors vae\ltx25\ltx25_uncensored_audio_vae.safetensors
```

### 9. Text model (Qwen4-35B-A3B) and its vision file

The model comes in two parts; llama-server finds the second one by itself. The vision file (`mmproj`) lets the model read images (retouch ideas, films started from an image).

```powershell
$tm = "$C\models\text"
& $hf download AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF --include "Qwen4-35B-A3B-Uncensored-AD-IQ4_XS-*.gguf" "mmproj-Qwen4-35B-A3B-F16.gguf" --local-dir $tm
```

Any other GGUF that `llama-server` supports works too. If you skip the vision file, the studio offers to download it the first time you ask for retouch ideas.

### 10. Plan-Séquence

```powershell
git clone https://github.com/ImperialCrise/PlanSequence.git "$C\PlanSequence-src"
& "$C\PlanSequence-src\install.ps1" -ComfyRoot $C
```

The installer copies the extension to `ComfyUI\custom_nodes\plan_sequence`, installs `pywebview` and `pystray` in ComfyUI's Python, copies the app to `PlanSequence\`, creates `config.json` and puts a **Plan-Séquence** icon on the Desktop.

### 11. Tell the studio where llama-server and the text model are

```powershell
$cfg = "$C\ComfyUI\custom_nodes\plan_sequence\config.json"
$j = Get-Content -Raw $cfg | ConvertFrom-Json
$j.llama_server = (Get-ChildItem -Recurse "$C\llama.cpp" -Filter llama-server.exe | Select-Object -First 1).FullName
$j.llama_model = (Get-ChildItem "$C\models\text" -Filter "*IQ4_XS-00001-of-*.gguf" | Select-Object -First 1).FullName
[IO.File]::WriteAllText($cfg, ($j | ConvertTo-Json))
Get-Content $cfg
```

You can also set them later in the app, under **Réglages** (Settings). The same file holds the electricity settings:

```json
{
  "llama_server": "D:\\ComfyUI\\llama.cpp\\llama-server.exe",
  "llama_model": "D:\\ComfyUI\\models\\text\\Qwen4-35B-A3B-Uncensored-AD-IQ4_XS-00001-of-00002.gguf",
  "price_kwh_hp": 0.20,
  "price_kwh_hc": 0.15,
  "hc_start_hour": 22,
  "hc_end_hour": 6,
  "pc_extra_watts": 90
}
```

`price_kwh_hp` / `price_kwh_hc` are the peak and off-peak prices per kWh, with off-peak hours from `hc_start_hour` to `hc_end_hour`. `pc_extra_watts` is the estimated draw of the rest of the PC (CPU, memory, disks, fans): only the graphics card is measured, through `nvidia-smi`.

### 12. Start it

Double-click **Plan-Séquence** on the Desktop, or:

```powershell
& "$C\python_embeded\pythonw.exe" "$C\PlanSequence\plan_sequence_app.pyw"
```

### Update

```powershell
git -C "$C\PlanSequence-src" pull
& "$C\PlanSequence-src\install.ps1" -ComfyRoot $C
```

Your `config.json`, films, images and private playlists are kept. Quit the app (tray icon, then the quit option) before updating, and start it again afterwards.

> Check each model's license before you use it: some (MiniMax-H3 in particular) exclude countries or uses.

## Layout

```
comfyui_node/plan_sequence/   ComfyUI extension
  story_server.py             text model, projects, last frame, editing
  story_jobs.py               job queue: writing, shooting, editing, images, videos, energy measurement
  story_vault.py              private playlists (encrypted on the client, stored as ciphertext)
  story_vision.py             images read by the text model: retouch ideas, films started from an image
  settings.py                 settings (system prompts, text model, electricity, paths)
  web/                        story.html (Home, Films), video.html, index.html (Images), text.html, settings.html,
                              vault.js (private playlists and private mode), atelier.js (panorama), shared design
launcher/
  plan_sequence_app.pyw       the app: loading screen, native window, tray icon, notifications
install.ps1                   install on a ComfyUI portable
```

## Responsible use

Plan-Séquence relies on uncensored models. It is for adults only. All characters must be adult and fictional: **no real people** without their consent, no illegal content. You are responsible for what you generate and how you use it.
