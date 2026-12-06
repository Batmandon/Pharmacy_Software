from fastapi import APIRouter, Depends, Request, Response

from features.auth.auth_model import ForgotPasswordEmailRequest, LegacyRegisterOut, LoginCredentials, LoginOut, OtpSentOut, OtpVerifiedOut, ProfileUpdateOut, RegisterAccount, ResetPasswordRequest, UpdateProfile, UserProfileOut, VerifyResetOtpRequest, VerifySignupOtpRequest
from features.auth.auth_repo import create_account, get_profile, login_credentials, logout, refresh_access_token, request_password_reset_otp, request_signup_otp, reset_password_with_token, update_profile, verify_password_reset_otp, verify_signup_otp_and_create_account
from shared.deps import CurrentUser, DbConn, unwrap_result
from shared.rate_limiter import rate_limit_dependency
from shared.schemas import MessageResponse

router = APIRouter(prefix="/auth_routes", tags=["authentication"])


@router.post("/register", response_model=LegacyRegisterOut)
def register_user(user: RegisterAccount, conn: DbConn):
    return unwrap_result(create_account(user, conn))


@router.post("/register/send-otp", response_model=OtpSentOut, dependencies=[Depends(rate_limit_dependency("5/minute", "send_otp"))])
def send_signup_otp(user: RegisterAccount, conn: DbConn):
    return unwrap_result(request_signup_otp(user, conn))


@router.post("/register/verify-otp", response_model=MessageResponse, dependencies=[Depends(rate_limit_dependency("10/minute", "verify_otp"))])
def verify_signup_otp(payload: VerifySignupOtpRequest, conn: DbConn):
    return unwrap_result(verify_signup_otp_and_create_account(payload.user, payload.otp, conn))


@router.post("/forgot-password/send-otp", response_model=OtpSentOut, dependencies=[Depends(rate_limit_dependency("5/minute", "forgot_send_otp"))])
def send_forgot_password_otp(payload: ForgotPasswordEmailRequest, conn: DbConn):
    return unwrap_result(request_password_reset_otp(str(payload.email), conn))


@router.post("/forgot-password/verify-otp", response_model=OtpVerifiedOut, dependencies=[Depends(rate_limit_dependency("10/minute", "forgot_verify_otp"))])
def verify_forgot_password_otp(payload: VerifyResetOtpRequest, conn: DbConn):
    return unwrap_result(verify_password_reset_otp(str(payload.email), payload.otp, conn))


@router.post("/forgot-password/reset", response_model=MessageResponse, dependencies=[Depends(rate_limit_dependency("5/minute", "forgot_reset_password"))])
def reset_forgot_password(payload: ResetPasswordRequest, response: Response, conn: DbConn):
    return unwrap_result(reset_password_with_token(payload.reset_token, payload.new_password, conn, response))


@router.post("/login", response_model=LoginOut)
def login_user(userlogin: LoginCredentials, response: Response, conn: DbConn):
    return unwrap_result(login_credentials(userlogin, conn, response))


@router.post("/refresh_token", response_model=MessageResponse)
def refresh_user_token(request: Request, response: Response, conn: DbConn):
    return refresh_access_token(request, response, conn)


# Profile routes. Validation done here:
#   - CurrentUser: no cookie / bad or expired token -> 401
#   - the user is read from the token, never from the request body
#   - UpdateProfile: wrong format or extra fields -> 422
#   - the user must still exist in the database -> 401
#   - database errors -> 500 (details only in the log)
@router.get("/profile", response_model=UserProfileOut)
def read_profile(user: CurrentUser, conn: DbConn):
    return unwrap_result(get_profile(user["sub"], conn))


@router.put("/profile", response_model=ProfileUpdateOut)
def edit_profile(profile: UpdateProfile, user: CurrentUser, conn: DbConn):
    updated = unwrap_result(update_profile(user["sub"], profile, conn))
    return {"message": "Profile updated successfully", "profile": updated}


# Logout: POST only (a plain link or <img> cannot log someone out).
# No login check on purpose: a user with an expired token must still be able to clear the cookies.
@router.post("/logout", response_model=MessageResponse)
def logout_user(response: Response):
    return logout(response)
