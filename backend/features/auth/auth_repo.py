from config import ENVIRONMENT
from database import get_db
from features.auth.auth_model import RegisterAccount, LoginCredentials, UpdateProfile
from features.auth.email_service import EmailDeliveryError, send_otp_email
from features.auth.jwtoken import (
    create_access_token,
    create_refresh_token,
    create_reset_token,
    decode_token,
)
from features.auth.utils import (
    OTP_EXPIRY_SECONDS,
    OTP_MAX_ATTEMPTS,
    OTP_RESEND_COOLDOWN_SECONDS,
    generate_otp,
    hash_otp,
    hash_password,
    verify_otp_hash,
    verify_password,
)
from fastapi import Response, Request, HTTPException, Depends
from typing import Literal

IS_PRODUCTION = ENVIRONMENT.strip().lower() == "production"   # "production", "Production" and "PRODUCTION" all count
# The browser only ever talks to the frontend's own domain (Vercel forwards /api/* to this server),
# so the login cookies are first-party and Lax is enough. Lax also blocks other sites from
# sending the cookie with their requests (CSRF). Use "none" only if the API is ever called
# straight from another domain.
COOKIE_SAMESITE = "lax"
USER_COLUMNS = frozenset(
    {
        "id",
        "first_name",
        "last_name",
        "email",
        "phone",
        "password_hash",
        "role",
        "created_at",
        "updated_at",
    }
)

#~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~Helperfunction~~~~~~~~~~~~~~~~~~~~~~~~~~~

def get_user(cur, email: str, columns: tuple[str, ...] | Literal["*"] = "*"):
    if columns == "*":
        selected_columns = "*"
    else:
        invalid_columns = set(columns) - USER_COLUMNS
        if not columns or invalid_columns:
            raise ValueError(f"Invalid user columns: {sorted(invalid_columns)}")
        selected_columns = ", ".join(columns)

    cur.execute(
        f"SELECT {selected_columns} FROM users WHERE email = %s",
        (email,),
    )
    return cur.fetchone()

def get_token_from_cookies(request: Request):
    """Extract the access token from the request cookies."""
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return token

def get_current_user(token: str = Depends(get_token_from_cookies)):
    payload = decode_token(token, "access")
    if payload is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return payload

def require_admin(user=Depends(get_current_user), conn=Depends(get_db)):
    with conn.cursor() as cur:
        row = get_user(cur, user["sub"], ("role",))

        if row is None or row["role"] != "admin":
            raise HTTPException(status_code=403, detail="Admin privileges required")

        return user

#~~~~~~~~~~~~~~~~~~~~~~~~~~~~Auth Operations~~~~~~~~~~~~~~~~~~~~~~~~~~~~

def create_account(Register: RegisterAccount, conn):
        with conn.cursor() as cur:

            if get_user(cur, Register.email, ("id",)):
                return {"error": "Account already exists"}

            hashed_password= hash_password(Register.password)

            cur.execute("INSERT INTO users (first_name, last_name, email, phone, password_hash)  VALUES (%s, %s, %s, %s, %s)", (Register.first_name, Register.last_name, Register.email, Register.phone, hashed_password))

            return {"Message": "Account Successfully Created"}


def account_exists_by_email_or_phone(cur, normalized_email: str, normalized_phone: str) -> bool:
    """Return True if a user already exists with the given email or phone."""
    cur.execute(
        "SELECT 1 FROM users WHERE lower(email) = %s OR phone = %s LIMIT 1",
        (normalized_email, normalized_phone),
    )
    return cur.fetchone() is not None


def _send_otp_for_purpose(
    cur,
    conn,
    normalized_email: str,
    purpose: str,
    success_message: str,
) -> dict:
    """Enforce resend cooldown, store a new OTP for the given purpose, and email it."""

    #Epoch converts interval to seconds, CEIL rounds up to the next integer, and we cast to INT for a clean number of seconds.
    
    cur.execute(
        """
        SELECT CEIL(
            EXTRACT(EPOCH FROM (created_at + make_interval(secs => %s) - now()))  
        )::INT AS remaining_seconds
        FROM email_otps
        WHERE email = %s AND purpose = %s
        """,
        (OTP_RESEND_COOLDOWN_SECONDS, normalized_email, purpose),
    )
    existing_otp = cur.fetchone()
    if (
        existing_otp
        and existing_otp["remaining_seconds"] is not None
        and existing_otp["remaining_seconds"] > 0
    ):
        remaining = existing_otp["remaining_seconds"]
        return {
            "error": f"Please wait {remaining}s before requesting a new code.",
            "status_code": 429,
        }

    otp = generate_otp()
    otp_digest = hash_otp(normalized_email, otp)

    cur.execute(
        """
        INSERT INTO email_otps (email, purpose, otp_hash, attempts, expires_at, created_at)
        VALUES (%s, %s, %s, 0, now() + make_interval(secs => %s), now())
        ON CONFLICT (email, purpose) DO UPDATE
        SET otp_hash = EXCLUDED.otp_hash,
            attempts = 0,
            expires_at = now() + make_interval(secs => %s),
            created_at = now()
        """,
        (normalized_email, purpose, otp_digest, OTP_EXPIRY_SECONDS, OTP_EXPIRY_SECONDS),
    )

    try:
        send_otp_email(normalized_email, otp, expiry_seconds=OTP_EXPIRY_SECONDS)
    except EmailDeliveryError:
        cur.execute(
            "DELETE FROM email_otps WHERE email = %s AND purpose = %s",
            (normalized_email, purpose),
        )
        conn.commit()
        return {
            "error": "Could not send verification email. Please try again.",
            "status_code": 502,
        }

    return {
        "message": success_message,
        "expires_in": OTP_EXPIRY_SECONDS,
        "resend_cooldown": OTP_RESEND_COOLDOWN_SECONDS,
    }


def _verify_and_consume_otp(
    cur,
    conn,
    normalized_email: str,
    otp: str,
    purpose: str,
) -> dict | None:
    """Validate an OTP for the given purpose and delete it on success or terminal failure."""
    cur.execute(
        """
        SELECT id, otp_hash, attempts, expires_at, (expires_at <= now()) AS is_expired
        FROM email_otps
        WHERE email = %s AND purpose = %s
        """,
        (normalized_email, purpose),
    )
    otp_row = cur.fetchone()

    if otp_row is None:
        return {
            "error": "No active verification code found. Please request a new one.",
            "status_code": 400,
        }

    if otp_row["is_expired"]:
        cur.execute("DELETE FROM email_otps WHERE id = %s", (otp_row["id"],))
        conn.commit()
        return {
            "error": "Verification code has expired. Please request a new one.",
            "status_code": 400,
        }

    if otp_row["attempts"] >= OTP_MAX_ATTEMPTS:
        cur.execute("DELETE FROM email_otps WHERE id = %s", (otp_row["id"],))
        conn.commit()
        return {
            "error": "Too many failed attempts. Please request a new code.",
            "status_code": 400,
        }

    if not verify_otp_hash(normalized_email, otp, otp_row["otp_hash"]):
        next_attempts = otp_row["attempts"] + 1
        if next_attempts >= OTP_MAX_ATTEMPTS:
            cur.execute("DELETE FROM email_otps WHERE id = %s", (otp_row["id"],))
        else:
            cur.execute(
                "UPDATE email_otps SET attempts = attempts + 1 WHERE id = %s",
                (otp_row["id"],),
            )
        conn.commit()
        return {
            "error": "Invalid verification code.",
            "status_code": 400,
        }

    cur.execute("DELETE FROM email_otps WHERE id = %s", (otp_row["id"],))
    return None


def request_signup_otp(register_data: RegisterAccount, conn) -> dict:
    """Generate, store, and email a 6-digit signup OTP if cooldown and uniqueness checks pass."""
    email = register_data.email.strip().lower()
    phone = register_data.phone.strip()

    with conn.cursor() as cur:
        if account_exists_by_email_or_phone(cur, email, phone):
            return {
                "error": "Account with this email or phone already exists",
                "status_code": 400,
            }

        return _send_otp_for_purpose(
            cur,
            conn,
            email,
            "signup",
            "Verification code sent to your email.",
        )


def verify_signup_otp_and_create_account(
    register_data: RegisterAccount,
    otp: str,
    conn,
) -> dict:
    """Verify a one-time signup OTP and create the user account on success."""
    email = register_data.email.strip().lower()
    phone = register_data.phone.strip()

    with conn.cursor() as cur:
        otp_error = _verify_and_consume_otp(cur, conn, email, otp, "signup")
        if otp_error is not None:
            return otp_error

        if account_exists_by_email_or_phone(cur, email, phone):
            conn.commit()
            return {
                "error": "Account with this email or phone already exists",
                "status_code": 400,
            }

        hashed_password = hash_password(register_data.password)
        cur.execute(
            """
            INSERT INTO users (first_name, last_name, email, phone, password_hash)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                register_data.first_name.strip(),
                register_data.last_name.strip(),
                email,
                phone,
                hashed_password,
            ),
        )

    return {"message": "Account successfully created"}


def request_password_reset_otp(email: str, conn) -> dict:
    """Send a password-reset OTP if the email exists, returning a neutral response either way."""
    normalized_email = email.strip().lower()
    neutral_message = "If an account exists for that email, a verification code has been sent."

    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM users WHERE lower(email) = %s LIMIT 1",
            (normalized_email,),
        )
        if cur.fetchone() is None:
            return {
                "message": neutral_message,
                "expires_in": OTP_EXPIRY_SECONDS,
                "resend_cooldown": OTP_RESEND_COOLDOWN_SECONDS,
            }

        return _send_otp_for_purpose(
            cur,
            conn,
            normalized_email,
            "password_reset",
            neutral_message,
        )


def verify_password_reset_otp(email: str, otp: str, conn) -> dict:
    """Verify a password-reset OTP and return a short-lived password reset token."""
    normalized_email = email.strip().lower()

    with conn.cursor() as cur:
        otp_error = _verify_and_consume_otp(
            cur,
            conn,
            normalized_email,
            otp,
            "password_reset",
        )
        if otp_error is not None:
            return otp_error

    return {
        "message": "Code verified.",
        "reset_token": create_reset_token(normalized_email),
    }


def reset_password_with_token(
    reset_token: str,
    new_password: str,
    conn,
    response: Response,
) -> dict:
    """Validate a password-reset JWT, update the user's password, and clear auth cookies."""
    payload = decode_token(reset_token, "password_reset")
    email = payload.get("sub")
    if not email:
        raise HTTPException(status_code=401, detail="Invalid token")

    normalized_email = email.strip().lower()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM users WHERE lower(email) = %s LIMIT 1",
            (normalized_email,),
        )
        if cur.fetchone() is None:
            return {"error": "Account not found.", "status_code": 404}

        hashed_password = hash_password(new_password)
        cur.execute(
            """
            UPDATE users
            SET password_hash = %s, updated_at = now()
            WHERE lower(email) = %s
            """,
            (hashed_password, normalized_email),
        )

    logout(response)
    return {"message": "Password updated successfully. Please log in."}

def login_credentials(userlogin: LoginCredentials, conn, response: Response):
    with conn.cursor() as cur:
        user = get_user(
            cur,
            userlogin.email,
            ("email", "first_name", "last_name", "role", "password_hash"),
        )

        if not user or not verify_password(userlogin.password, user["password_hash"]):
            return {"error": "Invalid email or password"}

        token_data = {"sub": user["email"], "name": user["first_name"] + " " + user["last_name"], "role": user["role"]}

        access_token = create_access_token(token_data)
        refresh_token = create_refresh_token(token_data)

        response.set_cookie(
            key = "access_token",
            value = access_token,
            httponly = True,
            secure = IS_PRODUCTION, # True for production false for local
            samesite = COOKIE_SAMESITE,
            max_age = 1800
            # domain = "127.0.0.1",
        )
        response.set_cookie(
            key = "refresh_token",
            value = refresh_token,
            httponly = True,
            secure = IS_PRODUCTION,
            samesite = COOKIE_SAMESITE,
            max_age = 604800
            # domain = "127.0.0.1",
        )

        return {
            "message": "Login successful",
            "name": user["first_name"] + " " + user["last_name"],
            "role": user["role"],
        }


#~~~~~~~~~~~~~~~~~~~~~~~~~~~~Profile Operations~~~~~~~~~~~~~~~~~~~~~~~~~~~~

def get_profile(email: str, conn):
    with conn.cursor() as cur:
        user = get_user(cur, email, ("first_name", "last_name", "email", "phone", "role"))

        if user is None:
            return {"error": "Authenticated user no longer exists.", "status_code": 401}

        return user

def update_profile(email: str, profile: UpdateProfile, conn):
    # UPDATE, not INSERT: the user row already exists (created at register).
    # An INSERT here would try to create a second user with the same email.
    # WHERE email = ... means only the logged-in user's own row can change.
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE users
            SET first_name = %s, last_name = %s, phone = %s, updated_at = now()
            WHERE email = %s
            RETURNING first_name, last_name, email, phone
            """,
            (profile.first_name, profile.last_name, profile.phone, email),
        )
        row = cur.fetchone()

        if row is None:
            return {"error": "Authenticated user no longer exists.", "status_code": 401}

        return row


def get_user_info_from_request(request: Request):
    token = request.cookies.get("access_token")

    if not token:
        return {"error": "Not authenticated"}

    payload = decode_token(token, "access")

    if "error" in payload:
        return payload

    return {
        "email": payload.get("sub"),
        "name": payload.get("name"),
        "role": payload.get("role")
    }

def refresh_access_token(request: Request, response: Response, conn):
    token = request.cookies.get("refresh_token")
    if not token:
        raise HTTPException(status_code=401, detail="Could not refresh session.")

    try:
        payload = decode_token(token, "refresh")
    except HTTPException as exc:
        if exc.status_code == 401:
            raise HTTPException(status_code=401, detail="Could not refresh session.") from exc
        raise

    email = payload.get("sub")
    with conn.cursor() as cur:
        user = get_user(
            cur,
            email,
            ("email", "first_name", "last_name", "role"),
        )

    if not user:
        raise HTTPException(status_code=401, detail="Could not refresh session.")

    access_token = create_access_token({
        "sub": user["email"],
        "name": user["first_name"] + " " + user["last_name"],
        "role": user["role"]
    })

    response.set_cookie(
        key = "access_token",
        value = access_token,
        httponly = True,
        secure = IS_PRODUCTION,
        samesite = COOKIE_SAMESITE,
        max_age = 1800
    )
    return {"message": "Session refreshed"}

def logout(response: Response):
    response.delete_cookie(
        key="access_token",
        httponly=True,
        samesite=COOKIE_SAMESITE,
        secure=IS_PRODUCTION
    )

    response.delete_cookie(
        key="refresh_token",
        httponly=True,
        samesite=COOKIE_SAMESITE,
        secure=IS_PRODUCTION
    )
    return {"message": "Logged out successfully"}