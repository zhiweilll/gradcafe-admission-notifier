#!/usr/bin/env python3
"""
Notification module for GradCafe pipeline.

Sends alerts when new admission results are found. Supports:
- Email (Gmail SMTP): Best for cross-device, works on phone.
- macOS notification: Desktop alert, no config needed.
"""

import json
import os
import smtplib
import subprocess
import sys
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any, Dict, List

DEFAULT_NOTIFY_CONFIG = Path(__file__).parent / "notify_config.json"


def load_notify_config(path: Path = DEFAULT_NOTIFY_CONFIG) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _escape_html(text: str) -> str:
    if not text:
        return ""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def build_email_html(new_results: List[Any], max_show: int = 15) -> str:
    lines = [
        "<h2>GradCafe: New Admission Results</h2>",
        f"<p><strong>{len(new_results)}</strong> new report(s). <strong>Click any link below to open on GradCafe.</strong></p>",
        "<ul>",
    ]
    for r in new_results[:max_show]:
        status = r.domestic_status or "-"
        label = f"{r.school} | {r.program} {r.degree_type} | {r.decision} | {status}"
        lines.append(
            f'<li><a href="{_escape_html(r.result_url)}" style="color:#0066cc;text-decoration:none;">'
            f'{_escape_html(label)}</a></li>'
        )
    lines.append("</ul>")
    if len(new_results) > max_show:
        lines.append(f"<p>... and {len(new_results) - max_show} more.</p>")
    return "\n".join(lines)


def send_email(
    new_results: List[Any],
    recipient: str,
    gmail_user: str,
    gmail_app_password: str,
) -> bool:
    if not new_results:
        return False
    subject = f"GradCafe: {len(new_results)} new admission result(s)"
    html = build_email_html(new_results)
    plain = "\n".join(
        f"{r.school} | {r.program} {r.degree_type} | {r.decision} | {r.result_url}"
        for r in new_results[:15]
    )

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = gmail_user
    msg["To"] = recipient

    msg.attach(MIMEText(plain, "plain"))
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(gmail_user, gmail_app_password)
            server.sendmail(gmail_user, recipient, msg.as_string())
        return True
    except Exception as e:
        print(f"Email send failed: {e}", file=sys.stderr)
        return False


def send_macos_notification(new_results: List[Any], open_url: str = "") -> bool:
    if not new_results:
        return False
    count = len(new_results)
    first = new_results[0]
    title = f"GradCafe: {count} new result(s)"
    body = f"{first.school} | {first.program} | {first.decision}"
    if count > 1:
        body += f" (+{count - 1} more)"
    url = open_url or first.result_url

    try:
        result = subprocess.run(
            ["terminal-notifier", "-title", title, "-message", body, "-open", url],
            capture_output=True,
            timeout=5,
        )
        if result.returncode == 0:
            return True
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    script = f'display notification "{body}" with title "{title}"'
    try:
        subprocess.run(["osascript", "-e", script], check=True, capture_output=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def notify(new_results: List[Any], config_path: Path = DEFAULT_NOTIFY_CONFIG) -> bool:
    if not new_results:
        return False

    cfg = load_notify_config(config_path)
    method = cfg.get("method", "macos")
    recipient = cfg.get("recipient_email", "")
    gmail_user = cfg.get("gmail_user", "")
    gmail_app_password = cfg.get("gmail_app_password", "")

    ok = False
    if method in ("email", "both") and recipient and gmail_user and gmail_app_password:
        if send_email(new_results, recipient, gmail_user, gmail_app_password):
            ok = True
            print("Notification sent via email.")
    elif method in ("email", "both") and (not gmail_app_password or not recipient):
        print("Email notification skipped: set recipient_email, gmail_user, gmail_app_password in notify_config.json.", file=sys.stderr)

    if method in ("macos", "both"):
        first_url = new_results[0].result_url if new_results else ""
        if send_macos_notification(new_results, open_url=first_url):
            ok = True
            print("Notification sent via macOS.")

    return ok
