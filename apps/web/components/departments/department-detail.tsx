"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { DepartmentForm } from "@/components/departments/department-form";
import { TeamCard } from "@/components/departments/team-card";
import { IconChevron } from "@/components/icons";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { type AuditEntry, deleteDepartment, type DepartmentDetail as Dept, getAuditPage, getDepartment, updateDepartment } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

function History({ dept, version }: { dept: Dept; version: number }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const [items, setItems] = useState<AuditEntry[] | null>(null);
  useEffect(() => {
    if (!session.can("audit.read")) return;
    getAuditPage(null, "department.", { type: "department", id: dept.id })
      .then((p) => setItems(p.items))
      .catch(() => setItems([]));
  }, [dept.id, version, session]);
  if (!session.can("audit.read")) return null;
  return (
    <Card title={t("deptHistory")} id="history-title">
      {items === null && <Skeleton className="h-20 w-full" />}
      {items?.length === 0 && <p className="text-sm text-muted">{t("deptNoHistory")}</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-border text-sm" data-testid="department-history">
          {items.map((e) => {
            const changes = (e.details.changes ?? {}) as Record<string, unknown>;
            return (
              <li key={e.id} className="py-2.5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-semibold">{td(`act_${e.action}`, e.action)}</span>
                  <span className="text-xs text-muted">
                    <bdi>{e.actor_label}</bdi> · <bdi>{formatDateTime(lang, e.occurred_at)}</bdi>
                  </span>
                </div>
                {Object.keys(changes).length > 0 && (
                  <p className="mt-1 text-xs text-muted">
                    {t("changed")}: {Object.keys(changes).map((f) => td(`field_${f}`, f)).join("، ")}
                  </p>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

export function DepartmentDetail({ deptKey }: { deptKey: string }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const load = useCallback(() => getDepartment(deptKey), [deptKey]);
  const { state, reload, setData } = useApi(load);
  const [teamVersion, setTeamVersion] = useState(0);
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const [editing, setEditing] = useState(false);
  const [confirm, setConfirm] = useState<"delete" | "deactivate" | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const canManage = session.can("departments.manage");

  const back = (
    <Link href="/departments" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
      <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
      {t("deptBack")}
    </Link>
  );

  if (state.kind === "loading") return <><div>{back}</div><Skeleton className="h-96 w-full" /></>;
  if (state.kind === "error")
    return (
      <>
        <div>{back}</div>
        <ErrorBox message={state.status === 404 ? t("deptNotFound") : errorMessage(state)} onRetry={state.status === 404 ? undefined : () => void reload()} />
      </>
    );

  const d = state.data;
  const name = lang === "ar" ? d.name_ar : d.name_en;
  const afterChange = () => {
    setVersion((v) => v + 1);
    setTeamVersion((v) => v + 1);
    void reload();
  };

  async function toggleActive(next: boolean) {
    setBusy(true);
    setActionError(null);
    try {
      await updateDepartment(d.key, { is_active: next });
      setConfirm(null);
      afterChange();
    } catch (err) {
      setActionError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    setActionError(null);
    try {
      await deleteDepartment(d.key);
      router.replace("/departments");
    } catch (err) {
      setConfirm(null);
      setActionError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div>{back}</div>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            <span data-testid="department-name">{name}</span>
            <Badge tone={d.is_active ? "accent" : "neutral"}>{d.is_active ? t("deptActive") : t("deptInactive")}</Badge>
          </span>
        }
        subtitle={lang === "ar" ? d.name_en : d.name_ar}
        action={
          canManage && (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => setEditing(true)} data-testid="department-edit">
                {t("deptEdit")}
              </Button>
              {d.is_active ? (
                <Button onClick={() => setConfirm("deactivate")} data-testid="department-deactivate">
                  {t("deptDeactivate")}
                </Button>
              ) : (
                <Button onClick={() => void toggleActive(true)} disabled={busy} data-testid="department-activate">
                  {t("deptActivate")}
                </Button>
              )}
              <Button
                onClick={() => (d.agent_count > 0 ? setActionError(t("deptCannotDelete")) : setConfirm("delete"))}
                className="text-danger"
                data-testid="department-delete"
              >
                {t("deptDelete")}
              </Button>
            </div>
          )
        }
      />
      {actionError && (
        <div className="mb-4">
          <ErrorBox message={actionError} />
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <dl className="grid gap-4 text-sm">
            <div>
              <dt className="label">{t("deptDescription")}</dt>
              <dd className="mt-1 whitespace-pre-line" dir="auto">{d.description || <span className="text-muted">—</span>}</dd>
            </div>
            <div>
              <dt className="label">{t("deptManager")}</dt>
              <dd className="mt-1" data-testid="department-manager">{d.manager ? `${d.manager.full_name}` : <span className="text-muted">—</span>}</dd>
            </div>
            <div>
              <dt className="label">{t("deptHeadAgent")}</dt>
              <dd className="mt-1" data-testid="department-head">
                {d.head_agent ? (lang === "ar" ? d.head_agent.name_ar ?? d.head_agent.name : d.head_agent.name) : <span className="text-muted">—</span>}
              </dd>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div>
                <dt className="label">{t("deptKey")}</dt>
                <dd className="mt-1 font-mono text-xs" dir="ltr">{d.key}</dd>
              </div>
              <div>
                <dt className="label">{t("deptSortOrder")}</dt>
                <dd className="mt-1 tabular-nums">{d.sort_order}</dd>
              </div>
              <div>
                <dt className="label">{t("deptCreated")}</dt>
                <dd className="mt-1 text-xs tabular-nums">{formatDateTime(lang, d.created_at)}</dd>
              </div>
              <div>
                <dt className="label">{t("deptUpdated")}</dt>
                <dd className="mt-1 text-xs tabular-nums">{formatDateTime(lang, d.updated_at)}</dd>
              </div>
            </div>
          </dl>
        </Card>

        <Card title={`${t("deptEmployees")} (${d.agents.length})`} id="employees-title" className="lg:col-span-2">
          {d.agents.length === 0 ? (
            <p className="text-sm text-muted">{t("deptNoEmployees")}</p>
          ) : (
            <ul className="divide-y divide-border" data-testid="department-agents">
              {d.agents.map((a) => (
                <li key={a.id} className="flex items-center justify-between gap-3 py-3">
                  <span className="flex items-center gap-3">
                    <span className="grid h-9 w-9 shrink-0 place-items-center bg-navy text-xs font-bold text-mint">{a.avatar_initials}</span>
                    <span>
                      <Link href={`/agents/${a.key}`} className="block font-semibold hover:text-primary hover:underline">{lang === "ar" ? a.name_ar ?? a.name : a.name}</Link>
                      <span className="block text-xs text-muted">{lang === "ar" ? a.job_title_ar ?? a.job_title : a.job_title}</span>
                    </span>
                  </span>
                  {d.head_agent?.id === a.id && <Badge tone="primary">{t("deptHeadAgent")}</Badge>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {session.can("tasks.read") && (
        <div className="mt-6">
          <TeamCard
            key={`${d.key}-${teamVersion}`}
            deptKey={d.key}
            onChanged={() => {
              setVersion((v) => v + 1);
              getDepartment(d.key).then(setData).catch(() => undefined);
            }}
          />
        </div>
      )}

      <div className="mt-6">
        <History dept={d} version={version} />
      </div>

      <Dialog title={t("deptEdit")} open={editing} onClose={() => setEditing(false)} testId="department-dialog">
        <DepartmentForm
          initial={d}
          onCancel={() => setEditing(false)}
          onSaved={() => {
            setEditing(false);
            afterChange();
          }}
        />
      </Dialog>
      <ConfirmDialog
        open={confirm === "deactivate"}
        title={t("deptDeactivate")}
        message={t("deptDeactivateConfirm", { name })}
        confirmLabel={t("deptDeactivate")}
        busy={busy}
        onConfirm={() => void toggleActive(false)}
        onClose={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm === "delete"}
        title={t("deptDelete")}
        message={t("deptDeleteConfirm", { name })}
        confirmLabel={t("deptDelete")}
        danger
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setConfirm(null)}
      />
    </>
  );
}
