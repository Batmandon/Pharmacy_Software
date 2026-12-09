import base64
from email.message import EmailMessage
import json
import urllib.error
import urllib.parse
import urllib.request

import config

GMAIL_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


class EmailDeliveryError(Exception):
    # Raised when an email cannot be delivered via the Gmail API.
    pass


def is_gmail_configured() -> bool:
    # Return True when all required Gmail OAuth2 and sender settings are present.
    return all([
        config.GMAIL_CLIENT_ID,
        config.GMAIL_CLIENT_SECRET,
        config.GMAIL_REFRESH_TOKEN,
        config.GMAIL_SENDER_EMAIL,
    ])


def build_raw_email(recipient_email: str, subject: str, body: str) -> str:
    # Kisi bhi plain-text email ko Gmail API ke liye base64url-encoded RFC 2822 string me convert karta hai.
    sender_email = config.GMAIL_SENDER_EMAIL or ""
    from_header = sender_email if "<" in sender_email else f"Shama Medical <{sender_email}>"

    email_message = EmailMessage()
    email_message["From"] = from_header
    email_message["To"] = recipient_email
    email_message["Subject"] = subject
    email_message.set_content(body)
    return base64.urlsafe_b64encode(email_message.as_bytes()).decode("ascii")


def build_otp_email_raw(recipient_email: str, otp: str, expiry_seconds: int) -> str:
    # OTP email ka subject aur body bana kar build_raw_email se encode karta hai.
    body = (
        f"Your Shama Medical verification code is: {otp}\n\n"
        f"This code expires in {expiry_seconds} seconds.\n"
        "If you did not request this code, you can ignore this email."
    )
    return build_raw_email(recipient_email, "Your Shama Medical verification code", body)


def _post_json_or_form(url: str, payload: bytes, headers: dict[str, str], action_label: str, timeout_seconds: int = 10, parse_json: bool = False,) -> dict | None:
    # Execute a POST request and map HTTP, network, timeout, or JSON errors to EmailDeliveryError.
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as response:
            raw_body = response.read()
        return json.loads(raw_body.decode("utf-8")) if parse_json else None
    except urllib.error.HTTPError as exc:
        raise EmailDeliveryError(f"{action_label} failed with HTTP {exc.code}.") from exc
    except urllib.error.URLError as exc:
        raise EmailDeliveryError(f"{action_label} failed due to a network error.") from exc
    except TimeoutError as exc:
        raise EmailDeliveryError(f"{action_label} timed out.") from exc
    except json.JSONDecodeError as exc:
        raise EmailDeliveryError(f"{action_label} response was not valid JSON.") from exc


def fetch_gmail_access_token(timeout_seconds: int = 10) -> str:
    # Exchange the configured Gmail OAuth2 refresh token for a short-lived access token.
    form_payload = urllib.parse.urlencode({
        "client_id": config.GMAIL_CLIENT_ID,
        "client_secret": config.GMAIL_CLIENT_SECRET,
        "refresh_token": config.GMAIL_REFRESH_TOKEN,
        "grant_type": "refresh_token",
    }).encode("utf-8")

    token_data = _post_json_or_form(
        GMAIL_TOKEN_URL,
        form_payload,
        {"Content-Type": "application/x-www-form-urlencoded"},
        "Gmail OAuth token request",
        timeout_seconds=timeout_seconds,
        parse_json=True,
    )

    access_token = (token_data or {}).get("access_token")
    if not access_token:
        raise EmailDeliveryError("Gmail OAuth token response did not include an access token.")
    return access_token


def send_email(recipient_email: str, subject: str, body: str, timeout_seconds: int = 10) -> None:
    # Gmail API se koi bhi email bhejta hai; development me Gmail configured na ho toh console par log karta hai.
    if not is_gmail_configured():
        if config.ENVIRONMENT.strip().lower() == "development":
            print(f"[DEV EMAIL] To={recipient_email} Subject={subject}\n{body}")
            return
        raise EmailDeliveryError("Gmail API credentials are not configured.")

    access_token = fetch_gmail_access_token(timeout_seconds=timeout_seconds)
    raw_message = build_raw_email(recipient_email, subject, body)
    json_payload = json.dumps({"raw": raw_message}).encode("utf-8")

    _post_json_or_form(
        GMAIL_SEND_URL,
        json_payload,
        {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
        "Gmail send request",
        timeout_seconds=timeout_seconds,
    )


def send_otp_email(recipient_email: str, otp: str, expiry_seconds: int = 60, timeout_seconds: int = 10) -> None:
    # OTP verification email bhejne ke liye send_email helper ko call karta hai.
    body = (
        f"Your Shama Medical verification code is: {otp}\n\n"
        f"This code expires in {expiry_seconds} seconds.\n"
        "If you did not request this code, you can ignore this email."
    )
    send_email(recipient_email, "Your Shama Medical verification code", body, timeout_seconds=timeout_seconds)
