"use client";

import { type FormEvent, useState } from "react";
import { Badge, Button, Card, Field, inputClass, PageHeader, useApiErrorText } from "@/components/ui";
import { Guard, initials } from "@/components/shell/app-shell";
import { changePassword, updateMe } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

function Message({ kind, text }: { kind: "ok" | "error"; text: string }) {
  return (
    <p role={kind === "error" ? "alert" : "status"} className={`rounded-md p-3 text-sm ${kind === "ok" ? "bg-accent-soft text-accent" : "bg-danger-soft text-danger"}`}>
      {text}
    </p>
  );
}

function ProfilePage() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const me = session.status === "authenticated" ? session.me : null;
  const errorText = useApiErrorText();

  const [name, setName] = useState(me?.full_name ?? "");
  const [nameBusy, setNameBusy] = useState(false);
  const [nameMsg, setNameMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const [pwMsg, setPwMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  if (!me) return null;

  async function saveName(e: FormEvent) {
    e.preventDefault();
    setNameBusy(true);
    setNameMsg(null);
    try {
      session.setMe(await updateMe({ full_name: name }));
      setNameMsg({ kind: "ok", text: t("nameSaved") });
    } catch (err) {
      setNameMsg({ kind: "error", text: errorText(err) });
    } finally {
      setNameBusy(false);
    }
  }

  async function savePassword(e: FormEvent) {
    e.preventDefault();
    setPwMsg(null);
    if (next !== repeat) {
      setPwMsg({ kind: "error", text: t("passwordsDontMatch") });
      return;
    }
    setPwBusy(true);
    try {
      await changePassword(current, next);
      setCurrent("");
      setNext("");
      setRepeat("");
      setPwMsg({ kind: "ok", text: t("passwordChanged") });
    } catch (err) {
      setPwMsg({ kind: "error", text: errorText(err) });
    } finally {
      setPwBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={t("profileTitle")} subtitle={t("profileSubtitle")} />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <div className="flex items-center gap-4">
            <span className="grid h-14 w-14 place-items-center rounded-full bg-primary text-lg font-bold text-primary-fg">{initials(me.full_name)}</span>
            <div className="min-w-0">
              <p className="truncate text-lg font-semibold" data-testid="profile-name">{me.full_name}</p>
              <p className="truncate text-sm text-muted" dir="ltr">
                {me.email}
              </p>
            </div>
          </div>
          <dl className="mt-5 grid gap-3 text-sm">
            <div className="flex justify-between gap-3">
              <dt className="text-muted">{t("role")}</dt>
              <dd>{me.roles.map((r) => <Badge key={r} tone="primary">{td(`roles_${r}`, r)}</Badge>)}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-muted">{t("lastSignIn")}</dt>
              <dd className="tabular-nums">{me.last_login_at ? formatDateTime(lang, me.last_login_at) : "—"}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-muted">{t("sessionEnds")}</dt>
              <dd className="tabular-nums">{formatDateTime(lang, me.session_expires_at)}</dd>
            </div>
          </dl>
          <h3 className="mt-5 text-xs font-semibold text-muted">{t("permissionsTitle")}</h3>
          <div className="mt-2 flex flex-wrap gap-1.5" dir="ltr">
            {me.permissions.map((p) => (
              <Badge key={p}>{p}</Badge>
            ))}
          </div>
        </Card>

        <div className="grid gap-6 lg:col-span-2">
          <Card title={t("fullName")} id="name-title">
            <form onSubmit={saveName} className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
              <Field label={t("fullName")}>
                <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required autoComplete="name" />
              </Field>
              <Button type="submit" variant="primary" disabled={nameBusy || !name.trim() || name.trim() === me.full_name}>
                {nameBusy ? t("saving") : t("save")}
              </Button>
              {nameMsg && <div className="sm:col-span-2"><Message {...nameMsg} /></div>}
            </form>
          </Card>

          <Card title={t("changePassword")} id="password-title">
            <form onSubmit={savePassword} className="grid gap-4" data-testid="password-form">
              <Field label={t("currentPassword")}>
                <input type="password" className={inputClass} value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required name="current" />
              </Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label={t("newPassword")}>
                  <input type="password" className={inputClass} value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" required name="new" />
                </Field>
                <Field label={t("repeatPassword")}>
                  <input type="password" className={inputClass} value={repeat} onChange={(e) => setRepeat(e.target.value)} autoComplete="new-password" required name="repeat" />
                </Field>
              </div>
              <p className="text-xs text-muted">{t("passwordRules")}</p>
              {pwMsg && <Message {...pwMsg} />}
              <div>
                <Button type="submit" variant="primary" disabled={pwBusy || !current || !next || !repeat}>
                  {pwBusy ? t("saving") : t("changePassword")}
                </Button>
              </div>
            </form>
          </Card>
        </div>
      </div>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <ProfilePage />
    </Guard>
  );
}
