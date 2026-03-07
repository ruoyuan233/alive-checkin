from __future__ import annotations

import os
import smtplib
import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional, Dict, Any, Generator

from fastapi import FastAPI, HTTPException, Depends, Header, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, EmailStr
from sqlalchemy import create_engine, Column, Integer, DateTime, String, Float, UniqueConstraint
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from email.message import EmailMessage

from dotenv import load_dotenv
load_dotenv()

# =========================
# Logging
# =========================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# =========================
# Config
# =========================
DEFAULT_TIMEOUT_HOURS = 72.0
SCAN_INTERVAL_SECONDS = int(os.getenv("SCAN_INTERVAL_SECONDS", "600"))
DB_URL = os.getenv("DB_URL", "sqlite:///./checkin.db")
API_KEY = os.getenv("API_KEY")

connect_args: dict = {}
if DB_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(DB_URL, connect_args=connect_args, future=True)
Base = declarative_base()
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)


# =========================
# Utils
# =========================
def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_timeout_hours(s: Optional["Settings"]) -> float:
    if s and s.timeout_hours and s.timeout_hours > 0:
        return float(s.timeout_hours)
    return DEFAULT_TIMEOUT_HOURS


# =========================
# DB Models
# =========================
class Checkin(Base):
    __tablename__ = "checkins"

    id = Column(Integer, primary_key=True)
    time = Column(DateTime(timezone=True), nullable=False)


class Settings(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True)
    contact_email = Column(String, nullable=True)
    timeout_hours = Column(Float, nullable=True)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True)
    checkin_id = Column(Integer, nullable=False)
    notified_at = Column(DateTime(timezone=True), nullable=False)

    __table_args__ = (UniqueConstraint("checkin_id", name="uq_notifications_checkin_id"),)


Base.metadata.create_all(engine)


# =========================
# FastAPI dependency: DB session
# =========================
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# =========================
# API Key Auth
# =========================
def verify_api_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    if not API_KEY:
        raise HTTPException(status_code=500, detail="API_KEY is not set on server")
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")


# =========================
# API Models
# =========================
class SettingsIn(BaseModel):
    contact_email: Optional[EmailStr] = None
    timeout_hours: Optional[float] = DEFAULT_TIMEOUT_HOURS


class SettingsOut(BaseModel):
    contact_email: Optional[EmailStr] = None
    timeout_hours: float


# =========================
# Email (QQ SMTP)
# =========================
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


# =========================
# Core Logic
# =========================
def scan_and_notify_logic(db: Session) -> Dict[str, Any]:
    s = db.query(Settings).first()
    if not s or not s.contact_email:
        return {"ok": False, "error": "contact_email not set. POST /settings first"}

    last = db.query(Checkin).order_by(Checkin.id.desc()).first()
    if not last:
        return {"ok": False, "error": "no checkin yet"}

    timeout_hours = get_timeout_hours(s)
    last_time = ensure_utc_aware(last.time)
    hours = (now_utc() - last_time).total_seconds() / 3600.0

    if hours <= timeout_hours:
        logger.info("scan finished: no timeout")
        return {"ok": True, "timeout": False, "hours_since_checkin": hours, "timeout_hours": timeout_hours}

    rec = Notification(checkin_id=last.id, notified_at=now_utc())
    db.add(rec)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        logger.info("notification already exists for checkin_id=%s", last.id)
        return {
            "ok": True,
            "timeout": True,
            "hours_since_checkin": hours,
            "timeout_hours": timeout_hours,
            "notified": False,
            "reason": "already_notified_for_this_checkin",
            "last_checkin_id": last.id,
        }

    try:
        subject = "Alive Checkin: timeout triggered"
        body = (
            f"User has not checked in for {hours:.1f} hours.\n"
            f"Last checkin (UTC): {last_time.isoformat()}\n"
            f"Last checkin id: {last.id}\n"
            f"Timeout threshold: {timeout_hours:.1f} hours\n"
        )

        send_email_qq(
            to_email=str(s.contact_email),
            subject=subject,
            body=body,
        )

        logger.info("timeout email sent to %s", s.contact_email)
        return {
            "ok": True,
            "timeout": True,
            "hours_since_checkin": hours,
            "timeout_hours": timeout_hours,
            "notified": True,
            "notified_email": s.contact_email,
            "last_checkin_id": last.id,
        }
    except Exception as e:
        logger.error("email send failed: %r", e)
        return {"ok": False, "error": f"email_send_failed: {repr(e)}", "last_checkin_id": last.id}


# =========================
# Background Auto Scan Loop
# =========================
async def _auto_scan_loop() -> None:
    await asyncio.sleep(1)
    while True:
        def _run_once():
            db = SessionLocal()
            try:
                logger.info("auto scan started")
                scan_and_notify_logic(db)
            finally:
                db.close()

        await asyncio.to_thread(_run_once)
        await asyncio.sleep(SCAN_INTERVAL_SECONDS)


auto_scan_task: Optional[asyncio.Task] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global auto_scan_task
    auto_scan_task = asyncio.create_task(_auto_scan_loop())
    try:
        yield
    finally:
        if auto_scan_task:
            auto_scan_task.cancel()
            try:
                await auto_scan_task
            except asyncio.CancelledError:
                pass


app = FastAPI(lifespan=lifespan)
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")


# =========================
# Routes
# =========================
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/checkin_page", response_class=HTMLResponse)
def checkin_page(request: Request):
    return templates.TemplateResponse("checkin.html", {"request": request})


@app.post("/checkin")
def checkin(
    db: Session = Depends(get_db),
    _: None = Depends(verify_api_key),
):
    new_checkin = Checkin(time=now_utc())
    db.add(new_checkin)
    db.commit()
    db.refresh(new_checkin)

    logger.info("checkin received, id=%s", new_checkin.id)

    return {
        "message": "checkin success",
        "time": ensure_utc_aware(new_checkin.time).isoformat(),
        "id": new_checkin.id,
    }


@app.get("/status")
def status(
    db: Session = Depends(get_db),
    _: None = Depends(verify_api_key),
):
    s = db.query(Settings).first()
    timeout_hours = get_timeout_hours(s)

    last = db.query(Checkin).order_by(Checkin.id.desc()).first()
    if not last:
        return {"last_checkin": None, "timeout": False, "timeout_hours": timeout_hours}

    last_time = ensure_utc_aware(last.time)
    hours = (now_utc() - last_time).total_seconds() / 3600.0

    return {
        "last_checkin": last_time.isoformat(),
        "last_checkin_id": last.id,
        "hours_since_checkin": hours,
        "timeout": hours > timeout_hours,
        "timeout_hours": timeout_hours,
    }


@app.post("/settings", response_model=SettingsOut)
def set_settings(
    payload: SettingsIn,
    db: Session = Depends(get_db),
    _: None = Depends(verify_api_key),
):
    s = db.query(Settings).first()
    if not s:
        s = Settings()
        db.add(s)

    s.contact_email = str(payload.contact_email) if payload.contact_email else None
    s.timeout_hours = payload.timeout_hours

    db.commit()
    db.refresh(s)

    logger.info("settings updated")

    return SettingsOut(
        contact_email=s.contact_email,
        timeout_hours=get_timeout_hours(s),
    )


@app.get("/settings", response_model=SettingsOut)
def get_settings(
    db: Session = Depends(get_db),
    _: None = Depends(verify_api_key),
):
    s = db.query(Settings).first()
    if not s:
        return SettingsOut(contact_email=None, timeout_hours=DEFAULT_TIMEOUT_HOURS)

    return SettingsOut(
        contact_email=s.contact_email,
        timeout_hours=get_timeout_hours(s),
    )


@app.post("/scan_and_notify")
def scan_and_notify(
    db: Session = Depends(get_db),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    result = scan_and_notify_logic(db)
    if not result.get("ok", False):
        raise HTTPException(status_code=500, detail=result)
    return result