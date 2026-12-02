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
    """Raised when an email cannot be delivered via the Gmail API."""


def is_gmail_configured() -> bool:
    """Return True when all required Gmail OAuth2 and sender settings are present."""
    return all(
        [
            config.GMAIL_CLIENT_ID,
            config.GMAIL_CLIENT_SECRET,
            config.GMAIL_REFRESH_TOKEN,
            config.GMAIL_SENDER_EMAIL,
        ]
    )


def build_otp_email_raw(recipient_email: str, otp: str, expiry_seconds: int) -> str:
    """Build a base64url-encoded RFC 2822 email containing the OTP and its expiry."""
    sender_email = config.GMAIL_SENDER_EMAIL or ""
    from_header = (
        sender_email if "<" in sender_email else f"Shama Medical <{sender_email}>"
    )

    email_message = EmailMessage()
    email_message["From"] = from_header
    email_message["To"] = recipient_email
    email_message["Subject"] = "Your Shama Medical verification code"
    email_message.set_content(
        f"Your Shama Medical verification code is: {otp}\n\n"
        f"This code expires in {expiry_seconds} seconds.\n"
        "If you did not request this code, you can ignore this email."
    )

    return base64.urlsafe_b64encode(email_message.as_bytes()).decode("ascii")


def fetch_gmail_access_token(timeout_seconds: int = 10) -> str:
    """Exchange the configured Gmail OAuth2 refresh token for a short-lived access token."""
    form_payload = urllib.parse.urlencode(
        {
            "client_id": config.GMAIL_CLIENT_ID,
            "client_secret": config.GMAIL_CLIENT_SECRET,
            "refresh_token": config.GMAIL_REFRESH_TOKEN,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")

    token_request = urllib.request.Request(
        GMAIL_TOKEN_URL,
        data=form_payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(token_request, timeout=timeout_seconds) as response:
            response_body = response.read().decode("utf-8")
        token_data = json.loads(response_body)
    except urllib.error.HTTPError as exc:
        raise EmailDeliveryError(
            f"Gmail OAuth token request failed with HTTP {exc.code}."
        ) from exc
    except urllib.error.URLError as exc:
        raise EmailDeliveryError(
            "Gmail OAuth token request failed due to a network error."
        ) from exc
    except TimeoutError as exc:
        raise EmailDeliveryError("Gmail OAuth token request timed out.") from exc
    except json.JSONDecodeError as exc:
        raise EmailDeliveryError(
            "Gmail OAuth token response was not valid JSON."
        ) from exc

    access_token = token_data.get("access_token")
    if not access_token:
        raise EmailDeliveryError("Gmail OAuth token response did not include an access token.")

    return access_token


def send_otp_email(
    recipient_email: str,
    otp: str,
    expiry_seconds: int = 60,
    timeout_seconds: int = 10,
) -> None:
    """Send an OTP verification email via Gmail API, or log in development if unconfigured."""
    if not is_gmail_configured():
        if config.ENVIRONMENT == "development":
            print(f"[DEV OTP] To={recipient_email} OTP={otp} (expires in {expiry_seconds}s)")
            return
        raise EmailDeliveryError("Gmail API credentials are not configured.")

    access_token = fetch_gmail_access_token(timeout_seconds=timeout_seconds)
    raw_message = build_otp_email_raw(recipient_email, otp, expiry_seconds)
    json_payload = json.dumps({"raw": raw_message}).encode("utf-8")

    send_request = urllib.request.Request(
        GMAIL_SEND_URL,
        data=json_payload,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(send_request, timeout=timeout_seconds) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        raise EmailDeliveryError(
            f"Gmail send request failed with HTTP {exc.code}."
        ) from exc
    except urllib.error.URLError as exc:
        raise EmailDeliveryError(
            "Gmail send request failed due to a network error."
        ) from exc
    except TimeoutError as exc:
        raise EmailDeliveryError("Gmail send request timed out.") from exc
