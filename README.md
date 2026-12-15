<p align="center">
  <img src="launcher/plan-sequence.png" width="112" alt="Plan-Séquence">
</p>

<h1 align="center">Plan-Séquence</h1>

<p align="center">
  <b>Un titre. Un récit. Un film.</b><br>
  Un studio de cinéma local pour Windows : un modèle de langage écrit l'histoire,<br>
  un modèle vidéo la tourne plan par plan, en continuité, et le studio monte le film.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0b0a09?style=flat-square" alt="Windows">
  <img src="https://img.shields.io/badge/ComfyUI-portable-0b0a09?style=flat-square" alt="ComfyUI">
  <img src="https://img.shields.io/badge/100%25-local-e2a447?style=flat-square" alt="Local">
</p>

---

<p align="center"><img src="docs/images/create.png" alt="Nouveau film" width="100%"></p>

## Ce que fait Plan-Séquence

| | |
|---|---|
| **Récit** | Tu donnes un titre, un genre et une durée. Le modèle de texte écrit le synopsis, la bible du film (style visuel, personnages, lieux) et un découpage en plans de 10 secondes. |
| **Relecture** | Chaque plan s'édite à la main ou se fait réécrire avec une consigne (« plus de tension », « un twist »). Les plans se déplacent, s'ajoutent et se suppriment. |
| **Tournage** | Chaque plan est tourné avec MiniMax-H3 à partir de la **dernière image du plan précédent** : les plans s'enchaînent sans coupure. Une image d'ouverture peut d'abord fixer le look du film. Le son (ambiance, dialogues) est généré avec l'image. |
| **Montage** | Les plans sont assemblés en un seul MP4 (vidéo H.264 + audio AAC). |
| **Une seule file** | Écriture, tournage, montage, images et vidéos passent tous par la même file d'attente, dans le serveur : jamais deux modèles ne se disputent la carte graphique. Tu peux fermer la fenêtre, une notification Windows prévient quand c'est prêt. Chaque image ou vidéo en attente a sa carte de chargement dans la bibliothèque. |
| **Coûts** | Tokens écrits, temps de calcul, énergie (puissance de la carte graphique **mesurée** + estimation pour le reste du PC) et coût en électricité selon ton tarif heures pleines / heures creuses, par film, par image et au total. |
| **Accueil** | Toutes tes bibliothèques en rangées : le dernier film en grand, puis les films, les vidéos et les images. Chaque élément se supprime d'un clic (les fichiers partent à la Corbeille). |
| **Moteur** | En haut à droite : la VRAM utilisée, les modèles chargés (avec leur taille et leur précision), le modèle de texte, et des boutons pour charger ou décharger chacun d'eux. |
| **Réglages** | Une page pour éditer le prompt système du scénariste, le format du découpage, les consignes ajoutées à chaque plan et à l'image d'ouverture, la température, la longueur, le contexte et la réflexion du modèle de texte, ton tarif d'électricité et les chemins des modèles. Une règle reste fixe : personnages adultes et fictifs, jamais de personnes réelles. |
| **Vidéo & Images** | Deux ateliers en plus : vidéo seule (texte ou image → vidéo, MiniMax-H3 ou LTX-2.5) et images avec retouche (Qwen-Image 2.1), rangées dans une bibliothèque avec le temps de calcul et le coût de chacune. |

<table>
  <tr>
    <td width="50%"><img src="docs/images/video.png" alt="Atelier vidéo"></td>
    <td width="50%"><img src="docs/images/images.png" alt="Atelier images"></td>
  </tr>
  <tr>
    <td align="center"><sub>Atelier vidéo</sub></td>
    <td align="center"><sub>Atelier images et bibliothèque</sub></td>
  </tr>
</table>

## Une vraie application

- **Écran de chargement** pendant le démarrage du moteur, puis une fenêtre native (WebView2) : pas de navigateur, pas d'onglets, pas de pop-ups.
- **Icône dans la zone de notification** : rouvrir le studio, ouvrir le dossier des films, tout éteindre.
- **Fermer la fenêtre** pendant un tournage la cache : le travail continue. La fermer quand rien ne tourne éteint tout et libère la carte graphique.
- Un seul modèle à la fois sur la carte graphique : le studio décharge le modèle vidéo avant d'écrire, et arrête le modèle de texte avant de tourner.

## Matériel

Testé sur une carte NVIDIA de **16 Go de VRAM** avec 64 Go de RAM. En 480p, un plan de 10 secondes prend environ 2 min 30 ; en 768p, comptez plutôt 6 à 7 minutes.

## Installation

### 1. ComfyUI et llama.cpp

- [ComfyUI portable pour Windows](https://github.com/comfyanonymous/ComfyUI/releases) (version récente, avec le support natif de MiniMax-H3)
- [llama.cpp](https://github.com/ggml-org/llama.cpp/releases) (build CUDA de `llama-server.exe`)

### 2. Modèles

Dossiers relatifs à `ComfyUI\models\`.

| Rôle | Fichier | Dossier |
|---|---|---|
| Vidéo | `sulphur3_s3_w4a8.safetensors` ([Sulphur-3](https://huggingface.co/SulphurAI/Sulphur-3)) | `diffusion_models\minimax\` |
| Encodeur de texte vidéo | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `text_encoders\minimax\` |
| VAE vidéo | `minimax_h3_video_vae_int8_convrot.safetensors` ([Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3)) | `vae\minimax\` |
| VAE audio | `minimax_h3_audio_vae_fp32.safetensors` | `vae\minimax\` |
| LoRA 8 étapes | `minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors` | `loras\minimax\` |
| Image | `qwen-image-2.1-uncensored-omni-FP8-comfy.safetensors` | `diffusion_models\` |
| Encodeur image | `qwen3vl_8b_int8_convrot.safetensors` | `text_encoders\` |
| VAE image | `qwen_image_2.1_vae_bf16.safetensors` | `vae\` |
| LoRA image | `chatrlabs-omni-turbo-8step-fp32.safetensors` | `loras\` |
| Vidéo (optionnel) | LTX-2.5 FP8 | `diffusion_models\ltx25\` |

Modèle de texte : un GGUF compatible `llama-server`, par exemple *Qwen4-35B-A3B* en IQ4_XS, placé où tu veux.

> Vérifie la licence de chaque modèle avant de l'utiliser : certaines (MiniMax-H3 notamment) excluent des pays ou des usages.

### 3. Plan-Séquence

```powershell
git clone https://github.com/ImperialCrise/PlanSequence.git
cd PlanSequence
.\install.ps1 -ComfyRoot "D:\ComfyUI_windows_portable"
```

L'installateur copie l'extension dans `ComfyUI\custom_nodes\plan_sequence`, installe `pywebview` et `pystray` dans le Python de ComfyUI, copie l'application dans `PlanSequence\` et crée l'icône **Plan-Séquence** sur le Bureau.

Indique ensuite les chemins de `llama-server.exe` et du modèle de texte dans **Réglages** (ou directement dans `ComfyUI\custom_nodes\plan_sequence\config.json`) :

```json
{
  "llama_server": "C:\\llama.cpp\\llama-server.exe",
  "llama_model": "C:\\models\\Qwen4-35B-A3B-Uncensored-AD-IQ4_XS-00001-of-00002.gguf",
  "price_kwh_hp": 0.20,
  "price_kwh_hc": 0.15,
  "hc_start_hour": 22,
  "hc_end_hour": 6,
  "pc_extra_watts": 90
}
```

`pc_extra_watts` est la consommation estimée du reste du PC (processeur, mémoire, disques, ventilateurs) : seule la carte graphique est mesurée, via `nvidia-smi`.

## Structure

```
comfyui_node/plan_sequence/   extension ComfyUI
  story_server.py             modèle de texte, projets, dernière image, montage
  story_jobs.py               file de tâches : écriture, tournage, montage, images, vidéos, mesure d'énergie
  settings.py                 réglages (prompts système, modèle de texte, électricité, chemins)
  web/                        story.html (Accueil, Films), video.html, index.html (Images), settings.html, design commun
launcher/
  plan_sequence_app.pyw       application : chargement, fenêtre native, icône, notifications
install.ps1                   installation sur un ComfyUI portable
```

## Usage responsable

Plan-Séquence s'appuie sur des modèles non censurés. Il est réservé aux adultes. Tous les personnages doivent être des adultes et fictifs : **pas de personnes réelles** sans leur consentement, pas de contenu illégal. Tu es responsable de ce que tu génères et de l'usage que tu en fais.
