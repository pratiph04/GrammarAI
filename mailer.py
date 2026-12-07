import os
import smtplib
from email.message import EmailMessage

from dotenv import load_dotenv

load_dotenv()


def send_reset_email(to_email, name, link):
    """Sends the email. Returns True if it was sent, False if it was not."""

    username = os.environ.get("MAIL_USERNAME", "").strip()
    password = os.environ.get("MAIL_PASSWORD", "").replace(" ", "")
    sender = os.environ.get("MAIL_FROM", "").strip()
    if sender == "":
        sender = username

    if username == "" or password == "":
        print("MAIL_USERNAME or MAIL_PASSWORD is missing in .env. Reset link for", to_email, ":")
        print(link)
        return False

    message = EmailMessage()
    message["Subject"] = "Reset your GrammarAI password"
    message["From"] = "GrammarAI <" + sender + ">"
    message["To"] = to_email
    message.set_content(
        "Hi " + name + ",\n\n"
        "We received a request to reset your GrammarAI password.\n"
        "Open this link to choose a new password (it works for 1 hour):\n\n"
        + link + "\n\n"
        "If you did not ask for this, you can ignore this email. Your password will not change.\n"
    )

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as server:
            server.starttls()                
            server.login(username, password)
            server.send_message(message)
        return True
    except Exception as error:
        print("Could not send the email:", type(error).__name__, error)
        return False
