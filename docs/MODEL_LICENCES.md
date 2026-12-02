# Separation models: licences, alternatives and upload terms

Research notes from 2026-12-02. This is not legal advice. Several points rest on maintainer comments or third-party write-ups rather than a formal licence, and they are marked that way.

## 1. What QT Stems uses
The backend offers four Demucs models (`app.py`, the model list); they download into the PyTorch cache (`~/.cache/torch/hub/checkpoints`, six `.th` weight files on the host PC today: one for `htdemucs`, four for `htdemucs_ft`, one for `htdemucs_6s`; `mdx_extra` has not been downloaded yet). The Demucs package is version 4.0.1.

| Model | What it is | Code licence | Weights licence | Training data |
|---|---|---|---|---|
| `htdemucs` (default "4 stems") | Hybrid Transformer Demucs v4 | MIT [1] | **Not clearly licensed** [2][3] | MUSDB18-HQ plus about 800 extra songs from Meta's internal data [2] |
| `htdemucs_ft` ("4 stems HQ") | Fine-tuned `htdemucs`, a bag of four models (four of the six weight files) | MIT [1] | **Not clearly licensed** [2][3] | Same as above |
| `htdemucs_6s` ("6 stems") | Adds guitar and piano | MIT [1] | **Not clearly licensed**; the maintainer suggests CC BY-NC (non-commercial) is likely [2] | Meta internal data only [2] |
| `mdx_extra` | Demucs v3 hybrid, MDX challenge entry | MIT [1] | **Not clearly licensed** [3][5] | MUSDB18 including its test set, plus extra data [5] |

**What the sources say**
- The code is MIT: "Demucs is released under the MIT license" (facebookresearch README) [1]. The Meta repository was archived on 1 January 2025; development continues in the author's fork [2].
- The weights are a separate question. The maintained fork's README says the weights' licence "is not clear", because MUSDB contains data that were only usable for research, and that the 6-source model was trained only on Meta internal data, so CC-NC-BY "likely" applies, as for all FAIR releases [2].
- A discussion on the official Hugging Face model page asks whether the "license: mit" tag on the weights is intentional, recalling the author's earlier statement that weights were "provided for research purpose" [3]. I found no resolution of that question.
- MUSDB18 itself is educational and non-commercial: "should not be used for any commercial purpose without the express permission of the copyright holders"; some tracks are CC BY-NC-SA [4].

**Conclusion.** Running these models privately for yourself and friends, free of charge, is low risk and is how the models are commonly used. **Charging for a service built on these weights is not clearly permitted.** Treat every Demucs weight file as non-commercial until Meta or the author confirms otherwise in writing.

## 2. Alternatives and how commercially safe they are
| Option | Weights / terms | Commercially safe? |
|---|---|---|
| **Spleeter** (Deezer) | Code MIT. Its JOSS paper says the code and pre-trained models are distributed under MIT, but users point out there is no explicit written statement in the repository covering the weights [6][7] | **Probably**: the strongest permissive signal of the free options. Get written confirmation from Deezer before relying on it. Quality is clearly below Demucs v4 |
| **Open-Unmix `umxhq` / `umx`** | Code MIT. The project says its newer UMX-L weights are CC BY-NC-SA 4.0 (non-commercial) [8]. `umxhq` is trained on MUSDB18-HQ, which is non-commercial data [4] | **No** for UMX-L; **unclear** for `umxhq` (same training-data question as Demucs) |
| **Community models** (BS-RoFormer, Mel-RoFormer, MDX-Net used in UVR) | Licences vary, are often missing, and models are usually trained on MUSDB plus scraped data | **No**, unless a specific model has a clear licence and documented training data |
| **Train our own model** | Demucs or Open-Unmix *code* (MIT) trained on audio we have rights to (licensed multitracks or self-recorded) | **Yes**, if the training data is cleared. Expensive: data rights plus GPU time |
| **Commercial APIs** (AudioShake, Music.AI/Moises, LALAL.AI) | Paid, under contract. Third-party reviews put pricing around $0.05 to $0.07 per audio minute for some, custom contracts for AudioShake [9] | **Yes, by contract**: the vendor carries the model-rights question. Check each one's terms on output use and data retention; prices above are unverified |
| **Written permission from Meta** | Ask for a commercial licence to the Demucs weights | **Yes** if granted |

**Recommendation:** keep Demucs for the friends-only setup. Before any paid launch, either (a) license a commercial API, or (b) get Deezer's written confirmation and accept Spleeter's lower quality, or (c) fund our own model on cleared data. Ask Meta in parallel.

## 3. Draft: terms of use and privacy note for the field guide
Short, friendly version, suitable for the field guide while the service is free and invite-only. Have a lawyer review it before charging anyone or opening sign-up.

> **Your songs, your responsibility**
> - Only upload music you have the right to use: your own recordings, or songs you own a copy of for personal practice.
> - Stems are for your own practice. Don't share, sell or post them, or the mixes you download.
> - QT Stems is a free favour between friends, provided as-is: it may be down, slow or lose files, so keep your own copies.
> - I may remove songs or turn off access if the rules are broken or the PC needs the space.
>
> **What happens to your audio**
> - Your files are stored on my PC, in a library only your passcode can open. Other friends can't see them.
> - They're used only to make your stems. They're never shared, sold, or used to train any AI.
> - The PC keeps a log of sign-ins, wrong passcodes, uploads (file name and size) and finished splits, so I can fix problems. The log never contains your passcode or your audio.
> - Delete a song in your Library and its stems go with it. Ask me and I'll delete your whole account and everything in it.
> - Songs and logs stay on that one PC. Backups hold song names and settings, not your audio.

## Sources
1. facebookresearch/demucs README and LICENSE: https://github.com/facebookresearch/demucs
2. adefossez/demucs README (maintained fork; model list, weights licence note): https://github.com/adefossez/demucs and https://raw.githubusercontent.com/adefossez/demucs/main/README.md
3. Hugging Face discussion, "Is the `license: mit` on these weights intentional?": https://huggingface.co/adefossez/HTDemucs/discussions/1
4. MUSDB18 on Zenodo (rights: Other, Non-Commercial): https://zenodo.org/records/1117372 ; sigsep tutorial summary: https://source-separation.github.io/tutorial/data/old.musdb18.html
5. Hybrid Spectrogram and Waveform Source Separation (Défossez 2021), on `mdx_extra` training data: https://arxiv.org/pdf/2111.03600
6. Spleeter issue #898, "license for model weights": https://github.com/deezer/spleeter/issues/898
7. Example of a project tracking the Spleeter weights question: https://github.com/bluepoke/MeaVox/issues/29
8. Open-Unmix project page (UMX-L weights CC BY-NC-SA 4.0): https://sigsep.github.io/open-unmix/
9. Third-party pricing round-up (unverified; check vendor pages): https://www.mattcurrent.org/blog/ai-stem-separation-tools-guide-2026/
