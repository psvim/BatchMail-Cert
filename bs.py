#!/usr/bin/env python3
"""
bs.py — Final Stable Version (No Inline Image Errors)
Fully automatic bulk certificate sender.

Features:
 - Auto installs dependencies (bs4, lxml)
 - Reads partc.html
 - Sends certificates from certificates/ folder
 - Skips already sent users via send_log.csv
 - Detects duplicate emails in HTML
 - Retries failed sends (3 attempts)
 - Auto pause 10 seconds after every 5 sends
 - Writes detailed log: Name, Email, Certificate, Status, Timestamp, Attempts, Error
 - HTML email with event details
 - Clean and errorless (no related/alternative MIME conflict)
"""

import subprocess
import sys

# ---------------------------
# AUTO INSTALL DEPENDENCIES
# ---------------------------

REQUIRED_LIBS = ["beautifulsoup4", "lxml"]

def install_dependencies():
    for lib in REQUIRED_LIBS:
        try:
            __import__("bs4" if lib == "beautifulsoup4" else lib)
        except ImportError:
            print(f"[DEPENDENCY] Installing missing library: {lib}")
            subprocess.check_call([sys.executable, "-m", "pip", "install", lib])

install_dependencies()

# ---------------------------
# IMPORTS
# ---------------------------

import argparse
import csv
import time
import smtplib
import ssl
from datetime import datetime
from pathlib import Path
from email.message import EmailMessage
from bs4 import BeautifulSoup


# ---------------------------
# CONSTANTS
# ---------------------------

PARTICIPANT_FILE = "partc.html"
CERT_FOLDER = "certificates"
LOG_FILE = "send_log.csv"

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587

MAX_RETRIES = 3
RETRY_DELAY = 5
PAUSE_AFTER = 5
PAUSE_SECONDS = 10
SLEEP_BETWEEN = 1.0


# ---------------------------
# LOGGING
# ---------------------------

def init_log():
    if not Path(LOG_FILE).exists():
        with open(LOG_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Name", "Email", "Certificate",
                "Status", "Timestamp", "Attempts", "Error"
            ])


def read_sent_emails():
    sent = set()
    if not Path(LOG_FILE).exists():
        return sent

    with open(LOG_FILE, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("Status", "").lower().strip() == "sent":
                sent.add(row.get("Email", "").lower().strip())
    return sent


def write_log(name, email, cert, status, attempts=0, error_msg=""):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            name, email, cert, status, timestamp, attempts, error_msg
        ])


# ---------------------------
# PARSE PARTICIPANTS
# ---------------------------

def parse_participants():
    p = Path(PARTICIPANT_FILE)
    if not p.exists():
        print(f"ERROR: {PARTICIPANT_FILE} not found.")
        return []

    html = p.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "lxml")

    tbody = soup.find("tbody")
    if not tbody:
        print("ERROR: <tbody> not found in HTML.")
        return []

    rows = []
    for tr in tbody.find_all("tr"):
        tds = [td.get_text(strip=True) for td in tr.find_all("td")]
        if len(tds) >= 2:
            name = tds[0]
            email = tds[1]
            if email:
                rows.append({"name": name, "email": email})
    return rows


# ---------------------------
# EMAIL MESSAGE BUILDER
# ---------------------------

def username_from_email(email):
    return email.split("@", 1)[0]


def build_message(sender, recipient_email, recipient_name, download_link, cert_path):
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient_email
    msg["Subject"] = f"Your Certificate — {recipient_name}"

    # Plain Text
    plain = (
        f"Hello {recipient_name},\n\n"
        "Thank you for being a part of the World Computer Literacy Day Conference "
        "held on 3rd December 2025 at SBSCOP.\n\n"
        "Your certificate is ready.\n"
        f"Download link: https://{download_link}\n\n"
        "A copy of your certificate is attached with this email.\n\n"
        "Warm Regards,\n"
        "Vineet Pratap Singh"
    )
    msg.set_content(plain)

    # HTML (No inline image to avoid MIME conflicts)
    html = f"""
    <html>
      <body style="font-family:Arial,Helvetica,sans-serif;color:#222;">
        <div style="max-width:600px;margin:auto;padding:16px;background:white;
                    border-radius:8px;box-shadow:0 2px 6px rgba(0,0,0,0.1);">

          <h2 style="color:#8B0000;">Your Certificate is Ready</h2>

          <p>Hello <strong>{recipient_name}</strong>,</p>

          <p>
            Thank you for being a part of the
            <strong>World Computer Literacy Day Conference</strong> held on
            <strong>3rd December 2025</strong> at <strong>SBSCOP</strong>.
          </p>

          <p>Your certificate is ready. You can download it below:</p>

          <p style="text-align:center;">
            <a href="https://{download_link}"
               style="padding:10px 18px;background:#8B0000;color:white;
                      text-decoration:none;border-radius:6px;">
              Download Certificate
            </a>
          </p>

          <p>A copy is also attached to this email.</p>

          <p style="margin-top:18px;">
            Warm Regards,<br>
            <strong>Vineet Pratap Singh</strong>
          </p>

        </div>
      </body>
    </html>
    """
    msg.add_alternative(html, subtype="html")

    # Attach certificate
    if cert_path.exists():
        with open(cert_path, "rb") as f:
            data = f.read()
            msg.add_attachment(
                data, maintype="image",
                subtype="jpeg", filename=cert_path.name
            )

    return msg


# ---------------------------
# SEND WITH RETRIES
# ---------------------------

def send_with_retries(server, msg, email):
    attempts = 0
    last_error = ""

    while attempts < MAX_RETRIES:
        attempts += 1
        try:
            server.send_message(msg)
            return True, attempts, ""
        except Exception as e:
            last_error = str(e)
            print(f"[RETRY {attempts}] Failed: {email}: {last_error}")
            if attempts < MAX_RETRIES:
                time.sleep(RETRY_DELAY)

    return False, attempts, last_error


# ---------------------------
# MAIN SEND FUNCTION
# ---------------------------

def send_all(sender_email, app_pass, dry_run=False):
    init_log()
    participants = parse_participants()

    if not participants:
        print("No participants found.")
        return

    cert_dir = Path(CERT_FOLDER)
    if not cert_dir.exists():
        print(f"ERROR: Certificate folder '{CERT_FOLDER}' not found.")
        return

    already_sent = read_sent_emails()

    # Remove duplicates in HTML
    seen = set()
    unique = []
    dup_html = 0

    for p in participants:
        e = p["email"].lower()
        if e in seen:
            dup_html += 1
            write_log(p["name"], p["email"], "", "Duplicate (HTML)")
            continue
        seen.add(e)
        unique.append(p)

    print(f"Total records: {len(participants)}")
    print(f"Unique participants: {len(unique)}")
    print(f"Duplicates skipped: {dup_html}\n")

    sent = 0
    missing = 0
    skip_sent = 0
    errors = 0
    dry_count = 0

    server = None

    if not dry_run:
        try:
            context = ssl.create_default_context()
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
            server.starttls(context=context)
            server.login(sender_email, app_pass)
        except Exception as e:
            print("SMTP Login Failed:", e)
            return

    sent_counter = 0

    try:
        for p in unique:
            name = p["name"]
            email = p["email"].strip()
            email_low = email.lower()

            # Skip already sent
            if email_low in already_sent:
                print(f"[SKIPPED SENT] {email}")
                write_log(name, email, "", "Skipped - Already Sent")
                skip_sent += 1
                continue

            uname = username_from_email(email)
            cert_path = cert_dir / f"{uname}.jpg"

            # Missing certificate
            if not cert_path.exists():
                print(f"[MISSING] {cert_path.name} for {email}")
                write_log(name, email, cert_path.name, "Missing Certificate")
                missing += 1
                continue

            download_link = f"wcld25.is-best.net/certificates/{uname}.jpg"
            msg = build_message(sender_email, email, name, download_link, cert_path)

            if dry_run:
                print(f"[DRY] Would send → {email}")
                write_log(name, email, cert_path.name, "Dry Run")
                dry_count += 1
                continue

            # Try sending with retries
            success, attempts, err = send_with_retries(server, msg, email)

            if success:
                print(f"[SENT] {email}")
                write_log(name, email, cert_path.name, "Sent", attempts)
                sent += 1
                sent_counter += 1
            else:
                print(f"[ERROR] Failed for {email}: {err}")
                write_log(name, email, cert_path.name, "Error", attempts, err)
                errors += 1

            time.sleep(SLEEP_BETWEEN)

            # Auto pause
            if sent_counter % PAUSE_AFTER == 0 and sent_counter != 0:
                print(f"[PAUSING] {sent_counter} sent → waiting {PAUSE_SECONDS}s...")
                time.sleep(PAUSE_SECONDS)

    finally:
        if server:
            server.quit()

    print("\n--- SUMMARY ---")
    print(f"Sent: {sent}")
    print(f"Dry Run: {dry_count}")
    print(f"Missing Certificates: {missing}")
    print(f"Skipped Already Sent: {skip_sent}")
    print(f"Duplicates in HTML: {dup_html}")
    print(f"Errors: {errors}")
    print(f"Log saved to {LOG_FILE}")


# ---------------------------
# ARGUMENT PARSER
# ---------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Bulk Certificate Sender (Final Version)")
    parser.add_argument("--from-email", required=True)
    parser.add_argument("--app-pass", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    send_all(args.from_email, args.app_pass, dry_run=args.dry_run)

