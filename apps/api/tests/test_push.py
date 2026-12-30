"""Phase 11b: push notifications with sound — devices, delivery after commit, encryption, cleanup of gone devices."""

import base64
import json
import os
import time

import http_ece
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core import push
from app.core.config import Settings, get_settings
from app.core.notify import notify
from app.main import create_app
from app.models import PushSubscription, User
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
PUBLIC, PRIVATE = push.generate_keys()


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class Device:
    """A browser: its own key pair and auth secret, like PushSubscription.toJSON() gives."""

    def __init__(self, name: str):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)
        self.endpoint = f"https://push.example/{name}"

    def json(self, device: str = "iPhone") -> dict:
        pub = self.key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        return {"endpoint": self.endpoint, "keys": {"p256dh": b64(pub), "auth": b64(self.auth)}, "device": device}

    def read(self, body: bytes) -> dict:
        return json.loads(http_ece.decrypt(body, private_key=self.key, auth_secret=self.auth, version="aes128gcm"))


class FakeService:
    """Stands in for Apple's / Google's push service."""

    received: list[dict] = []
    status = 201

    class _Resp:
        def __init__(self, status):
            self.status_code, self.text, self.headers, self.reason = status, "", {}, "fake"

    def post(self, url, data=None, headers=None, timeout=None):
        FakeService.received.append({"url": url, "data": data, "headers": headers})
        return self._Resp(FakeService.status)

    def close(self):
        pass


@pytest.fixture(scope="module")
def url():
    with temp_database("test_push") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Ahmed Nabil", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


@pytest.fixture
def env(url, monkeypatch):
    for k, v in {"VAPID_PUBLIC_KEY": PUBLIC, "VAPID_PRIVATE_KEY": PRIVATE, "VAPID_SUBJECT": "mailto:ceo@primebitweb.com",
                 "DATABASE_URL": url, "SMTP_HOST": ""}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    monkeypatch.setattr(push, "SESSION_FACTORY", FakeService)
    FakeService.received.clear()
    FakeService.status = 201
    eng = create_engine(url)
    with Session(eng) as db:
        db.execute(delete(PushSubscription))
        db.commit()
        yield db
    eng.dispose()
    get_settings.cache_clear()


def client(url, who=CEO, **kw):
    v = dict(app_env="test", database_url=url, workflow_worker=False, vapid_public_key=PUBLIC, vapid_private_key=PRIVATE)
    v.update(kw)
    c = TestClient(create_app(Settings(**v)))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}).status_code == 200
    return c


def wait_for(n: int) -> list[dict]:
    for _ in range(100):
        if len(FakeService.received) >= n:
            return FakeService.received
        time.sleep(0.05)
    return FakeService.received


def test_keys_and_not_configured(url, env):
    assert len(base64.urlsafe_b64decode(PUBLIC + "==")) == 65 and len(base64.urlsafe_b64decode(PRIVATE + "=")) == 32
    c = client(url, vapid_public_key="", vapid_private_key="")
    cfg = c.get("/api/v1/push/config").json()
    assert cfg == {"configured": False, "public_key": None, "categories": [], "devices": []}
    r = c.post("/api/v1/push/subscriptions", json=Device("x").json())
    assert r.status_code == 409 and r.json()["detail"]["code"] == "push_not_configured"


def test_devices_follow_their_person(url, env):
    c, phone = client(url), Device("phone")
    assert c.post("/api/v1/push/subscriptions", json={**phone.json(), "endpoint": "http://insecure.example/x"}).status_code == 422
    r = c.post("/api/v1/push/subscriptions", json=phone.json())
    assert r.status_code == 201 and r.json()["device"] == "iPhone" and r.json()["service"] == "push.example"
    assert phone.endpoint.endswith(r.json()["tail"])
    cfg = c.get("/api/v1/push/config").json()
    assert cfg["configured"] and cfg["public_key"] == PUBLIC and len(cfg["devices"]) == 1
    assert sorted(cfg["categories"]) == ["approvals", "leads", "system", "tasks", "workflows"]   # first device: all
    assert c.post("/api/v1/push/subscriptions", json=phone.json("iPhone 14")).status_code == 201   # same device again
    assert [d["device"] for d in c.get("/api/v1/push/config").json()["devices"]] == ["iPhone 14"]
    # Choosing fewer categories sticks.
    assert c.patch("/api/v1/auth/me", json={"push_categories": ["leads"]}).json()["push_categories"] == ["leads"]
    # The same browser signed in as someone else now belongs to them.
    v = client(url, VIEWER)
    assert v.post("/api/v1/push/subscriptions", json=phone.json()).status_code == 201
    assert c.get("/api/v1/push/config").json()["devices"] == []
    dev = v.get("/api/v1/push/config").json()["devices"][0]
    assert c.delete(f"/api/v1/push/subscriptions/{dev['id']}").status_code == 404   # not yours
    assert v.post("/api/v1/push/unsubscribe", json={"endpoint": phone.endpoint}).status_code == 204
    assert env.scalar(select(PushSubscription)) is None


def test_notification_is_pushed_encrypted_after_commit(url, env):
    c, phone, pc = client(url), Device("phone"), Device("pc")
    c.post("/api/v1/push/subscriptions", json=phone.json())
    c.post("/api/v1/push/subscriptions", json=pc.json("Windows · Edge"))
    c.patch("/api/v1/auth/me", json={"push_categories": ["leads", "approvals"]})
    ceo = env.scalar(select(User).where(User.email == CEO[0]))

    notify(env, [ceo], "lead.received", title="New website message: Sara", link="/leads/1",
           params={"name": "سارة", "service": "متجر", "message": "محتاجة متجر"})
    time.sleep(0.3)
    assert FakeService.received == []          # nothing before the commit
    env.rollback()
    time.sleep(0.3)
    assert FakeService.received == []          # and nothing for work that was rolled back

    notify(env, [ceo], "lead.received", title="New website message: Sara", link="/leads/1",
           params={"name": "سارة", "service": "متجر", "message": "محتاجة متجر"})
    notify(env, [ceo], "task.overdue", title="Task overdue", params={"title": "x"})   # category not chosen
    env.commit()
    got = wait_for(2)
    assert len(got) == 2 and {g["url"] for g in got} == {phone.endpoint, pc.endpoint}
    assert got[0]["headers"]["Urgency"] == "high" and got[0]["headers"]["Authorization"].startswith("vapid t=")
    msg = (phone if got[0]["url"] == phone.endpoint else pc).read(got[0]["data"])
    assert msg == {"title": "رسالة جديدة من الموقع", "body": "سارة — متجر\n\nمحتاجة متجر", "url": "/leads/1", "tag": "lead.received"}
    time.sleep(0.3)
    env.expire_all()
    assert all(s.last_success_at for s in env.scalars(select(PushSubscription)))


def test_gone_devices_are_removed_and_test_button(url, env):
    c, phone = client(url), Device("old-phone")
    c.post("/api/v1/push/subscriptions", json=phone.json())
    r = c.post("/api/v1/push/test")
    assert r.json() == {"sent": 1, "gone": 0, "failed": 0, "devices": 1}
    assert phone.read(FakeService.received[-1]["data"])["title"] == "الإشعارات شغالة 🔔"
    FakeService.status = 500
    assert c.post("/api/v1/push/test").json()["failed"] == 1
    FakeService.status = 410
    assert c.post("/api/v1/push/test").json()["gone"] == 1
    assert c.get("/api/v1/push/config").json()["devices"] == []
    assert c.post("/api/v1/push/test").json()["detail"]["code"] == "no_devices"
