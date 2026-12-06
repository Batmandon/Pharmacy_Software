from enum import Enum
from typing import Annotated

from pydantic import BaseModel, EmailStr, Field

from features.auth.utils import OTP_LENGTH
from shared.schemas import StrictModel


class UserRole(str, Enum):
    admin = "admin"
    pharmacist = "pharmacist"
    customer = "customer"


class OtpPurpose(str, Enum):
    signup = "signup"
    password_reset = "password_reset"


# Reusable Annotated field constraints shared across auth request schemas.
NameStr = Annotated[str, Field(min_length=1, max_length=20, pattern=r"^[A-Za-z\s.'-]+$")]
PhoneStr = Annotated[str, Field(min_length=10, max_length=15, pattern=r"^\d+$")]
PasswordStr = Annotated[str, Field(min_length=8, max_length=20)]
OtpCode = Annotated[str, Field(min_length=OTP_LENGTH, max_length=OTP_LENGTH, pattern=rf"^\d{{{OTP_LENGTH}}}$")]
ResetTokenStr = Annotated[str, Field(min_length=10)]


class RegisterAccount(StrictModel):
    first_name: NameStr
    last_name: NameStr
    email: EmailStr
    phone: PhoneStr
    password: PasswordStr


class LoginCredentials(StrictModel):
    email: EmailStr
    password: str = Field(min_length=8)


class UpdateProfile(StrictModel):
    first_name: NameStr
    last_name: NameStr
    phone: PhoneStr


class VerifySignupOtpRequest(StrictModel):
    user: RegisterAccount
    otp: OtpCode


class ForgotPasswordEmailRequest(StrictModel):
    email: EmailStr


class VerifyResetOtpRequest(StrictModel):
    email: EmailStr
    otp: OtpCode


class ResetPasswordRequest(StrictModel):
    reset_token: ResetTokenStr
    new_password: PasswordStr


class LegacyRegisterOut(BaseModel):
    # Preserves capitalized "Message" key for legacy /auth_routes/register callers.
    Message: str


class OtpSentOut(BaseModel):
    message: str
    expires_in: int
    resend_cooldown: int


class OtpVerifiedOut(BaseModel):
    message: str
    reset_token: str


class LoginOut(BaseModel):
    message: str
    name: str
    role: UserRole


class ProfileSummaryOut(BaseModel):
    first_name: str
    last_name: str
    email: str
    phone: str


class UserProfileOut(ProfileSummaryOut):
    role: UserRole


class ProfileUpdateOut(BaseModel):
    message: str
    profile: ProfileSummaryOut
