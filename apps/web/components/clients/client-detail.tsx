"use client";

import { RecordMessages } from "@/components/messages/messages";
import { QuotationsCard } from "@/components/quotations/quotations-card";
import { InvoicesCard } from "@/components/invoices/invoices-card";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ClientForm, clientStatusTone } from "@/components/clients/client-form";
import { IconChevron } from "@/components/icons";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { type AuditEntry, CLIENT_STATUSES, type ClientDetail as Client, type ClientStatus, deleteClient, getAuditPage, getClient, listProjects, type ProjectItem, updateClient } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { formatPhone, whatsappLink } from "@/lib/phone";
import { ProgressBar, ProjectForm, projectStatusTone } from "@/components/projects/project-form";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const HISTORY_SHOWN = 6;

function History({ client, version }: { client: Client; version: number }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const [items, setItems] = useState<AuditEntry[] | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => {
    if (!session.can("audit.read")) return;
    getAuditPage(null, "client.", { type: "client", id: client.id })
      .then((p) => setItems(p.items))
      .catch(() => setItems([]));
  }, [client.id, version, session]);
  if (!session.can("audit.read")) return null;
  const field = (f: string) => td(`cfield_${f}`, td(`field_${f}`, f));
  return (
    <Card title={t("deptHistory")} id="history-title">
      {items === null && <Skeleton className="h-20 w-full" />}
      {items?.length === 0 && <p className="text-sm text-muted">{t("deptNoHistory")}</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-border text-sm" data-testid="client-history">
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
                {e.action === "client.status_changed" && status ? (
                  <p className="mt-1 text-xs text-muted">
                    {td(`cstatus_${status[0]}`, status[0])} {lang === "ar" ? "←" : "→"} {td(`cstatus_${status[1]}`, status[1])}
                  </p>
                ) : (
                  Object.keys(changes).length > 0 && (
                    <p className="mt-1 text-xs text-muted">
                      {t("changed")}: {Object.keys(changes).map(field).join(lang === "ar" ? "، " : ", ")}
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
    </Card>
  );
}

function ClientProjects({ client }: { client: Client }) {
  const { t, td } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const [items, setItems] = useState<ProjectItem[] | null>(null);
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    if (!session.can("projects.read")) return;
    listProjects({ client_id: client.id, sort: "due", limit: 50 })
      .then((p) => setItems(p.items))
      .catch(() => setItems([]));
  }, [client.id, session]);
  if (!session.can("projects.read")) return null;
  return (
    <Card
      title={t("pjClientProjects")}
      id="client-projects-title"
      action={
        session.can("projects.manage") && (
          <Button onClick={() => setCreating(true)} data-testid="client-new-project">
            + {t("pjNew")}
          </Button>
        )
      }
    >
      {items === null && <Skeleton className="h-12 w-full" />}
      {items?.length === 0 && <p className="text-sm text-muted">{t("pjClientNoProjects")}</p>}
      {items && items.length > 0 && (
        <ul className="divide-y divide-border text-sm" data-testid="client-projects">
          {items.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
              <span className="min-w-0">
                <Link href={`/projects/${p.id}`} dir="auto" className="font-semibold hover:text-primary hover:underline">
                  {p.name}
                </Link>
                <span className="ms-2 text-xs text-muted">
                  <bdi className="font-mono">{p.code}</bdi>
                </span>
              </span>
              <span className="flex items-center gap-3">
                <Badge tone={projectStatusTone(p.status)}>{td(`pstatus_${p.status}`, p.status)}</Badge>
                <ProgressBar value={p.progress} />
              </span>
            </li>
          ))}
        </ul>
      )}
      <Dialog title={t("pjNew")} open={creating} onClose={() => setCreating(false)} testId="project-dialog" wide>
        <ProjectForm
          presetClient={{ id: client.id, name: client.name }}
          onCancel={() => setCreating(false)}
          onSaved={(p) => {
            setCreating(false);
            router.push(`/projects/${p.id}`);
          }}
        />
      </Dialog>
    </Card>
  );
}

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

const dash = <span className="text-muted">—</span>;

export function ClientDetail({ clientId }: { clientId: string }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const load = useCallback(() => getClient(clientId), [clientId]);
  const { state, reload, setData } = useApi(load);
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const [dialog, setDialog] = useState<"edit" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const canManage = session.can("clients.manage");

  const back = (
    <Link href="/clients" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
      <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
      {t("clBack")}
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
        <ErrorBox message={state.status === 404 ? t("clNotFound") : errorMessage(state)} onRetry={state.status === 404 ? undefined : () => void reload()} />
      </>
    );

  const c = state.data;
  const saved = (next: Client) => {
    setData(next);
    setVersion((v) => v + 1);
  };

  async function setStatus(s: ClientStatus) {
    if (s === c.status) return;
    setBusy(true);
    setActionError(null);
    try {
      saved(await updateClient(c.id, { status: s }));
    } catch (err) {
      setActionError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    try {
      await deleteClient(c.id);
      router.replace("/clients");
    } catch (err) {
      setDialog(null);
      setActionError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <>
      <div>{back}</div>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            <span dir="auto" data-testid="client-name">
              {c.name}
            </span>
            <span data-testid="client-status">
              <Badge tone={clientStatusTone(c.status)}>{td(`cstatus_${c.status}`, c.status)}</Badge>
            </span>
          </span>
        }
        subtitle={[c.industry, td(`csource_${c.source}`, c.source)].filter(Boolean).join(" · ")}
        action={
          canManage && (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => setDialog("edit")} data-testid="client-edit">
                {t("clEdit")}
              </Button>
              <Button onClick={() => setDialog("delete")} className="text-danger" data-testid="client-delete">
                {t("clDelete")}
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
          <Card title={t("clContactCard")} id="contact-title">
            <dl className="grid gap-4 text-sm">
              <Row label={t("clContact")}>{c.contact_name ? <span dir="auto">{c.contact_name}</span> : dash}</Row>
              <Row label={t("clEmail")} testId="client-email">
                {c.email ? (
                  <a href={`mailto:${c.email}`} dir="ltr" className="text-primary hover:underline">
                    {c.email}
                  </a>
                ) : (
                  dash
                )}
              </Row>
              <Row label={t("clPhone")} testId="client-phone">
                {c.phone ? (
                  <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <a href={`tel:${c.phone}`} dir="ltr" className="text-primary hover:underline">
                      {formatPhone(c.phone)}
                    </a>
                    <a href={whatsappLink(c.phone)} target="_blank" rel="noopener noreferrer" className="text-xs font-semibold text-accent hover:underline" data-testid="client-whatsapp">
                      {t("clWhatsapp")} ↗
                    </a>
                  </span>
                ) : (
                  dash
                )}
              </Row>
              <Row label={t("clWebsite")} testId="client-website">
                {c.website ? (
                  <a href={c.website} target="_blank" rel="noopener noreferrer" dir="ltr" className="text-primary hover:underline">
                    {c.website.replace(/^https?:\/\//, "")}
                  </a>
                ) : (
                  dash
                )}
              </Row>
              <Row label={t("clLanguage")}>{c.preferred_language === "ar" ? "العربية" : "English"}</Row>
            </dl>
          </Card>

          <Card title={t("clStatus")} id="status-title">
            <div className="grid grid-cols-3 gap-1.5" role="group" aria-labelledby="status-title" data-testid="client-status-control">
              {CLIENT_STATUSES.map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={!canManage || busy}
                  aria-pressed={c.status === s}
                  onClick={() => void setStatus(s)}
                  className={`h-9 border px-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed ${
                    c.status === s ? "border-primary bg-primary text-white" : "border-border hover:bg-surface-2 disabled:opacity-50 disabled:hover:bg-transparent"
                  }`}
                  data-testid={`cstatus-${s}`}
                >
                  {td(`cstatus_${s}`, s)}
                </button>
              ))}
            </div>
          </Card>
        </div>

        <div className="grid min-w-0 content-start gap-6 lg:col-span-2">
          <Card title={t("clDetailsCard")} id="details-title">
            <dl className="grid gap-4 text-sm sm:grid-cols-2">
              <Row label={t("clLocation")} testId="client-location">
                {[c.city, c.country].filter(Boolean).length ? <span dir="auto">{[c.city, c.country].filter(Boolean).join(lang === "ar" ? "، " : ", ")}</span> : dash}
              </Row>
              <Row label={t("clIndustry")}>{c.industry ? <span dir="auto">{c.industry}</span> : dash}</Row>
              <Row label={t("clSource")}>{td(`csource_${c.source}`, c.source)}</Row>
              <Row label={t("clOwner")} testId="client-owner">
                {c.owner?.full_name ?? dash}
              </Row>
              <Row label={t("clAdded")}>
                <span className="tabular-nums">{formatDateTime(lang, c.created_at)}</span>
              </Row>
              <Row label={t("clAddedBy")}>{c.created_by?.full_name ?? dash}</Row>
            </dl>
          </Card>

          <QuotationsCard clientId={c.id} />
          <InvoicesCard clientId={c.id} />

          <Card title={t("clNotes")} id="notes-title">
            {c.notes ? (
              <p dir="auto" className="whitespace-pre-line text-sm leading-relaxed" data-testid="client-notes">
                {c.notes}
              </p>
            ) : (
              <p className="text-sm text-muted">{t("clNoNotes")}</p>
            )}
          </Card>

          <ClientProjects client={c} />
          <p className="border border-dashed border-border p-3 text-sm text-muted">{t("clComingLinks")}</p>
        </div>
      </div>

      <div className="mt-6">
        <RecordMessages target={{ client_id: c.id }} kinds={["support_reply"]} testId="client-messages" />
      </div>

      <div className="mt-6">
        <History client={c} version={version} />
      </div>

      <Dialog title={t("clEdit")} open={dialog === "edit"} onClose={() => setDialog(null)} testId="client-dialog" wide>
        <ClientForm
          initial={c}
          onCancel={() => setDialog(null)}
          onSaved={(n) => {
            setDialog(null);
            saved(n);
          }}
        />
      </Dialog>
      <ConfirmDialog
        open={dialog === "delete"}
        title={t("clDelete")}
        message={t("clDeleteConfirm", { name: c.name })}
        confirmLabel={t("clDelete")}
        danger
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setDialog(null)}
      />
    </>
  );
}
