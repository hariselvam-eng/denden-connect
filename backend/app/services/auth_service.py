
from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    create_access_token,
    create_refresh_token,
    get_refresh_token_expiry,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.models import RefreshToken, User
from app.schemas.auth import TokenResponse

# A fixed-cost password verification path for nonexistent accounts. This is
# generated once per process (salted hash) and never used to authenticate.
_DUMMY_PASSWORD_HASH = hash_password("dummy-login-verification-only")


# --------------------------------------------------
# Authentication service exceptions
# --------------------------------------------------

class AuthServiceError(Exception):
    """Base exception for authentication service errors."""


class AccountAlreadyExistsError(AuthServiceError):
    pass


class InvalidCredentialsError(AuthServiceError):
    pass


class InvalidRefreshTokenError(AuthServiceError):
    pass


# --------------------------------------------------
# Token helpers
# --------------------------------------------------

async def _issue_token_pair(
    session: AsyncSession,
    user: User,
) -> TokenResponse:
    access_token = create_access_token(user.id)
    refresh_token = create_refresh_token()

    refresh_record = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=get_refresh_token_expiry(),
    )

    session.add(refresh_record)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
    )


# --------------------------------------------------
# Registration
# --------------------------------------------------

async def register_user(
    session: AsyncSession,
    username: str,
    email: str,
    password: str,
) -> tuple[User, TokenResponse]:

    normalized_username = username.strip().lower()
    normalized_email = str(email).strip().lower()

    existing_user = await session.scalar(
        select(User).where(
            or_(
                func.lower(User.username) == normalized_username,
                func.lower(User.email) == normalized_email,
            )
        )
    )

    if existing_user:
        raise AccountAlreadyExistsError(
            "Username or email is already registered."
        )

    user = User(
        username=normalized_username,
        email=normalized_email,
        hashed_password=hash_password(password),
    )

    try:
        session.add(user)
        await session.flush()

        tokens = await _issue_token_pair(session, user)

        await session.commit()
        await session.refresh(user)

        return user, tokens

    except IntegrityError as exc:
        await session.rollback()
        raise AccountAlreadyExistsError(
            "Username or email is already registered."
        ) from exc

    except Exception:
        await session.rollback()
        raise


# --------------------------------------------------
# Login
# --------------------------------------------------

async def authenticate_user(
    session: AsyncSession,
    identifier: str,
    password: str,
) -> tuple[User, TokenResponse]:

    normalized_identifier = identifier.strip().lower()

    user = await session.scalar(
        select(User).where(
            or_(
                func.lower(User.username) == normalized_identifier,
                func.lower(User.email) == normalized_identifier,
            )
        )
    )

    # Perform password-hash verification in both branches to reduce account
    # enumeration through response-time differences.
    stored_hash = (
        user.hashed_password
        if user is not None
        else _DUMMY_PASSWORD_HASH
    )
    password_matches = verify_password(password, stored_hash)

    if user is None or not password_matches or not user.is_active:
        raise InvalidCredentialsError(
            "Invalid username/email or password."
        )

    tokens = await _issue_token_pair(session, user)

    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    return user, tokens


# --------------------------------------------------
# Refresh token rotation
# --------------------------------------------------

async def rotate_refresh_token(
    session: AsyncSession,
    raw_refresh_token: str,
) -> TokenResponse:

    token_hash = hash_refresh_token(raw_refresh_token)

    # Lock this token row to prevent concurrent successful rotations.
    result = await session.execute(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )

    stored_token = result.scalar_one_or_none()

    if stored_token is None:
        raise InvalidRefreshTokenError(
            "Invalid or expired refresh token."
        )

    now = datetime.now(timezone.utc)

    if stored_token.revoked_at is not None:
        # A previously rotated token is being reused.
        # Revoke every active refresh token for this user.
        await session.execute(
            select(RefreshToken)
            .where(
                RefreshToken.user_id == stored_token.user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .with_for_update()
        )

        await session.execute(
            RefreshToken.__table__.update()
            .where(
                RefreshToken.user_id == stored_token.user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

        await session.commit()

        raise InvalidRefreshTokenError(
            "Refresh token reuse detected. Please log in again."
        )

    if stored_token.expires_at <= now:
        stored_token.revoked_at = now
        await session.commit()

        raise InvalidRefreshTokenError(
            "Invalid or expired refresh token."
        )

    user = await session.get(User, stored_token.user_id)

    if user is None or not user.is_active:
        stored_token.revoked_at = now
        await session.commit()

        raise InvalidRefreshTokenError(
            "Invalid or expired refresh token."
        )

    # Revoke the old token and create a replacement in one transaction.
    stored_token.revoked_at = now

    tokens = await _issue_token_pair(session, user)

    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    return tokens


# --------------------------------------------------
# Logout
# --------------------------------------------------

async def revoke_refresh_token(
    session: AsyncSession,
    raw_refresh_token: str,
) -> None:

    token_hash = hash_refresh_token(raw_refresh_token)

    stored_token = await session.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash
        )
    )

    # Logout is idempotent: an unknown token is already unusable.
    if stored_token is None or stored_token.revoked_at is not None:
        return

    stored_token.revoked_at = datetime.now(timezone.utc)

    try:
        await session.commit()
    except Exception:
        await session.rollback()
        raise
