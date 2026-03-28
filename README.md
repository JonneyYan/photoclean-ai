# photoclean-ai

> AI-powered photo & video library cleaner for macOS — runs 100% locally, no uploads, no subscriptions.

**photoclean-ai** automatically scans your macOS Photos library, identifies low-value content, and creates a **"Pending Delete"** album in Photos.app for your final review. You stay in control — nothing is deleted without your confirmation.

---

## Features

- **Blur detection** — flags out-of-focus shots using Laplacian variance
- **Duplicate detection** — finds near-identical photos using perceptual hashing (bucketed for performance)
- **Exposure detection** — catches underexposed / overexposed photos
- **Screenshot detection** — multi-signal detection to avoid false positives on real photos
- **Short video detection** — flags accidental recordings under 3 seconds
- **Local AI analysis** — uses [Ollama](https://ollama.com) + `llava:7b` for content-aware scoring of borderline cases
- **Incremental scanning** — SQLite cache means second runs complete in minutes, not hours
- **Safe by design** — only creates a Photos.app album; you confirm before deleting

## Requirements

- macOS 13 Ventura or later (M-series Mac recommended)
- Python 3.10+
- [Ollama](https://ollama.com) (for AI analysis)

## Installation

```bash
# 1. Clone the repo
git clone https://github.com/jonneyyan/photoclean-ai.git
cd photoclean-ai

# 2. Run setup (installs Python deps + pulls llava:7b model ~4.5GB)
bash setup.sh
```

## Usage

```bash
# One-click scan & clean
bash run.sh

# Force full rescan (ignore cache)
bash run.sh --clear-cache
```

After the scan, open **Photos.app** → find the album **"待删除 - PhotoClean AI"** → review and delete.

## Configuration

Edit `config.yaml` to tune thresholds:

```yaml
blur:
  threshold: 80        # Lower = stricter (more flagged as blurry)

duplicate:
  max_distance: 6      # Higher = more aggressive dedup

exposure:
  dark_threshold: 30
  bright_threshold: 230

video:
  min_duration: 3.0    # Videos shorter than this (seconds) are flagged

ai:
  enabled: true
  model: "llava:7b"    # Or "moondream" for faster processing
  score_threshold: 0.3 # AI score below this → low value
```

## Performance (M2 Pro, 16GB)

| Phase | Items | Time |
|-------|-------|------|
| Algorithm filter (1st run) | 5,000 | ~10 min |
| AI analysis (borderline) | ~500 | ~30-60 min |
| **Total (1st run)** | 5,000 | **~1-1.5 hr** |
| **Subsequent runs** | new items only | **~2-5 min** |

## How It Works

```
Photos Library
     │
     ▼
[1] Scan (osxphotos / SQLite fallback)
     │
     ▼
[2] Algorithm Filter  ──────────────── Cache (SQLite)
     │  • Blur (OpenCV)                     │
     │  • Duplicates (perceptual hash)      │
     │  • Exposure (PIL)                    │
     │  • Screenshots (multi-signal)        │
     │  • Short videos                      │
     ▼
[3] AI Filter (Ollama llava:7b)
     │  • Content scoring for borderline items
     ▼
[4] Create "待删除" album (AppleScript)
     │
     ▼
[5] You review & delete in Photos.app
```

## macOS Compatibility

| macOS | Status |
|-------|--------|
| 15 Sequoia | ✅ Full support |
| 26 Tahoe | ✅ Supported (AppleScript album ops) |
| 13–14 | ✅ Full support |

> On macOS 26.x, album creation uses AppleScript instead of osxphotos for reliability.

## Privacy

- All processing runs **on your device**
- Photos never leave your Mac
- No account, no API key, no internet required (after model download)

## Contributing

PRs welcome! Key areas for improvement:

- [ ] Apple Vision Framework integration (faster, more accurate than llava:7b)
- [ ] SwiftUI / Electron GUI
- [ ] RAW format support via `rawpy`
- [ ] Personal preference learning

## License

MIT
