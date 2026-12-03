from typing import Annotated
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from pydantic import EmailStr

from database import get_db
from features.auth.auth_model import LoginCredentials, RegisterAccount, UpdateProfile
from features.auth.auth_repo import (
    create_account,
    get_current_user,
    get_profile,
    login_credentials,
    logout,
    refresh_access_token,
    request_password_reset_otp,
    request_signup_otp,
    reset_password_with_token,
    update_profile,
    verify_password_reset_otp,
    verify_signup_otp_and_create_account,
)
from shared.rate_limiter import rate_limit_dependency

router = APIRouter(prefix="/auth_routes", tags=["authentication"])


@router.post("/register")
def register_user(user: RegisterAccount, conn=Depends(get_db)):
    result = create_account(user, conn)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post("/register/send-otp",dependencies=[Depends(rate_limit_dependency("5/minute", "send_otp"))],)
def send_signup_otp(user: RegisterAccount, conn=Depends(get_db)):
    result = request_signup_otp(user, conn)
    if "error" in result:
        raise HTTPException(status_code=result["status_code"], detail=result["error"])
    return result


@router.post("/register/verify-otp",dependencies=[Depends(rate_limit_dependency("10/minute", "verify_otp"))],)
def verify_signup_otp(
    user: RegisterAccount,
    otp: Annotated[str, Body(embed=True, min_length=6, max_length=6, pattern=r"^\d{6}$")],
    conn=Depends(get_db),
):
    result = verify_signup_otp_and_create_account(user, otp, conn)
    if "error" in result:
        raise HTTPException(status_code=result["status_code"], detail=result["error"])
    return result


@router.post(
    "/forgot-password/send-otp",
    dependencies=[Depends(rate_limit_dependency("5/minute", "forgot_send_otp"))],
)
def send_forgot_password_otp(
    email: Annotated[EmailStr, Body(embed=True)],
    conn=Depends(get_db),
):
    result = request_password_reset_otp(str(email), conn)
    if "error" in result:
        raise HTTPException(status_code=result["status_code"], detail=result["error"])
    return result


@router.post(
    "/forgot-password/verify-otp",
    dependencies=[Depends(rate_limit_dependency("10/minute", "forgot_verify_otp"))],
)
def verify_forgot_password_otp(
    email: Annotated[EmailStr, Body(embed=True)],
    otp: Annotated[str, Body(embed=True, min_length=6, max_length=6, pattern=r"^\d{6}$")],
    conn=Depends(get_db),
):
    result = verify_password_reset_otp(str(email), otp, conn)
    if "error" in result:
        raise HTTPException(status_code=result["status_code"], detail=result["error"])
    return result


@router.post(
    "/forgot-password/reset",
    dependencies=[Depends(rate_limit_dependency("5/minute", "forgot_reset_password"))],
)
def reset_forgot_password(
    reset_token: Annotated[str, Body(embed=True, min_length=10)],
    new_password: Annotated[str, Body(embed=True, min_length=8, max_length=20)],
    response: Response,
    conn=Depends(get_db),
):
    result = reset_password_with_token(reset_token, new_password, conn, response)
    if "error" in result:
        raise HTTPException(status_code=result["status_code"], detail=result["error"])
    return result

@router.post("/login")
def login_user(userlogin: LoginCredentials, response: Response, conn=Depends(get_db)):
    result = login_credentials(userlogin, conn, response)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result

@router.post("/refresh_token")
def refresh_user_token(
    request: Request,
    response: Response,
    conn=Depends(get_db),
):
    return refresh_access_token(request, response, conn)

# Profile routes. Validation done here:
#   - get_current_user: no cookie / bad or expired token -> 401
#   - the user is read from the token, never from the request body
#   - UpdateProfile: wrong format or extra fields -> 422
#   - the user must still exist in the database -> 401
#   - database errors -> 500 (details only in the log)
@router.get("/profile")
def read_profile(
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    result = get_profile(user["sub"], conn)
    if "error" in result:
        raise HTTPException(status_code=result["status_code"], detail=result["error"])
    return result

@router.put("/profile")
def edit_profile(
    profile: UpdateProfile,
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    result = update_profile(user["sub"], profile, conn)
    if "error" in result:
        raise HTTPException(status_code=result["status_code"], detail=result["error"])
    return {"message": "Profile updated successfully", "profile": result}

# Logout: POST only (a plain link or <img> cannot log someone out).
# No login check on purpose: a user with an expired token must still be able to clear the cookies.
@router.post("/logout")
def logout_user(response: Response):
    return logout(response)