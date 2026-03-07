import os
import smtplib
from email.message import EmailMessage

smtp_user = os.getenv("QQ_SMTP_USER")
smtp_pass = os.getenv("QQ_SMTP_PASS")

print("USER:", smtp_user)
print("PASS_LEN:", len(smtp_pass) if smtp_pass else None)

msg = EmailMessage()
msg["Subject"] = "smtp test"
msg["From"] = smtp_user
msg["To"] = smtp_user
msg.set_content("hello")

with smtplib.SMTP_SSL("smtp.qq.com", 465, timeout=20) as s:
    s.set_debuglevel(1)  # ¹Ø¼ü£º´òÓ¡ SMTP ½»»¥
    s.login(smtp_user, smtp_pass)
    s.send_message(msg)

print("sent")