import hashlib
import hmac
import secrets

import bcrypt

from config import SECRET_KEY

OTP_LENGTH = 6
OTP_EXPIRY_SECONDS = 60
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_ATTEMPTS = 5


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt(),).decode("utf-8")


def verify_password(pw: str, hashed: str) -> bool:
    return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("utf-8"),)


def generate_otp() -> str:
    """Return a cryptographically random, zero-padded numeric OTP."""
    otp_number = secrets.randbelow(10**OTP_LENGTH)
    return f"{otp_number:0{OTP_LENGTH}d}"


def hash_otp(email: str, otp: str) -> str:
    """Compute an HMAC-SHA256 hex digest binding a normalized email and OTP."""
    if not SECRET_KEY:
        raise RuntimeError("SECRET_KEY must be configured to hash OTPs.")
    normalized_email = email.strip().lower()
    message = f"{normalized_email}:{otp.strip()}".encode("utf-8")
    return hmac.new(SECRET_KEY.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_otp_hash(email: str, otp: str, stored_hash: str) -> bool:
    """Verify an OTP against a stored HMAC-SHA256 digest in constant time."""
    expected_hash = hash_otp(email, otp)
    return hmac.compare_digest(expected_hash, stored_hash)
