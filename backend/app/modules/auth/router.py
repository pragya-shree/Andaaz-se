"""Authentication endpoints: local JWT auth, current user profile, and gated dev bootstrap."""

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.rate_limit import enforce_rate_limit, extract_client_ip
from app.models.domain import Family, FamilyMembership, User
from app.models.enums import FamilyRole
from app.modules.auth.dependencies import get_current_user
from app.modules.auth.jwt import LocalJwtError, create_access_token
from app.modules.auth.password import (
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyFamilyRepository,
    SQLAlchemyUserRepository,
)
from app.schemas.auth import (
    AuthTokenResponse,
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
)
from app.schemas.family import FamilyResponse
from app.schemas.user import UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])

_DEV_DEMO_EMAIL = "kamla.mehta@example.com"
_DEV_DEMO_NAME = "Kamla Mehta (Dadi)"
_DEV_DEMO_LANGUAGE = "Hindi"
_DEV_DEMO_FAMILY_NAME = "Mehta Parivaar Kitchen"
_DEV_DEMO_RELATION = "Grandmother"


class DevBootstrapResponse(BaseModel):
    user: UserResponse
    families: list[FamilyResponse]
    auth_mode: str = "development-header"
    dev_auth_header: str = "X-Dev-User-Id"


class AuthMeResponse(BaseModel):
    user: UserResponse
    auth_mode: str


def _ensure_local_jwt_ready(settings: Settings) -> None:
    if not settings.local_jwt_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email/password JWT authentication is not configured on this server.",
        )


def _issue_token_response(user: User, settings: Settings) -> AuthTokenResponse:
    try:
        token, expires_in = create_access_token(user, settings)
    except LocalJwtError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return AuthTokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        auth_mode="local",
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account with email and password",
    description="Creates a persisted user with an Argon2id password hash and returns a JWT access token.",
)
def register_user(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    enforce_rate_limit(
        scope="auth_register",
        subject_key=f"ip:{extract_client_ip(request)}",
        limit=settings.rate_limit_auth_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    _ensure_local_jwt_ready(settings)

    user_repo = SQLAlchemyUserRepository(db)
    if user_repo.get_by_email(payload.email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    new_user = User(
        name=payload.name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        preferred_language=payload.preferred_language,
    )
    user_repo.add(new_user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc
    db.refresh(new_user)
    return _issue_token_response(new_user, settings)


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Authenticate with email and password",
    description="Verifies Argon2id credentials and returns a signed HS256 JWT access token.",
)
def login_user(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        scope="auth_login_ip",
        subject_key=f"ip:{client_ip}",
        limit=settings.rate_limit_auth_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    email_hash = hashlib.sha256(payload.email.encode("utf-8")).hexdigest()[:24]
    enforce_rate_limit(
        scope="auth_login_email",
        subject_key=f"email:{email_hash}",
        limit=settings.rate_limit_auth_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    _ensure_local_jwt_ready(settings)

    user_repo = SQLAlchemyUserRepository(db)
    user = user_repo.get_by_email(payload.email)
    verified = verify_password(payload.password, user.password_hash if user else None)
    if user is None or not verified or not user.password_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        user_repo.update(user)
        db.commit()
        db.refresh(user)

    return _issue_token_response(user, settings)


@router.post(
    "/change-password",
    response_model=AuthTokenResponse,
    summary="Change authenticated user's password",
    description=(
        "Verifies the current password, updates the Argon2id hash, increments token_version to "
        "revoke prior JWTs, and returns a fresh access token."
    ),
)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthTokenResponse:
    enforce_rate_limit(
        scope="auth_change_password",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.rate_limit_auth_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    _ensure_local_jwt_ready(settings)

    if not current_user.password_hash:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password changes are only supported for email/password accounts.",
        )

    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
        )

    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from your current password.",
        )

    current_user.password_hash = hash_password(payload.new_password)
    current_user.token_version += 1
    SQLAlchemyUserRepository(db).update(current_user)
    db.commit()
    db.refresh(current_user)
    return _issue_token_response(current_user, settings)


@router.get(
    "/me",
    response_model=AuthMeResponse,
    summary="Get authenticated user profile",
    description="Returns the persisted application user resolved from local JWT, Cognito JWT, or dev auth.",
)
def read_current_user(
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    enforce_rate_limit(
        scope="auth_me",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.rate_limit_auth_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    if current_user.cognito_sub:
        mode = "cognito"
    elif current_user.password_hash:
        mode = "local"
    elif settings.dev_auth_allowed:
        mode = "development"
    else:
        mode = "local"
    return AuthMeResponse(
        user=UserResponse.model_validate(current_user),
        auth_mode=mode,
    )


@router.post(
    "/dev-bootstrap",
    response_model=DevBootstrapResponse,
    summary="Bootstrap fixed local development user (development only)",
    description=(
        "Finds or creates a single fixed local demo user and initial family space when "
        "APP_ENV=development and enable_dev_auth=True. Disabled outside development."
    ),
)
def bootstrap_dev_user(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DevBootstrapResponse:
    if not settings.dev_auth_allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Development bootstrap is disabled outside development environments.",
        )

    enforce_rate_limit(
        scope="auth_dev_bootstrap",
        subject_key=f"ip:{extract_client_ip(request)}",
        limit=settings.rate_limit_auth_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )

    user_repo = SQLAlchemyUserRepository(db)
    family_repo = SQLAlchemyFamilyRepository(db)

    user = user_repo.get_by_email(_DEV_DEMO_EMAIL)
    created_new_user = False
    if user is None:
        user = User(
            name=_DEV_DEMO_NAME,
            email=_DEV_DEMO_EMAIL,
            preferred_language=_DEV_DEMO_LANGUAGE,
        )
        user_repo.add(user)
        created_new_user = True

    families = family_repo.list_for_user(user.user_id)
    if not families:
        family = Family(
            family_name=_DEV_DEMO_FAMILY_NAME,
            owner_id=user.user_id,
            require_owner_approval=True,
        )
        family_repo.add(family)
        membership = FamilyMembership(
            family_id=family.family_id,
            user_id=user.user_id,
            role=FamilyRole.OWNER,
            relation=_DEV_DEMO_RELATION,
        )
        family_repo.add_membership(membership)
        db.commit()
        db.refresh(user)
        db.refresh(family)
        families = [family]
    elif created_new_user:
        db.commit()
        db.refresh(user)

    return DevBootstrapResponse(
        user=UserResponse.model_validate(user),
        families=[FamilyResponse.model_validate(item) for item in families],
    )
