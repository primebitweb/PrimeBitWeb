"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { approvalStatusTone, RiskBadge, TimeLeft } from "@/components/approvals/approval-form";
import { useEmergency } from "@/components/approvals/emergency";
import { IconChevron, IconLock } from "@/components/icons";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, Field, inputClass, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { approveRequest, type AuditEntry, cancelRequest, getApproval, getAuditPage, rejectRequest } from "@/lib/api";
import { formatDateTime, formatMoney } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const RELATED_PATH: Record<string, string> = { lead: "/leads/", client: "/clients/", project: "/projects/", task: "/tasks/", message: "/messages/" };
const RELATED_LABEL: Record<string, "apRelatedLead" | "apRelatedClient" | "apRelatedProject" | "apRelatedTask" | "apRelatedMessage"> = {
  message: "apRelatedMessage",
  lead: "apRelatedLead",
  client: "apRelatedClient",
  project: "apRelatedProject",
  task: "apRelatedTask",
};

function Row({ label, children, testId }: { label: string; children: React.ReactNode; testId?: string }) {
  return (
    <div>
      <dt className="label">{label}</dt>
      <dd className="mt-1 break-words" data-testid={testId}>
        {children}
      </dd>
    </div>
  );
}

function History({ id, version }: { id: string; version: number }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const [items, setItems] = useState<AuditEntry[] | null>(null);
  useEffect(() => {
    if (!session.can("audit.read")) return;
    getAuditPage(null, "approval.", { type: "approval", id })
      .then((p) => setItems(p.items))
      .catch(() => setItems([]));
  }, [id, version, session]);
  if (!session.can("audit.read")) return null;
  return (
    <Card title={t("deptHistory")} id="history-title">
      {items === null && <Skeleton className="h-16 w-full" />}
      {items && (
        <ul className="divide-y divide-border text-sm" data-testid="approval-history">
          {items.map((e) => (
            <li key={e.id} className="flex flex-wrap items-baseline justify-between gap-2 py-2.5">
              <span className="font-semibold">{td(`act_${e.action}`, e.action)}</span>
              <span className="text-xs text-muted">
                <bdi>{e.actor_label ?? "system"}</bdi> · <bdi>{formatDateTime(lang, e.occurred_at)}</bdi>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function ApprovalDetail({ approvalId }: { approvalId: string }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const load = useCallback(() => getApproval(approvalId), [approvalId]);
  const { state, reload, setData } = useApi(load);
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const { state: emergency } = useEmergency();
  const [note, setNote] = useState("");
  const [dialog, setDialog] = useState<"reject" | "cancel" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  const back = (
    <Link href="/approvals" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
      <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
      {t("apBack")}
    </Link>
  );
  if (state.kind === "loading")
    return (
      <>
        <div>{back}</div>
        <Skeleton className="h-96 w-full" />
      </>
    );
  if (state.kind === "error")
    return (
      <>
        <div>{back}</div>
        <ErrorBox message={state.status === 404 ? t("apNotFound") : errorMessage(state)} onRetry={state.status === 404 ? undefined : () => void reload()} />
      </>
    );

  const a = state.data;
  const me = session.status === "authenticated" ? session.me.id : null;
  const canDecide = session.can("approvals.decide") && a.status === "pending";
  const canCancel = (a.status === "pending" || a.status === "approved") && (session.can("approvals.decide") || (a.requested_by_user?.id === me && session.can("approvals.request")));
  const stopped = Boolean(emergency?.active);

  async function act(fn: () => Promise<typeof a>) {
    setBusy(true);
    setError(null);
    try {
      setData(await fn());
      setVersion((v) => v + 1);
      setDialog(null);
      setNote("");
    } catch (err) {
      setError(errorText(err));
      void getApproval(a.id).then(setData).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  const p = a.payload;
  return (
    <>
      <div>{back}</div>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            <span dir="auto" data-testid="approval-title">
              {a.title}
            </span>
            <span data-testid="approval-status">
              <Badge tone={approvalStatusTone(a.status)}>{td(`astatus_${a.status}`, a.status)}</Badge>
            </span>
          </span>
        }
        subtitle={`${a.code} · ${td(`perm_${a.action}`, a.action)}`}
      />
      {error && (
        <div className="mb-4">
          <ErrorBox message={error} />
        </div>
      )}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="grid min-w-0 content-start gap-6 lg:col-span-2">
          <Card title={t("apWhat")} id="what-title">
            <dl className="grid gap-4 text-sm" data-testid="approval-payload">
              <Row label={t("apAction")}>
                <span className="flex flex-wrap items-center gap-2">
                  {td(`perm_${a.action}`, a.action)} <RiskBadge risk={a.risk} />
                </span>
              </Row>
              {p.target && (
                <Row label={t("apTarget")} testId="approval-target">
                  <span dir="auto">{String(p.target)}</span>
                </Row>
              )}
              {p.amount && (
                <Row label={t("apAmount")} testId="approval-amount">
                  <bdi dir="ltr" className="text-base font-semibold tabular-nums">
                    {formatMoney(lang, String(p.amount), String(p.currency))}
                  </bdi>
                </Row>
              )}
              {p.content && (
                <Row label={t("apContent")}>
                  <pre dir="auto" className="max-h-96 overflow-auto whitespace-pre-wrap border border-border bg-surface-2 p-3 font-sans text-sm leading-relaxed" data-testid="approval-content">
                    {String(p.content)}
                  </pre>
                </Row>
              )}
              <Row label={t("apFingerprint")}>
                <span className="flex items-start gap-2 text-xs text-muted">
                  <IconLock className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>
                    <bdi className="break-all font-mono" data-testid="approval-hash">
                      {a.payload_hash}
                    </bdi>
                    <span className="mt-1 block">{t("apFingerprintHint")}</span>
                  </span>
                </span>
              </Row>
            </dl>
          </Card>
          <p className="border-s-2 border-mint bg-surface-2 p-3 text-xs text-muted">{t("apNothingRuns")}</p>
        </div>

        <div className="grid min-w-0 content-start gap-6">
          <Card title={t("apDecision")} id="decision-title">
            {a.status === "pending" && (
              <div className="grid gap-3">
                <p className="text-sm">
                  {t("apExpiresAt")}: <bdi className="tabular-nums">{formatDateTime(lang, a.expires_at)}</bdi> <TimeLeft iso={a.expires_at} />
                </p>
                {canDecide && (
                  <>
                    {stopped && (
                      <p className="bg-danger-soft p-2 text-xs text-danger" data-testid="approve-blocked">
                        {t("apApproveBlocked")}
                      </p>
                    )}
                    <Field label={t("apNoteOptional")}>
                      <textarea name="note" dir="auto" rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} className={`${inputClass} h-auto py-2`} />
                    </Field>
                    <div className="grid grid-cols-2 gap-2">
                      <Button variant="primary" disabled={busy || stopped} onClick={() => void act(() => approveRequest(a.id, note))} data-testid="approval-approve">
                        {t("apApprove")}
                      </Button>
                      <Button className="text-danger" disabled={busy} onClick={() => setDialog("reject")} data-testid="approval-reject">
                        {t("apReject")}
                      </Button>
                    </div>
                  </>
                )}
              </div>
            )}
            {a.status === "approved" && <p className="text-sm" data-testid="approval-valid">{t("apApprovedValid", { date: formatDateTime(lang, a.expires_at) })}</p>}
            {a.status === "executed" && a.executed_at && <p className="text-sm">{t("apExecutedAt", { date: formatDateTime(lang, a.executed_at) })}</p>}
            {a.decided_by && (
              <dl className={`grid gap-3 text-sm ${a.status === "approved" || a.status === "executed" ? "mt-3 border-t border-border pt-3" : ""}`}>
                <Row label={t("apDecidedBy")}>
                  {a.decided_by.full_name} · <bdi className="text-xs text-muted">{a.decided_at ? formatDateTime(lang, a.decided_at) : ""}</bdi>
                </Row>
                {a.decision_note && (
                  <Row label={t("apNote")} testId="approval-note">
                    <span dir="auto">{a.decision_note}</span>
                  </Row>
                )}
              </dl>
            )}
            {canCancel && (
              <Button className="mt-3 w-full" disabled={busy} onClick={() => setDialog("cancel")} data-testid="approval-cancel">
                {t("apCancel")}
              </Button>
            )}
          </Card>
          <Card>
            <dl className="grid gap-4 text-sm">
              <Row label={t("apRequestedBy")} testId="approval-requester">
                {a.requested_by_workflow ? (
                  <span className="flex flex-wrap items-center gap-2" data-testid="approval-by-workflow">
                    <Link href={`/workflows/runs/${a.requested_by_workflow.run_id}`} className="font-semibold text-primary hover:underline">
                      <bdi>{a.requested_by_workflow.name}</bdi> · <bdi className="font-mono">{a.requested_by_workflow.code}</bdi>
                    </Link>
                    <Badge tone="primary">{t("apWorkflowBadge")}</Badge>
                  </span>
                ) : a.requested_by_agent ? (
                  <span className="flex flex-wrap items-center gap-2">
                    <Link href={`/agents/${a.requested_by_agent.key}`} className="font-semibold text-primary hover:underline">
                      {a.requested_by_agent.name}
                    </Link>
                    <Badge tone="primary">{t("apAgentBadge")}</Badge>
                  </span>
                ) : (
                  a.requested_by_user?.full_name ?? "—"
                )}
              </Row>
              <Row label={t("clAdded")}>
                <bdi className="tabular-nums">{formatDateTime(lang, a.created_at)}</bdi>
              </Row>
              {a.related && (
                <Row label={t("apRelated")}>
                  {t(RELATED_LABEL[a.related.type])}:{" "}
                  {a.related.name ? (
                    <Link href={`${RELATED_PATH[a.related.type]}${a.related.id}`} dir="auto" className="font-semibold text-primary hover:underline">
                      {a.related.name}
                    </Link>
                  ) : (
                    "—"
                  )}
                </Row>
              )}
            </dl>
          </Card>
        </div>
      </div>
      <div className="mt-6">
        <History id={a.id} version={version} />
      </div>

      <Dialog title={t("apReject")} open={dialog === "reject"} onClose={() => setDialog(null)} testId="reject-dialog">
        <form
          className="grid gap-4"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void act(() => rejectRequest(a.id, note.trim()));
          }}
        >
          <Field label={t("apRejectReason")}>
            <textarea name="reject_note" dir="auto" rows={3} maxLength={1000} required value={note} onChange={(e) => setNote(e.target.value)} className={`${inputClass} h-auto py-2`} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button onClick={() => setDialog(null)}>{t("cancel")}</Button>
            <Button type="submit" variant="primary" className="!border-danger !bg-danger" disabled={busy || !note.trim()} data-testid="reject-confirm">
              {t("apReject")}
            </Button>
          </div>
        </form>
      </Dialog>
      <ConfirmDialog
        open={dialog === "cancel"}
        title={t("apCancel")}
        message={t("apCancelConfirm")}
        confirmLabel={t("apCancel")}
        danger
        busy={busy}
        onConfirm={() => void act(() => cancelRequest(a.id))}
        onClose={() => setDialog(null)}
      />
    </>
  );
}
