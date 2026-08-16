# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage

from dotenv import load_dotenv


load_dotenv()


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"{name} is not set. Check your .env file or shell environment.")
    return value


smtp_user = require_env("QQ_SMTP_USER")
smtp_pass = require_env("QQ_SMTP_PASS")
smtp_host = os.getenv("QQ_SMTP_HOST", "smtp.qq.com")
to_email = os.getenv("SMTP_TEST_TO", smtp_user)

print("SMTP_USER:", smtp_user)
print("SMTP_PASS_LEN:", len(smtp_pass))
print("SMTP_HOST:", smtp_host)
print("TO:", to_email)

msg = EmailMessage()
msg["Subject"] = "Alive CheckIn SMTP test"
msg["From"] = smtp_user
msg["To"] = to_email
msg.set_content("SMTP test from Alive CheckIn.")

with smtplib.SMTP_SSL(smtp_host, 465, timeout=20) as server:
    server.set_debuglevel(1)
    server.login(smtp_user, smtp_pass)
    server.send_message(msg)

print("sent")
