from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from email.message import EmailMessage
import logging
import os
import smtplib
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import Column, Integer, DateTime, String, Float, ForeignKey, UniqueConstraint
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import Base, engine, SessionLocal, get_db
from accounts import User, current_user, initialize_database, router as accounts_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)
DEFAULT_TIMEOUT_HOURS = 72.0
SCAN_INTERVAL_SECONDS = max(10, int(os.getenv('SCAN_INTERVAL_SECONDS', '600')))


def now_utc():
    return datetime.now(timezone.utc)


def ensure_utc_aware(dt):
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def get_timeout_hours(settings):
    return float(settings.timeout_hours) if settings and settings.timeout_hours and settings.timeout_hours > 0 else DEFAULT_TIMEOUT_HOURS


class Checkin(Base):
    __tablename__ = 'checkins'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    time = Column(DateTime(timezone=True), nullable=False)


class Settings(Base):
    __tablename__ = 'settings'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False, unique=True, index=True)
    contact_email = Column(String, nullable=True)
    timeout_hours = Column(Float, nullable=True)


class Notification(Base):
    __tablename__ = 'notifications'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False, index=True)
    checkin_id = Column(Integer, nullable=False)
    notified_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (UniqueConstraint('checkin_id', name='uq_notifications_checkin_id'),)


initialize_database()


class SettingsIn(BaseModel):
    contact_email: Optional[EmailStr] = None
    timeout_hours: float = Field(default=DEFAULT_TIMEOUT_HOURS, gt=0, le=8760, allow_inf_nan=False)


class SettingsOut(BaseModel):
    contact_email: Optional[EmailStr] = None
    timeout_hours: float


def send_email_qq(
    to_email: str,
    subject: str,
    body: str,
    attachment_path: Optional[str] = None,
) -> None:
    smtp_user = os.getenv("QQ_SMTP_USER")
    smtp_pass = os.getenv("QQ_SMTP_PASS")
    smtp_host = os.getenv("QQ_SMTP_HOST", "smtp.qq.com")

    if not smtp_user or not smtp_pass:
        raise RuntimeError("QQ SMTP env not set: need QQ_SMTP_USER / QQ_SMTP_PASS")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp_user
    msg["To"] = to_email
    msg.set_content(body)

    if attachment_path:
        with open(attachment_path, "rb") as f:
            data = f.read()
        filename = os.path.basename(attachment_path)
        msg.add_attachment(
            data,
            maintype="application",
            subtype="octet-stream",
            filename=filename,
        )

    try:
        with smtplib.SMTP_SSL(smtp_host, 465, timeout=20) as server:
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
            return
    except Exception:
        pass

    with smtplib.SMTP(smtp_host, 587, timeout=20) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)


def scan_and_notify_logic(db: Session, user_id: int):
    settings = db.query(Settings).filter(Settings.user_id == user_id).first()
    if not settings or not settings.contact_email:
        return {'ok': False, 'error': 'contact_email not set. POST /settings first'}
    last = db.query(Checkin).filter(Checkin.user_id == user_id).order_by(Checkin.id.desc()).first()
    if not last:
        return {'ok': False, 'error': 'no checkin yet'}
    timeout_hours = get_timeout_hours(settings)
    last_time = ensure_utc_aware(last.time)
    hours = (now_utc() - last_time).total_seconds() / 3600.0
    result = {'ok': True, 'timeout': hours > timeout_hours, 'hours_since_checkin': hours, 'timeout_hours': timeout_hours}
    if hours <= timeout_hours:
        return result
    notification = Notification(user_id=user_id, checkin_id=last.id, notified_at=now_utc())
    db.add(notification)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {**result, 'notified': False, 'reason': 'already_notified_for_this_checkin', 'last_checkin_id': last.id}
    try:
        send_email_qq(str(settings.contact_email), 'Alive Checkin: timeout triggered',
                      f'User has not checked in for {hours:.1f} hours.\n'
                      f'Last checkin (UTC): {last_time.isoformat()}\n'
                      f'Timeout threshold: {timeout_hours:.1f} hours\n')
    except Exception:
        # A failed delivery must not permanently suppress this user's reminder.
        db.delete(notification)
        db.commit()
        logger.exception('Reminder delivery failed for user_id=%s', user_id)
        return {'ok': False, 'error': 'email_send_failed', 'last_checkin_id': last.id}
    logger.info('Reminder delivered for user_id=%s checkin_id=%s', user_id, last.id)
    return {**result, 'notified': True, 'notified_email': settings.contact_email, 'last_checkin_id': last.id}


def scan_all_users():
    # Independent sessions keep one user's failure from aborting everyone else's scan.
    with SessionLocal() as db:
        ids = [row[0] for row in db.query(User.id).all()]
    for user_id in ids:
        try:
            with SessionLocal() as db:
                scan_and_notify_logic(db, user_id)
        except Exception:
            logger.exception('Scan failed for user_id=%s', user_id)


async def auto_scan_loop():
    await asyncio.sleep(1)
    while True:
        await asyncio.to_thread(scan_all_users)
        await asyncio.sleep(SCAN_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(auto_scan_loop()) if os.getenv('ENABLE_AUTO_SCAN', '1') != '0' else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(lifespan=lifespan)
app.include_router(accounts_router)
templates = Jinja2Templates(directory='templates')
app.mount('/static', StaticFiles(directory='static'), name='static')


@app.middleware('http')
async def private_api_responses(request, call_next):
    response = await call_next(request)
    if response.headers.get('content-type', '').startswith('application/json'):
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.get('/', response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request, 'index.html')


@app.get('/checkin_page', response_class=HTMLResponse)
def checkin_page(request: Request):
    return templates.TemplateResponse(request, 'checkin.html')


@app.post('/checkin')
def checkin(user: User = Depends(current_user), db: Session = Depends(get_db)):
    record = Checkin(user_id=user.id, time=now_utc())
    db.add(record)
    db.commit()
    return {'message': 'checkin success', 'time': ensure_utc_aware(record.time).isoformat(), 'id': record.id}


@app.get('/status')
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    settings = db.query(Settings).filter(Settings.user_id == user.id).first()
    timeout_hours = get_timeout_hours(settings)
    last = db.query(Checkin).filter(Checkin.user_id == user.id).order_by(Checkin.id.desc()).first()
    if not last:
        return {'last_checkin': None, 'timeout': False, 'timeout_hours': timeout_hours}
    last_time = ensure_utc_aware(last.time)
    hours = (now_utc() - last_time).total_seconds() / 3600.0
    return {'last_checkin': last_time.isoformat(), 'last_checkin_id': last.id,
            'hours_since_checkin': hours, 'timeout': hours > timeout_hours, 'timeout_hours': timeout_hours}


@app.get('/settings', response_model=SettingsOut)
def get_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    settings = db.query(Settings).filter(Settings.user_id == user.id).first()
    return SettingsOut(contact_email=settings.contact_email if settings else None,
                       timeout_hours=get_timeout_hours(settings))


@app.post('/settings', response_model=SettingsOut)
def set_settings(payload: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    settings = db.query(Settings).filter(Settings.user_id == user.id).first()
    if settings is None:
        settings = Settings(user_id=user.id)
        db.add(settings)
    settings.contact_email = str(payload.contact_email) if payload.contact_email else None
    settings.timeout_hours = payload.timeout_hours
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, '设置刚被更新，请重新读取后重试。')
    return SettingsOut(contact_email=settings.contact_email, timeout_hours=settings.timeout_hours)


@app.post('/scan_and_notify')
def scan_and_notify(user: User = Depends(current_user), db: Session = Depends(get_db)):
    result = scan_and_notify_logic(db, user.id)
    if not result.get('ok'):
        raise HTTPException(500, detail=result)
    return result
