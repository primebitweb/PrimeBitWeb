"use client";

import { MessagingCard } from "@/components/messages/messages";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AgentForm, InstructionsForm, statusTone } from "@/components/agents/agent-form";
import { AgentDefaultsCard } from "@/components/agents/defaults-card";
import { AgentMemoryCard, AgentModel, AgentToolsCard, AgentWork } from "@/components/agents/agent-work";
import { IconChevron, IconLock } from "@/components/icons";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  type AgentCatalog,
  type AgentDetail as Agent,
  type AgentRuntime,
  type AgentStatus,
  type AuditEntry,
  deleteAgent,
  getAgent,
  getAgentCatalog,
  getAgentRuntime,
  getAuditPage,
  updateAgent,
} from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const STATUSES: AgentStatus[] = ["draft", "paused", "disabled", "active"];
const HISTORY_SHOWN = 6;

function History({ agent, version }: { agent: Agent; version: number }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const [items, setItems] = useState<AuditEntry[] | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => {
    if (!session.can("audit.read")) return;
    getAuditPage(null, "agent.", { type: "agent", id: agent.id })
      .then((p) => setItems(p.items))
      .catch(() => setItems([]));
  }, [agent.id, version, session]);
  if (!session.can("audit.read")) return null;
  return (
    <Card title={t("deptHistory")} id="history-title">
      {items === null && <Skeleton className="h-20 w-full" />}
      {items?.length === 0 && <p className="text-sm text-muted">{t("deptNoHistory")}</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-border text-sm" data-testid="agent-history">
          {(all ? items : items.slice(0, HISTORY_SHOWN)).map((e) => {
            const changes = (e.details.changes ?? {}) as Record<string, unknown[]>;
            const status = changes.status as string[] | undefined;
            return (
              <li key={e.id} className="py-2.5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-semibold">{td(`act_${e.action}`, e.action)}</span>
                  <span className="text-xs text-muted">
                    <bdi>{e.actor_label}</bdi> · <bdi>{formatDateTime(lang, e.occurred_at)}</bdi>
                  </span>
                </div>
                {e.action === "agent.status_changed" && status ? (
                  <p className="mt-1 text-xs text-muted">
                    {td(`status_${status[0]}`, status[0])} {lang === "ar" ? "←" : "→"} {td(`status_${status[1]}`, status[1])}
                  </p>
                ) : (
                  Object.keys(changes).length > 0 && (
                    <p className="mt-1 text-xs text-muted">
                      {t("changed")}: {Object.keys(changes).map((f) => td(`field_${f}`, f)).join("، ")}
                    </p>
                  )
                )}
              </li>
            );
          })}
        </ul>
      )}
      {items && items.length > HISTORY_SHOWN && (
        <button type="button" onClick={() => setAll((v) => !v)} className="mt-2 text-sm font-semibold text-primary hover:underline" data-testid="history-more">
          {all ? t("showLess") : t("showMore")}
        </button>
      )}
      {all && items && items.length >= 25 && (
        <p className="mt-2 text-xs text-muted">
          <Link href="/activity" className="text-primary hover:underline">{t("navActivity")}</Link>
        </p>
      )}
    </Card>
  );
}

type Notice = { ok: boolean; text: string } | null;

function Permissions({ agent, catalog, canManage, onSaved, message, setMessage }: {
  agent: Agent;
  catalog: AgentCatalog | null;
  canManage: boolean;
  onSaved: (a: Agent) => void;
  message: Notice;
  setMessage: (n: Notice) => void;
}) {
  const { t, td } = usePrefs();
  const errorText = useApiErrorText();
  const [selected, setSelected] = useState<string[]>(agent.permissions);
  const [busy, setBusy] = useState(false);

  if (!catalog) return <Card title={t("agPermissions")} id="perm-title"><Skeleton className="h-40 w-full" /></Card>;
  const dirty = [...selected].sort().join() !== [...agent.permissions].sort().join();
  const groups = ["read", "prepare", "external"] as const;

  async function save() {
    setBusy(true);
    setMessage(null);
    try {
      const saved = await updateAgent(agent.key, { permissions: selected });
      setMessage({ ok: true, text: t("agPermissionsSaved") });
      onSaved(saved);
    } catch (err) {
      setMessage({ ok: false, text: errorText(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title={t("agPermissions")}
      id="perm-title"
      action={
        canManage && (
          <Button variant="primary" onClick={() => void save()} disabled={!dirty || busy} data-testid="permissions-save">
            {busy ? t("saving") : t("agSavePermissions")}
          </Button>
        )
      }
    >
      <p className="-mt-2 mb-4 text-xs text-muted">{t("agPermissionsHint")}</p>
      <div className="grid gap-4" data-testid="agent-permissions">
        {groups.map((g) => (
          <fieldset key={g}>
            <legend className="label mb-2">{td(`agGroup_${g}`, g)}</legend>
            <ul className="grid gap-1.5">
              {catalog.permissions
                .filter((p) => p.group === g)
                .map((p) => {
                  const on = selected.includes(p.key);
                  return (
                    <li key={p.key}>
                      <label className={`flex items-center gap-3 border border-border px-3 py-2 text-sm ${canManage ? "cursor-pointer hover:bg-surface-2" : ""}`}>
                        <input
                          type="checkbox"
                          checked={on}
                          disabled={!canManage}
                          onChange={() => {
                            setMessage(null);
                            setSelected((s) => (on ? s.filter((x) => x !== p.key) : [...s, p.key]));
                          }}
                          className="h-4 w-4 shrink-0 accent-[#1d56f8]"
                          data-testid={`perm-${p.key}`}
                        />
                        <span className="flex-1">{td(`perm_${p.key}`, p.key)}</span>
                        {p.requires_approval && (
                          <Badge tone="warn">
                            <IconLock className="me-1 h-3 w-3" />
                            {t("agNeedsApproval")}
                          </Badge>
                        )}
                      </label>
                    </li>
                  );
                })}
            </ul>
          </fieldset>
        ))}
      </div>
      {message && (
        <p role={message.ok ? "status" : "alert"} className={`mt-3 text-sm ${message.ok ? "text-accent" : "text-danger"}`} data-testid="permissions-message">
          {message.text}
        </p>
      )}
    </Card>
  );
}

export function AgentDetail({ agentKey }: { agentKey: string }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const load = useCallback(() => getAgent(agentKey), [agentKey]);
  const { state, reload, setData } = useApi(load);
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const [catalog, setCatalog] = useState<AgentCatalog | null>(null);
  const [dialog, setDialog] = useState<"profile" | "instructions" | "delete" | null>(null);
  const [showShared, setShowShared] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [permNotice, setPermNotice] = useState<Notice>(null);
  const canManage = session.can("agents.manage");
  const canRun = session.can("agents.run");
  const [runtime, setRuntime] = useState<AgentRuntime | null>(null);
  const [runtimeVersion, setRuntimeVersion] = useState(0);

  useEffect(() => {
    getAgentCatalog().then(setCatalog).catch(() => setCatalog(null));
  }, []);
  useEffect(() => {
    void runtimeVersion;
    getAgentRuntime(agentKey).then(setRuntime).catch(() => setRuntime(null));
  }, [agentKey, runtimeVersion]);

  const back = (
    <Link href="/agents" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
      <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
      {t("agBack")}
    </Link>
  );

  if (state.kind === "loading") return <><div>{back}</div><Skeleton className="h-96 w-full" /></>;
  if (state.kind === "error")
    return (
      <>
        <div>{back}</div>
        <ErrorBox message={state.status === 404 ? t("agNotFound") : errorMessage(state)} onRetry={state.status === 404 ? undefined : () => void reload()} />
      </>
    );

  const a = state.data;
  const name = lang === "ar" ? a.name_ar ?? a.name : a.name;
  const changed = (next?: Agent) => {
    setVersion((v) => v + 1);
    setRuntimeVersion((v) => v + 1);
    if (next) setData(next);
    else void reload();
  };

  async function setStatus(s: AgentStatus) {
    if (s === a.status) return;
    setBusy(true);
    setActionError(null);
    try {
      changed(await updateAgent(a.key, { status: s }));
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
      await deleteAgent(a.key);
      router.replace("/agents");
    } catch (err) {
      setDialog(null);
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
            <span className="grid h-11 w-11 shrink-0 place-items-center bg-navy text-sm font-bold text-mint" aria-hidden>
              {a.avatar_initials}
            </span>
            <span data-testid="agent-name">{name}</span>
            <span data-testid="agent-status">
              <Badge tone={statusTone(a.status)}>{td(`status_${a.status}`, a.status)}</Badge>
            </span>
          </span>
        }
        subtitle={lang === "ar" ? a.job_title_ar ?? a.job_title : a.job_title}
        action={
          canManage && (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => setDialog("profile")} data-testid="agent-edit">
                {t("agEditProfile")}
              </Button>
              <Button
                onClick={() => (a.status === "draft" || a.status === "disabled" ? setDialog("delete") : setActionError(t("agCannotDelete")))}
                className="text-danger"
                data-testid="agent-delete"
              >
                {t("agDelete")}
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
        <div className="grid min-w-0 content-start gap-6">
          <Card>
            <dl className="grid gap-4 text-sm">
              <div>
                <dt className="label">{t("deptDescription")}</dt>
                <dd className="mt-1 whitespace-pre-line" dir="auto">{a.description || <span className="text-muted">—</span>}</dd>
              </div>
              <div>
                <dt className="label">{t("agDepartment")}</dt>
                <dd className="mt-1 flex flex-wrap items-center gap-2" data-testid="agent-department">
                  <Link href={`/departments/${a.department.key}`} className="font-semibold text-primary hover:underline">
                    {lang === "ar" ? a.department.name_ar : a.department.name_en}
                  </Link>
                  {a.is_department_head && <Badge tone="primary">{t("agHead")}</Badge>}
                </dd>
              </div>
              {runtime ? (
                <AgentModel key={a.model_name ?? ""} agent={a} runtime={runtime} onChanged={(x) => changed(x)} />
              ) : (
                <div>
                  <dt className="label">{t("agModel")}</dt>
                  <dd className="mt-1 text-muted">…</dd>
                </div>
              )}
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <dt className="label">{t("deptKey")}</dt>
                  <dd className="mt-1 break-all font-mono text-xs" dir="ltr">{a.key}</dd>
                </div>
                <div>
                  <dt className="label">{t("deptUpdated")}</dt>
                  <dd className="mt-1 text-xs tabular-nums">{formatDateTime(lang, a.updated_at)}</dd>
                </div>
              </div>
            </dl>
          </Card>

          <Card title={t("agStatus")} id="status-title">
            <div className="grid grid-cols-2 gap-1.5" role="group" aria-labelledby="status-title" data-testid="agent-status-control">
              {STATUSES.map((s) => {
                const blocked = s === "active" && a.status !== "active" && runtime !== null && !runtime.provider_configured;
                const current = a.status === s;
                return (
                  <button
                    key={s}
                    type="button"
                    disabled={!canManage || busy || blocked}
                    aria-pressed={current}
                    onClick={() => void setStatus(s)}
                    title={blocked ? t("err_model_not_configured") : undefined}
                    className={`h-9 border px-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed ${
                      current ? "border-primary bg-primary text-white" : "border-border hover:bg-surface-2 disabled:opacity-50 disabled:hover:bg-transparent"
                    }`}
                    data-testid={`status-${s}`}
                  >
                    {td(`status_${s}`, s)}
                  </button>
                );
              })}
            </div>
            <p className="mt-3 text-xs text-muted">{t("agStatusHint")}</p>
          </Card>

          {runtime && runtime.available ? (
            <AgentToolsCard agent={a} runtime={runtime} onChanged={(x) => changed(x)} />
          ) : (
            <Card title={t("agTools")} id="tools-title">
              <p className="border border-dashed border-border p-3 text-sm text-muted" data-testid="agent-tools-empty">
                {runtime ? t("awNotAvailable") : t("agToolsEmpty")}
              </p>
            </Card>
          )}
          <AgentDefaultsCard agent={a} canManage={canManage} onRestored={(x) => changed(x)} />
        </div>

        <div className="grid min-w-0 content-start gap-6 lg:col-span-2">
          {runtime?.available && canRun && <AgentWork agent={a} runtime={runtime} onRan={() => setRuntimeVersion((v) => v + 1)} />}
          {runtime?.available && canRun && <AgentMemoryCard agent={a} onChanged={(x) => changed(x)} />}
          <MessagingCard agentKey={a.key} />
          <Card title={t("agResponsibilities")} id="resp-title">
            {a.responsibilities.length === 0 ? (
              <p className="text-sm text-muted">{t("agNoResponsibilities")}</p>
            ) : (
              <ul className="grid gap-2 text-sm" data-testid="agent-responsibilities">
                {a.responsibilities.map((r) => (
                  <li key={r} className="flex gap-2" dir="auto">
                    <span className="mt-2 h-1.5 w-1.5 shrink-0 bg-mint" aria-hidden />
                    <span>{r}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card
            title={t("agInstructions")}
            id="instr-title"
            action={
              canManage && (
                <Button onClick={() => setDialog("instructions")} data-testid="instructions-edit">
                  {t("agEditInstructions")}
                </Button>
              )
            }
          >
            <p className="label mb-2">{t("agRoleInstructions")}</p>
            <pre dir="auto" className="max-h-80 overflow-auto whitespace-pre-wrap border border-border bg-surface-2 p-3 font-mono text-xs leading-relaxed" data-testid="agent-role-instructions">
              {a.role_instructions || "—"}
            </pre>
            <div className="mt-4 border-s-2 border-mint ps-3">
              <p className="flex items-center gap-2 text-sm font-semibold">
                <IconLock className="h-4 w-4 text-muted" />
                {t("agSharedRules")}
              </p>
              <p className="mt-1 text-xs text-muted">{t("agSharedRulesHint")}</p>
              <button type="button" onClick={() => setShowShared((v) => !v)} className="mt-2 text-xs font-semibold text-primary hover:underline" aria-expanded={showShared} data-testid="shared-rules-toggle">
                {showShared ? t("agHideSharedRules") : t("agShowSharedRules")}
              </button>
              {showShared && (
                <pre dir="ltr" className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap bg-surface-2 p-3 font-mono text-xs leading-relaxed text-muted" data-testid="agent-shared-rules">
                  {a.shared_rules}
                </pre>
              )}
            </div>
          </Card>

          <Permissions key={`${a.updated_at}`} agent={a} catalog={catalog} canManage={canManage} onSaved={(n) => changed(n)} message={permNotice} setMessage={setPermNotice} />
        </div>
      </div>

      <div className="mt-6">
        <History agent={a} version={version} />
      </div>

      <Dialog title={t("agEditProfile")} open={dialog === "profile"} onClose={() => setDialog(null)} testId="agent-dialog" wide>
        <AgentForm
          initial={a}
          onCancel={() => setDialog(null)}
          onSaved={(n) => {
            setDialog(null);
            changed(n);
          }}
        />
      </Dialog>
      <Dialog title={t("agEditInstructions")} open={dialog === "instructions"} onClose={() => setDialog(null)} testId="instructions-dialog" wide>
        <InstructionsForm
          agent={a}
          onCancel={() => setDialog(null)}
          onSaved={(n) => {
            setDialog(null);
            changed(n);
          }}
        />
      </Dialog>
      <ConfirmDialog
        open={dialog === "delete"}
        title={t("agDelete")}
        message={t("agDeleteConfirm", { name })}
        confirmLabel={t("agDelete")}
        danger
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setDialog(null)}
      />
    </>
  );
}
