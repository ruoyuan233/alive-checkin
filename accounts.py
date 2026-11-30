"""Username/password accounts and server-side login sessions."""
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
import threading
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import Base, engine, get_db

COOKIE = 'alive_session'
SESSION_SECONDS = 14 * 24 * 3600
ITERATIONS = 600_000
router = APIRouter(prefix='/auth', tags=['accounts'])


def utcnow():
    return datetime.now(timezone.utc)


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    username = Column(String(32), unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class LoginSession(Base):
    __tablename__ = 'login_sessions'
    token_hash = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)


def initialize_database():
    """Create an account-only schema; never reset an existing account database."""
    Base.metadata.create_all(engine)


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), ITERATIONS).hex()
    return f'pbkdf2_sha256${ITERATIONS}${salt}${digest}'


def verify_password(password, encoded):
    try:
        algorithm, iterations, salt, digest = encoded.split('$')
        if algorithm != 'pbkdf2_sha256' or int(iterations) != ITERATIONS:
            return False
        actual = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), int(iterations)).hex()
        return hmac.compare_digest(actual, digest)
    except (ValueError, AttributeError):
        return False


DUMMY_PASSWORD = hash_password(secrets.token_urlsafe(24))


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def require_same_origin(request: Request):
    if request.headers.get('x-requested-with') != 'AliveCheckin':
        raise HTTPException(403, '请从本站页面提交请求。')
    origin = request.headers.get('origin')
    if origin and (urlsplit(origin).scheme, urlsplit(origin).netloc) != (request.url.scheme, request.url.netloc):
        raise HTTPException(403, '不允许跨站请求。')
    if request.headers.get('sec-fetch-site') == 'cross-site':
        raise HTTPException(403, '不允许跨站请求。')


_attempts = defaultdict(deque)
_attempt_lock = threading.Lock()


def throttle(request: Request):
    ip = request.client.host if request.client else 'unknown'
    now = time.monotonic()
    with _attempt_lock:
        # Expire idle buckets as well as entries for the active client.
        for key in list(_attempts):
            while _attempts[key] and _attempts[key][0] < now - 60:
                _attempts[key].popleft()
            if not _attempts[key]:
                del _attempts[key]
        attempts = _attempts[ip]
        if len(attempts) >= 20:
            raise HTTPException(429, '尝试过于频繁，请一分钟后重试。', headers={'Retry-After': '60'})
        attempts.append(now)


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE, '')
    session = db.get(LoginSession, token_hash(token)) if token else None
    if session is None or aware(session.expires_at) <= utcnow():
        raise HTTPException(401, '请先登录。')
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        require_same_origin(request)
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(401, '请先登录。')
    return user


class Credentials(BaseModel):
    model_config = ConfigDict(extra='forbid')
    username: str = Field(min_length=3, max_length=32, pattern=r'^[\w.-]+$')
    password: str = Field(min_length=8, max_length=128)

    @field_validator('username')
    @classmethod
    def normalize_username(cls, value):
        return value.casefold()


def start_session(request, response, db, user):
    previous = request.cookies.get(COOKIE)
    if previous:
        db.query(LoginSession).filter(LoginSession.token_hash == token_hash(previous)).delete()
    db.query(LoginSession).filter(LoginSession.expires_at <= utcnow()).delete()
    token = secrets.token_urlsafe(48)
    db.add(LoginSession(token_hash=token_hash(token), user_id=user.id,
                        expires_at=utcnow() + timedelta(seconds=SESSION_SECONDS)))
    db.commit()
    response.set_cookie(COOKIE, token, httponly=True, secure=request.url.scheme == 'https',
                        samesite='lax', max_age=SESSION_SECONDS, path=request.scope.get('root_path') or '/')
    response.headers['Cache-Control'] = 'no-store'
    return {'username': user.username}


@router.post('/register', status_code=201)
def register(payload: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    require_same_origin(request)
    throttle(request)
    password = hash_password(payload.password)
    try:
        user = User(username=payload.username, password_hash=password)
        db.add(user)
        db.flush()
        return start_session(request, response, db, user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, '用户名已被使用。')


@router.post('/login')
def login(payload: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    require_same_origin(request)
    throttle(request)
    user = db.query(User).filter(User.username == payload.username).first()
    valid = verify_password(payload.password, user.password_hash if user and user.password_hash else DUMMY_PASSWORD)
    if not user or not user.password_hash or not valid:
        raise HTTPException(401, '用户名或密码不正确。')
    return start_session(request, response, db, user)


@router.get('/me')
def me(response: Response, user: User = Depends(current_user)):
    response.headers['Cache-Control'] = 'no-store'
    return {'username': user.username}


@router.post('/logout')
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    require_same_origin(request)
    token = request.cookies.get(COOKIE)
    if token:
        db.query(LoginSession).filter(LoginSession.token_hash == token_hash(token)).delete()
        db.commit()
    response.delete_cookie(COOKIE, path=request.scope.get('root_path') or '/', httponly=True,
                           secure=request.url.scheme == 'https', samesite='lax')
    response.headers['Cache-Control'] = 'no-store'
    return {'ok': True}
