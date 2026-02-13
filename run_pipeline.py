#!/usr/bin/env python3
"""
GradCafe Pipeline: Scrape + Notify

Runs the scraper, then sends a notification if any new admission results are found
for your target programs. Use this instead of gradcafe_scraper.py when you want
alerts (e.g. in cron).
"""

import argparse
from pathlib import Path

from gradcafe_scraper import run_scrape
from notify import notify

DEFAULT_PROGRAMS_PATH = Path(__file__).parent / "programs.json"
DEFAULT_NOTIFY_CONFIG = Path(__file__).parent / "notify_config.json"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="GradCafe pipeline: scrape + notify on new results. Same modes as gradcafe_scraper: Programs (default) or Query (--no-config)."
    )
    parser.add_argument("--programs", "-c", type=Path, default=DEFAULT_PROGRAMS_PATH)
    parser.add_argument("--no-config", action="store_true")
    parser.add_argument("--query", "-q", default="PhD")
    parser.add_argument("--pages", "-p", type=int, default=1)
    parser.add_argument("--output-dir", "-o", default="data")
    parser.add_argument("--no-save", action="store_true")
    parser.add_argument("--no-notify", action="store_true")
    parser.add_argument("--notify-config", type=Path, default=DEFAULT_NOTIFY_CONFIG)
    args = parser.parse_args()

    _, new_results = run_scrape(args)

    if new_results and not args.no_notify:
        if notify(new_results, config_path=args.notify_config):
            print("Notification sent.")
        else:
            print("Notification not sent (check notify_config.json).")


if __name__ == "__main__":
    main()
