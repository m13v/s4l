#!/usr/bin/env python3
"""Relay founder replies from the operator's Gmail Sent folder to their chat threads."""

import argparse
import base64
import os
import re
import time
from pathlib import Path
from email.utils import parseaddr
import subprocess
import sys
from email import message_from_bytes
from email.policy import default as email_default_policy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from http_api import api_get

sys.path.insert(0, os.path.expanduser("~/gmail-api"))
from gmail_dwd_client import gmail_for

MAILBOXES = ("i@m13v.com", "matt@mediar.ai")
STATE_DIR = Path.home() / ".local" / "state" / "s4l-web-chat"
WEB_CHAT_ID_RE = re.compile(r"\[WEB-CHAT\s*#(\d+)\]", re.IGNORECASE)
RE_PREFIX_RE = re.compile(r"^\s*re\s*:", re.IGNORECASE)
GMAIL_QUERY = 'in:sent subject:"WEB-CHAT"'

QUOTE_MARKER_RES = [
    re.compile(r"^On .{5,200}\s+wrote:\s*$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^-{2,}\s*Original Message\s*-{2,}\s*$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^From:\s.+<.+>\s*$", re.MULTILINE),
]

SEND_REPLY = os.path.expanduser("~/social-autoposter/scripts/send_web_chat_reply.py")


def list_candidates(service, after, before):
    token = None
    while True:
        page = service.users().messages().list(
            userId="me", q=f"{GMAIL_QUERY} after:{after} before:{before}",
            labelIds=["SENT"], maxResults=100, pageToken=token,
        ).execute()
        yield from page.get("messages", [])
        token = page.get("nextPageToken")
        if not token:
            break


def fetch(service, message_id, address):
    msg = service.users().messages().get(userId="me", id=message_id, format="raw").execute()
    if "SENT" not in msg.get("labelIds", []):
        return None
    raw = base64.urlsafe_b64decode(msg["raw"])
    email_msg = message_from_bytes(raw, policy=email_default_policy)
    if parseaddr(str(email_msg.get("From", "")))[1].lower() != address:
        return None
    return email_msg


def pick_plain_body(email_msg):
    if email_msg.is_multipart():
        text_part = None
        for part in email_msg.walk():
            if part.get_content_type() == "text/plain":
                text_part = part
                break
        if text_part is None:
            for part in email_msg.walk():
                if part.get_content_type() == "text/html":
                    text_part = part
                    break
        if text_part is None:
            return ""
        try:
            return text_part.get_content()
        except Exception:
            return text_part.get_payload(decode=True).decode("utf-8", errors="replace")
    try:
        return email_msg.get_content()
    except Exception:
        payload = email_msg.get_payload(decode=True)
        if payload:
            return payload.decode("utf-8", errors="replace")
        return email_msg.get_payload() or ""


def strip_quoted(body):
    if not body:
        return ""
    earliest = len(body)
    for pat in QUOTE_MARKER_RES:
        m = pat.search(body)
        if m and m.start() < earliest:
            earliest = m.start()
    trimmed = body[:earliest]
    lines = []
    for line in trimmed.splitlines():
        if line.lstrip().startswith(">"):
            break
        lines.append(line)
    return "\n".join(lines).strip()


def process_message(service, address, gmail_id, dry_run):
    email_msg = fetch(service, gmail_id, address)
    if email_msg is None:
        return
    subject = str(email_msg.get("Subject", ""))
    match = WEB_CHAT_ID_RE.search(subject)
    if not match or not RE_PREFIX_RE.match(subject):
        return
    text = strip_quoted(pick_plain_body(email_msg))
    if not text:
        return
    dedup = api_get("/api/v1/web-chat/gmail-ingested", query={"gmail_id": gmail_id})
    if (dedup.get("data") or {}).get("ingested_message_id"):
        return
    thread = api_get(f"/api/v1/web-chat/thread-by-id/{int(match.group(1))}", ok_on_404=True).get("data")
    if not thread:
        return
    if dry_run:
        print(f"Found operator reply for chat #{match.group(1)}")
        return
    subprocess.run([
        sys.executable, SEND_REPLY, "--thread", thread["thread_id"], "--text", text,
        "--name", "Matt", "--sender", "founder", "--ingested-gmail-id", gmail_id,
    ], check=True, timeout=60)


def poll(address, dry_run):
    cursor = STATE_DIR / address
    now = int(time.time())
    if not cursor.exists():
        # Only relay messages sent after this mailbox was connected.
        if not dry_run:
            cursor.write_text(str(now))
        after = now
    else:
        after = int(cursor.read_text())
    service = gmail_for(address).service
    candidates = list(list_candidates(service, after - 1, now))
    for candidate in reversed(candidates):
        process_message(service, address, candidate["id"], dry_run)
    if not dry_run:
        pending = cursor.with_suffix(".tmp")
        pending.write_text(str(max(after, now - 60)))
        os.replace(pending, cursor)
    print(f"{address}: checked {len(candidates)} candidate(s)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    STATE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    failures = 0
    for address in MAILBOXES:
        try:
            poll(address, args.dry_run)
        except (Exception, SystemExit) as exc:
            print(f"Could not poll {address}: {type(exc).__name__}", file=sys.stderr)
            failures += 1
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
