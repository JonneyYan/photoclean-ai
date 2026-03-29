# photoclean-ai

> AI-powered photo & video library cleaner for macOS — runs 100% locally, no uploads, no subscriptions.

**photoclean-ai** automatically scans your macOS Photos library, identifies low-value content, and creates categorised **"To Delete"** albums in Photos.app for your final review. You stay in control — nothing is deleted without your confirmation.

[中文文档 →](README.zh.md)

---

## Features

- **Blur detection** — flags out-of-focus shots using Laplacian variance
- **Duplicate detection** — finds near-identical photos using perceptual hashing (bucketed for O(n) performance)
- **Exposure detection** — catches underexposed / overexposed photos
- **Screenshot detection** — multi-signal detection to minimise false positives on real photos
- **Short video detection** — flags accidental recordings under 3 seconds
- **Local AI analysis** — uses [Ollama](https://ollama.com) + `llava:7b` for content-aware scoring of borderline cases with per-dimension reasoning (People / Subject / Intent / Content)
- **Incremental scanning** — SQLite cache means second runs complete in minutes
- **Category albums** — separate Photos.app albums per reason (Blurry, Duplicates, Exposure, Screenshots, AI Low Score…)
- **HTML report** — visual summary with thumbnails, scores, and AI reasoning
- **Safe by design** — only creates albums; you confirm before deleting

## Requirements

- macOS 13 Ventura or later (Apple Silicon recommended)
- Python 3.10+
- [Ollama](https://ollama.com) (for AI analysis)

## Installation

```bash
# 1. Clone the repo
git clone <repo-url>
cd photoclean-ai

# 2. Run setup (installs Python deps + pulls llava:7b ~4.5 GB)
bash setup.sh
```

## Usage

```bash
# Scan and clean
bash run.sh

# Force full rescan (ignore cache)
bash run.sh --clear-cache

# Re-create category albums from existing cache (no rescan)
bash run.sh --reclassify
```

After the scan, open **Photos.app** and review the **"To Delete - PhotoClean AI"** albums:

| Album | Content |
|-------|---------|
| To Delete - PhotoClean AI-Screenshots | Detected screenshots |
| To Delete - PhotoClean AI-Duplicates | Near-identical photos |
| To Delete - PhotoClean AI-Blurry | Out-of-focus shots |
| To Delete - PhotoClean AI-Exposure | Over/underexposed photos |
| To Delete - PhotoClean AI-Short Videos | Accidental short clips |
| To Delete - PhotoClean AI-AI Low Score | AI-flagged low-value photos |

An **HTML report** (`report.html`) is also generated with thumbnails and detailed reasoning.

## Configuration

Edit `config.yaml` to tune thresholds:

```yaml
blur:
  threshold: 50        # Lower = stricter (more flagged as blurry)

duplicate:
  max_distance: 6      # Higher = more aggressive dedup

exposure:
  dark_threshold: 20
  bright_threshold: 245

video:
  min_duration: 3.0    # Clips shorter than this (seconds) are flagged

ai:
  enabled: true
  model: "llava:7b"
  score_threshold: 0.5 # Items scoring below this are flagged

album_name: "To Delete - PhotoClean AI"
```

## AI Scoring

The AI evaluates each borderline photo on 4 dimensions:

| Dimension | Weight | Question |
|-----------|--------|----------|
| **People** | 35% | Are there people, faces, or pets? |
| **Subject** | 30% | Is there a clear main subject? |
| **Intent** | 20% | Does it look intentionally taken? |
| **Content** | 15% | Is the content memorable or useful? |

Final score = weighted sum. Items below `score_threshold` (default 0.5) are flagged.

## How It Works

```
Photos Library
     │
     ▼
[1] Scan (SQLite / osxphotos fallback)
     │
     ▼
[2] Algorithm Filter  ──────────────── Cache (SQLite)
     │  • Blur (Laplacian variance)          │
     │  • Duplicates (perceptual hash)       │
     │  • Exposure (PIL)                     │
     │  • Screenshots (multi-signal)         │
     │  • Short videos                       │
     ▼
[3] AI Filter (Ollama llava:7b)
     │  • 4-dimension scoring for borderline items
     ▼
[4] Create category albums (AppleScript)
     │
     ▼
[5] You review & delete in Photos.app
```

## Performance (M2 Pro, 16 GB)

| Phase | Items | Time |
|-------|-------|------|
| Algorithm filter (1st run) | 5,000 | ~10 min |
| AI analysis (borderline) | ~500 | ~30–60 min |
| **Total (1st run)** | 5,000 | **~1–1.5 hr** |
| **Subsequent runs** | new items only | **~2–5 min** |

## macOS Compatibility

| macOS | Status |
|-------|--------|
| 15 Sequoia | ✅ Full support |
| 16 Tahoe | ✅ Supported |
| 13–14 | ✅ Full support |

## Privacy

- All processing runs **on your device**
- Photos never leave your Mac
- No account, no API key, no internet required after model download

## Contributing

PRs welcome! Key areas for improvement:

- [ ] Apple Vision Framework integration (faster on-device inference)
- [ ] SwiftUI / Electron GUI
- [ ] RAW format support via `rawpy`
- [ ] Personal preference learning

## License

[MIT](LICENSE)
