# GradCafe Admission Notifier

Monitor [The GradCafe](https://www.thegradcafe.com/survey/) admission results and get notified when new reports appear.

**This project is for non-profit, educational use only.** It is not affiliated with The GradCafe. Please respect their terms of service.

**macOS only.** Desktop notifications and cron scheduling require macOS.

---

## Requirements (macOS)

| What | How to install |
|------|----------------|
| Python 3 | [python.org](https://www.python.org/downloads/) or `brew install python` |
| `requests`, `beautifulsoup4` | `pip install -r requirements.txt` |
| `terminal-notifier` | `brew install terminal-notifier` — for clickable desktop notifications (opens GradCafe link when clicked). Without it, falls back to basic `osascript` alerts. |
| cron | Built into macOS. For scheduled runs, ensure cron has necessary permissions (System Settings → Privacy & Security → Full Disk Access if needed). |

---

## 1. Install

```bash
git clone https://github.com/YOUR_USERNAME/gradcafe-admission-notifier.git
cd gradcafe-admission-notifier
pip install -r requirements.txt
brew install terminal-notifier   # optional but recommended for clickable notifications
```

---

## 2. How to Run

### Option A: Scrape only (no notifications)

```bash
python gradcafe_scraper.py
```

Scrapes results for your configured schools/programs and writes output to `data/`.

### Option B: Scrape + notify (recommended)

Use program.json
```bash
python run_pipeline.py
```

Does not use `programs.json`; searches by keyword directly.
```bash
python run_pipeline.py --no-config -q "Harvard Computer Science"
```

Sends a notification (macOS alert or email) when new results are found.


### Option C: Run daily via cron

```bash
0 14 * * * cd /path/to/gradcafe-admission-notifier && /usr/bin/python3 run_pipeline.py >> logs/cron.log 2>&1
```

Runs at 2:00 PM every day; output goes to `logs/cron.log`.

---

## 3. What You Can Configure

### 1. Which programs to monitor

Copy the example config and edit:

```bash
cp programs.json.example programs.json
```

Each entry in `programs.json` needs:
- `school`: School name (must match GradCafe exactly)
- `program`: Program name
- `degree`: PhD, MS, etc.
- `season`: e.g. Fall 2026

### 2. Notification method

Copy the example config and edit:

```bash
cp notify_config.json.example notify_config.json
```

In `notify_config.json` you can set:

| Field | Description |
|-------|-------------|
| `method` | `"macos"` desktop only / `"email"` email only / `"both"` both |
| `recipient_email` | Recipient email (e.g. your Gmail, syncs to phone) |
| `gmail_user` | Gmail account used to send |
| `gmail_app_password` | Gmail App Password (16 characters) |

**Gmail App Password**: Generate at [Google Account → Security → 2-Step Verification → App passwords](https://myaccount.google.com/apppasswords), then put it in `gmail_app_password`. No environment variables needed.

### 3. Command-line options

| Option | Short | Description |
|--------|-------|-------------|
| `--programs` | `-c` | Path to programs.json |
| `--no-config` | | Skip programs.json, use keyword search |
| `--query` | `-q` | Search keyword (default: PhD) |
| `--pages` | `-p` | Number of pages to scrape |
| `--no-notify` | | Do not send notifications |
| `--no-save` | | Do not save state |

---

## 4. Output Files

- `data/`: Scraped JSON, CSV, and `last_state.json` (IDs of seen results)
- `logs/`: Log directory; redirect cron output to `logs/cron.log`
