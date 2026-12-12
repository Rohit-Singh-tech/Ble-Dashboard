from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class UserRegister(BaseModel):
    username: Optional[str] = Field(default=None, min_length=2, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=8)


class GoogleLoginRequest(BaseModel):
    credential: Optional[str] = None
    access_token: Optional[str] = None


class UserLogin(BaseModel):
    identifier: str  # email or username
    password: str


class UserOut(BaseModel):
    id: Optional[str] = None
    user_id: str
    username: str
    email: EmailStr
    is_active: bool
    is_verified: bool
    is_superuser: bool
    verification_sent_at: Optional[str] = None
    created_at: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(..., min_length=8)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class VerifyResetOtpRequest(BaseModel):
    email: EmailStr
    otp: str = Field(..., min_length=6, max_length=6)


class VerifySignupOtpRequest(VerifyResetOtpRequest):
    pass


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(..., min_length=8)
