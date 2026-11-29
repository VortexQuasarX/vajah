import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_current_session, get_current_user, hash_password, verify_password
from app.config import settings
from app import login_throttle
from app.database import get_db
from app.password_policy import validate_password
from app.models import AuthSession, User
from app.schemas import LoginRequest, SignupRequest, TokenResponse, UserOut
from app.services import session_service as sessions

router = APIRouter(prefix="/api/auth", tags=["auth"])

COOKIE_PATH = "/api/auth"  # the refresh cookie is only ever sent to the auth endpoints


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        role=user.role,
        full_name=user.full_name,
        district=user.district,
        email=user.email,
        professional_id=user.professional_id,
    )


def _set_refresh_cookie(response: Response, token: str, session: AuthSession) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=token,
        max_age=sessions.cookie_max_age(session),
        httponly=True,  # not readable by scripts running on the page
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
    )


def _require_allowed_origin(request: Request) -> None:
    """Cookie-authenticated endpoints refuse requests that a browser says came from another website."""
    origin = request.headers.get("origin")
    if origin is None:
        return
    allowed = {o.strip() for o in settings.cors_origins.split(",") if o.strip()}
    if origin not in allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Request origin not allowed")


def _start_session(db: Session, user: User, request: Request, response: Response) -> TokenResponse:
    session, refresh_token = sessions.create_session(db, user, request)
    _set_refresh_cookie(response, refresh_token, session)
    return TokenResponse(access_token=create_access_token(user, session.id), user=_user_out(user))


@router.post("/signup", response_model=TokenResponse)
def signup(body: SignupRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    clean_username = body.username.strip().lower()
    if not clean_username or len(clean_username) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username must be at least 3 characters long",
        )
    problem = validate_password(
        body.password,
        username=clean_username,
        other_words=[body.full_name],
        email=body.email,
    )
    if problem:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=problem)

    if body.role != "user":
        expected = settings.privileged_signup_code
        provided = body.invite_code or ""
        if not expected or not secrets.compare_digest(provided.encode(), expected.encode()):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="A valid invitation code is required to register as a doctor or health worker",
            )

    existing = db.query(User).filter(User.username == clean_username).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already taken",
        )

    user = User(
        username=clean_username,
        password_hash=hash_password(body.password),
        role=body.role,
        full_name=body.full_name.strip() or clean_username,
        district=body.district.strip() or "Tamil Nadu",
        email=body.email.strip() if body.email else None,
        professional_id=body.professional_id.strip() if body.professional_id else None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    return _start_session(db, user, request, response)


# Verified against when the username is unknown, so a wrong username and a wrong password take equally long.
_DUMMY_HASH = hash_password("not-a-real-password-just-for-timing")


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    username = body.username.strip().lower()
    client = request.client.host if request.client else "unknown"

    wait = login_throttle.seconds_until_allowed(username, client)
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed sign-in attempts. Please try again in {max(1, -(-wait // 60))} minute(s).",
            headers={"Retry-After": str(wait)},
        )

    user = db.query(User).filter(User.username == username).first()
    password_ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not password_ok:
        login_throttle.record_failure(username, client)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    login_throttle.record_success(username, client)
    return _start_session(db, user, request, response)


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return _user_out(current_user)


@router.post("/refresh", response_model=TokenResponse)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    """Trade the refresh cookie for a new short-lived access token (and a rotated refresh cookie)."""
    _require_allowed_origin(request)
    token = request.cookies.get(settings.refresh_cookie_name)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")
    try:
        session, new_token = sessions.rotate_refresh_token(db, token)
    except HTTPException:
        _clear_refresh_cookie(response)
        raise
    user = db.query(User).filter(User.id == session.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    if new_token is not None:
        _set_refresh_cookie(response, new_token, session)
    return TokenResponse(access_token=create_access_token(user, session.id), user=_user_out(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """End this browser session: its access and refresh tokens stop working immediately."""
    _require_allowed_origin(request)
    token = request.cookies.get(settings.refresh_cookie_name)
    if token:
        h = sessions.hash_token(token)
        session = (
            db.query(AuthSession)
            .filter((AuthSession.refresh_hash == h) | (AuthSession.prev_refresh_hash == h))
            .first()
        )
        if session:
            sessions.revoke_session(db, session, "logout")
    _clear_refresh_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/logout-all")
def logout_all(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Sign this account out everywhere (every browser and device)."""
    count = sessions.revoke_all_for_user(db, current_user.id)
    _clear_refresh_cookie(response)
    return {"sessions_ended": count}
