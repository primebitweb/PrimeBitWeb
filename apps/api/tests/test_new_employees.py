"""Phase 12.5: AI employees for Marketing, Support and Finance/HR/Admin — seeded as drafts, their own words for the
hand-out, task outputs (the finance employee reads real invoices), questions, the support stage template."""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete, select, update

from app.ai import work
from app.ai.policy import PERMISSION_KEYS
from app.ai.tools import TOOLS
from app.core import stages as stg
from app.models import Agent, Client, Invoice, Payment, Quotation, Task
from tests.conftest import needs_db
from tests.test_task_outputs import CEO, ORIGIN, Model, client, env, model, settings, task, url  # noqa: F401

pytestmark = needs_db
NEW = ("marketing-specialist", "support-specialist", "finance-admin")


def _money(db):
    for m in (Payment, Invoice, Quotation, Client):
        db.execute(delete(m))
    cl = Client(name="Nile Shop", preferred_language="ar", email="owner@nile.example", phone="+201000000000")
    db.add(cl)
    db.flush()
    today = date.today()

    def inv(title, due, total, paid="0", status="issued"):
        i = Invoice(title=title, status=status, client_id=cl.id, customer_name=cl.name, customer_email="owner@nile.example",
                    customer_phone="+201000000000", currency="EGP", language="ar", issue_date=today - timedelta(days=30), due_date=due,
                    discount_type="none", discount_value=0, tax_rate=0, subtotal=Decimal(total), discount_amount=0, tax_amount=0,
                    total=Decimal(total), amount_paid=Decimal(paid))
        db.add(i)
        return i

    late = inv("SEO plan", today - timedelta(days=5), "6500", paid="1000")
    inv("Fix", today + timedelta(days=3), "1500")
    inv("Paid site", today - timedelta(days=20), "20000", paid="20000")
    inv("Draft", today, "100", status="draft")
    db.add(Quotation(title="Booking", status="sent", client_id=cl.id, customer_name=cl.name, currency="SAR", language="ar", issue_date=today,
                     valid_until=today + timedelta(days=2), discount_type="none", discount_value=0, tax_rate=0, subtotal=5500,
                     discount_amount=0, tax_amount=0, total=5500, recurring_monthly=0, recurring_yearly=0))
    db.flush()
    db.add(Payment(invoice_id=late.id, amount=Decimal("1000"), paid_on=today - timedelta(days=3), method="bank_transfer", reference="SECRET-REF"))
    db.commit()
    return late


def test_seeded_as_drafts_with_safe_defaults(env):
    db = env["db"]
    rows = {a.key: a for a in db.scalars(select(Agent).where(Agent.key.in_(NEW)))}
    assert {k: a.department.key for k, a in rows.items()} == {"marketing-specialist": "marketing", "support-specialist": "support",
                                                              "finance-admin": "finance-hr-admin"}
    assert rows["finance-admin"].permissions == ["company.read", "finance.read", "drafts.create"]
    for a in rows.values():   # nothing external: publishing, contacting, sending, paying all need a permission they don't have
        assert not set(a.permissions) & {"email.send", "client.contact", "social.publish", "payment.make", "proposal.send"}
    assert "finance.read" in PERMISSION_KEYS and next(t for t in TOOLS if t.key == "finance.overview").permission == "finance.read"


def test_words_pick_the_new_employees(env):
    avail = set(work.available_agents(env["db"]))
    ask = lambda title: work.suggest_agent_key(Task(title=title), avail)[0]   # noqa: E731
    assert ask("تابع الفواتير المتأخرة") == "finance-admin"
    assert ask("خطة المحتوى لشهر يناير") == "marketing-specialist" and ask("تصميم بوست للعيد") == "marketing-specialist"
    assert ask("رد على استفسار عميل متجر الورد") == "support-specialist"
    assert ask("تنفيذ إعادة تصميم الهيدر") == "wordpress-developer" and ask("تجهيز عرض سعر") == "sales-manager"
    env["db"].execute(update(Agent).where(Agent.key == "finance-admin").values(status="draft"))
    env["db"].commit()
    assert work.suggest_agent_key(Task(title="تابع الفواتير المتأخرة"), set(work.available_agents(env["db"])))[0] == "executive-assistant"


def test_finance_output_reads_real_invoices(env):
    db = env["db"]
    late = _money(db)
    c = client(env["s"])
    t = task(c, "تابع الفواتير المتأخرة وجهّز رسائل تذكير")
    r = c.put(f"/api/v1/tasks/{t['id']}/agent", json={"agent_id": str(db.scalar(select(Agent.id).where(Agent.key == "finance-admin")))}, headers=ORIGIN)
    assert r.status_code == 200
    Model.seen.clear()
    assert c.post(f"/api/v1/tasks/{t['id']}/outputs", json={}, headers=ORIGIN).status_code == 202
    work.process_queue(env["eng"], env["s"])
    sent = Model.seen[-1]["messages"][-1]["content"]
    assert late.code in sent and '"days_overdue":5' in sent and '"left":"5500.00"' in sent and "QUO-" in sent
    assert "owner@nile.example" not in sent and "+201000000000" not in sent and "SECRET-REF" not in sent   # never contact details
    assert '"payments_last_30_days":{"EGP":{"amount":"1000.00","count":1}}' in sent and "Paid site" not in sent
    assert "finance and admin assistant" in sent


def test_question_and_support_template(env):
    db = env["db"]
    c = client(env["s"])
    q = c.post("/api/v1/agents/marketing-specialist/tasks", json={"kind": "question", "question": "اكتبلي بوست عن خدمة المتاجر"}, headers=ORIGIN).json()
    assert q["status"] == "succeeded" and {k["key"] for k in q["tools"]} == {"services.catalog", "projects.overview"}
    assert "marketing specialist" in Model.seen[-1]["messages"][-1]["content"]
    rows = {r["key"]: r for r in stg.template_list(db)}
    assert rows["client-support-request"]["ready"] is True
    t = task(c, "العميل بيقول صفحة الدفع مش شغالة")
    v = c.put(f"/api/v1/tasks/{t['id']}/stages", json={"template": "client-support-request"}, headers=ORIGIN).json()
    assert v["stages"]["stages"][0]["agent"]["key"] == "support-specialist" and v["agent"]["key"] == "support-specialist"
    db.execute(update(Agent).where(Agent.key == "support-specialist").values(status="draft"))
    db.commit()
    assert {r["key"]: r for r in stg.template_list(db)}["client-support-request"]["ready"] is False
