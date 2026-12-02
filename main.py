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
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, EmailStr, Field, ValidationError, field_validator
from python_multipart.exceptions import MultipartParseError
from sqlalchemy import Column, Integer, DateTime, String, Float, ForeignKey, UniqueConstraint, LargeBinary, Text, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, deferred
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from database import Base, engine, SessionLocal, get_db
from accounts import User, current_user, initialize_database, router as accounts_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)
DEFAULT_TIMEOUT_HOURS = 72.0
MAX_ATTACHMENTS = 5
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_SETTINGS_UPLOAD_BYTES = MAX_ATTACHMENT_BYTES + 1024 * 1024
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


class ReminderEmail(Base):
    __tablename__ = 'reminder_emails'
    settings_id = Column(Integer, ForeignKey('settings.id'), primary_key=True)
    subject = Column(String(200), nullable=True)
    body = Column(Text, nullable=True)


class ReminderAttachment(Base):
    __tablename__ = 'reminder_attachments'
    id = Column(Integer, primary_key=True)
    settings_id = Column(Integer, ForeignKey('settings.id'), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    content = deferred(Column(LargeBinary, nullable=False))
    __table_args__ = {'sqlite_autoincrement': True}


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
    email_subject: Optional[str] = Field(default=None, max_length=200)
    email_body: Optional[str] = Field(default=None, max_length=20000)

    @field_validator('email_subject')
    @classmethod
    def validate_subject(cls, value: Optional[str]) -> Optional[str]:
        if value and any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError('Email subject must be a single line')
        return (value or '').strip() or None


class SettingsUpload(SettingsIn):
    remove_attachment_ids: list[int] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)


class AttachmentOut(BaseModel):
    id: int
    filename: str
    size_bytes: int


class SettingsOut(BaseModel):
    contact_email: Optional[EmailStr] = None
    timeout_hours: float
    email_subject: Optional[str] = None
    email_body: Optional[str] = None
    attachments: list[AttachmentOut] = Field(default_factory=list)


def send_email_qq(
    to_email: str,
    subject: str,
    body: str,
    attachments: list[tuple[str, bytes]],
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

    for filename, content in attachments:
        msg.add_attachment(
            content,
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
        db.flush()
    except IntegrityError:
        db.rollback()
        return {**result, 'notified': False, 'reason': 'already_notified_for_this_checkin', 'last_checkin_id': last.id}
    reminder = db.get(ReminderEmail, settings.id)
    subject = (reminder.subject if reminder else None) or 'Alive Checkin: timeout triggered'
    body = (reminder.body if reminder else None) or (
        f'User has not checked in for {hours:.1f} hours.\n'
        f'Last checkin (UTC): {last_time.isoformat()}\n'
        f'Timeout threshold: {timeout_hours:.1f} hours\n'
    )
    attachments = db.query(ReminderAttachment.filename, ReminderAttachment.content).filter_by(
        settings_id=settings.id,
    ).order_by(ReminderAttachment.id).all()
    db.commit()
    try:
        send_email_qq(str(settings.contact_email), subject, body,
                      [(filename, content) for filename, content in attachments])
    except Exception as error:
        # A failed delivery must not permanently suppress this user's reminder.
        db.delete(notification)
        db.commit()
        logger.error('Reminder delivery failed for user_id=%s (%s)', user_id, type(error).__name__)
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
reminder_limits = {
    'max_attachments': MAX_ATTACHMENTS,
    'max_attachment_bytes': MAX_ATTACHMENT_BYTES,
    'max_attachment_mib': MAX_ATTACHMENT_BYTES // (1024 * 1024),
}


@app.middleware('http')
async def private_api_responses(request, call_next):
    response = await call_next(request)
    if response.headers.get('content-type', '').startswith('application/json'):
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.get('/', response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request, 'index.html', reminder_limits.copy())


@app.get('/checkin_page', response_class=HTMLResponse)
def checkin_page(request: Request):
    return templates.TemplateResponse(request, 'checkin.html', reminder_limits.copy())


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


def settings_response(db: Session, settings: Optional[Settings]) -> SettingsOut:
    if settings is None:
        return SettingsOut(timeout_hours=DEFAULT_TIMEOUT_HOURS)
    reminder = db.get(ReminderEmail, settings.id)
    files = db.query(ReminderAttachment).filter_by(settings_id=settings.id).order_by(ReminderAttachment.id).all()
    return SettingsOut(
        contact_email=settings.contact_email,
        timeout_hours=get_timeout_hours(settings),
        email_subject=reminder.subject if reminder else None,
        email_body=reminder.body if reminder else None,
        attachments=[AttachmentOut(id=file.id, filename=file.filename, size_bytes=file.size_bytes) for file in files],
    )


def save_settings(db: Session, user_id: int, payload: SettingsIn,
                  attachments: tuple[tuple[str, bytes], ...] = (),
                  remove_attachment_ids: tuple[int, ...] = ()) -> SettingsOut:
    # Serialize settings writes so simultaneous uploads share the same limits.
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(text('BEGIN IMMEDIATE'))
    else:
        db.query(User.id).filter_by(id=user_id).with_for_update().one()
    settings = db.query(Settings).filter_by(user_id=user_id).first()
    if settings is None:
        settings = Settings(user_id=user_id)
        db.add(settings)
        db.flush()
    multipart = isinstance(payload, SettingsUpload)
    if not multipart or 'contact_email' in payload.model_fields_set:
        settings.contact_email = str(payload.contact_email) if payload.contact_email else None
    if not multipart or 'timeout_hours' in payload.model_fields_set:
        settings.timeout_hours = payload.timeout_hours

    subject_updated = 'email_subject' in payload.model_fields_set
    body_updated = 'email_body' in payload.model_fields_set
    if subject_updated or body_updated:
        reminder = db.get(ReminderEmail, settings.id)
        if reminder is None:
            reminder = ReminderEmail(settings_id=settings.id)
            db.add(reminder)
        if subject_updated:
            reminder.subject = payload.email_subject
        if body_updated:
            body = payload.email_body
            reminder.body = body if body and body.strip() else None

    if attachments or remove_attachment_ids:
        existing = db.query(ReminderAttachment).filter_by(settings_id=settings.id).all()
        kept = [file for file in existing if file.id not in remove_attachment_ids]
        if len(kept) + len(attachments) > MAX_ATTACHMENTS:
            raise HTTPException(422, 'too_many_attachments')
        total_size = sum(file.size_bytes for file in kept) + sum(len(data) for _, data in attachments)
        if total_size > MAX_ATTACHMENT_BYTES:
            raise HTTPException(413, 'attachments_too_large')
        for file in existing:
            if file.id in remove_attachment_ids:
                db.delete(file)
        db.add_all([
            ReminderAttachment(settings_id=settings.id, filename=name, size_bytes=len(data), content=data)
            for name, data in attachments
        ])

    try:
        db.flush()
        result = settings_response(db, settings)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, '设置刚被更新，请重新读取后重试。')
    return result


@app.get('/settings', response_model=SettingsOut)
def get_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return settings_response(db, db.query(Settings).filter_by(user_id=user.id).first())


@app.post('/settings', response_model=SettingsOut)
def set_settings(payload: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return save_settings(db, user.id, payload)


class SettingsUploadTooLarge(MultiPartException):
    pass


@app.put('/settings', response_model=SettingsOut)
async def set_settings_with_attachments(request: Request, user: User = Depends(current_user),
                                        db: Session = Depends(get_db)):
    content_type = request.headers.get('content-type', '').split(';', 1)[0].strip().lower()
    if content_type != 'multipart/form-data':
        raise HTTPException(415, 'expected_multipart_form')

    async def upload_stream():
        received = 0
        try:
            async for chunk in request.stream():
                received += len(chunk)
                if received > MAX_SETTINGS_UPLOAD_BYTES:
                    raise SettingsUploadTooLarge('Settings upload is too large')
                yield chunk
        except ClientDisconnect as error:
            raise MultiPartException('Settings upload was interrupted') from error

    try:
        form = await MultiPartParser(request.headers, upload_stream(), max_files=MAX_ATTACHMENTS, max_fields=1).parse()
    except SettingsUploadTooLarge as error:
        raise HTTPException(413, 'attachments_too_large') from error
    except (MultiPartException, MultipartParseError) as error:
        raise HTTPException(422, 'invalid_attachment_upload') from error

    attachments = []
    try:
        raw_settings = form.get('settings')
        if not isinstance(raw_settings, str):
            raise HTTPException(422, 'invalid_reminder_settings')
        try:
            payload = SettingsUpload.model_validate_json(raw_settings)
        except ValidationError as error:
            raise HTTPException(422, 'invalid_reminder_settings') from error

        files = form.getlist('attachments')
        if len(files) + 1 != len(form.multi_items()):
            raise HTTPException(422, 'invalid_attachment_upload')
        for file in files:
            if not isinstance(file, UploadFile):
                raise HTTPException(422, 'invalid_attachment_upload')
            filename = (file.filename or '').replace('\\', '/').rsplit('/', 1)[-1].strip()
            if (filename in {'', '.', '..'} or len(filename) > 255
                    or any(ord(char) < 32 or ord(char) == 127 for char in filename)):
                raise HTTPException(422, 'invalid_attachment_filename')
            attachments.append((filename, await file.read()))
    finally:
        await form.close()

    return await run_in_threadpool(
        save_settings, db, user.id, payload, tuple(attachments), tuple(payload.remove_attachment_ids),
    )


@app.post('/scan_and_notify')
def scan_and_notify(user: User = Depends(current_user), db: Session = Depends(get_db)):
    result = scan_and_notify_logic(db, user.id)
    if not result.get('ok'):
        raise HTTPException(500, detail=result)
    return result
