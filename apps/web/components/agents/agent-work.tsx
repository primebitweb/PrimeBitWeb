"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useCallback, useState } from "react";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, inputClass, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { WARNINGS_KEY } from "@/components/quotations/quotation-detail";
import { useApi } from "@/hooks/use-api";
import {
  addAgentNote,
  applyAgentPlan,
  type AgentDetail,
  QUAL_CRITERIA,
  type DevStep,
  type SiteAudit,
  type WebsiteCheck,
  type AgentMemoryItem,
  type AgentRuntime,
  type AgentTaskDetail,
  type AgentTaskKind,
  deleteAgentMemory,
  getAgentMemory,
  getAgentTask,
  listAgentTasks,
  listLeads,
  listProjects,
  quotationFromTask,
  runAgentTask,
  updateAgent,
} from "@/lib/api";
import { formatDateTime, formatNumber, formatShortDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const REF_RE = /\b(?:TSK|PRJ|APR)-\d{4,}\b/;
// kept from Phase 7 so existing tests and bookmarks of these buttons keep working
const KIND_TESTID: Partial<Record<AgentTaskKind, string>> = { daily_brief: "run-daily", weekly_report: "run-weekly" };

function Section({ title, children, testId }: { title: string; children: ReactNode; testId?: string }) {
  return (
    <section className="grid min-w-0 gap-2" data-testid={testId}>
      <h3 className="label">{title}</h3>
      {children}
    </section>
  );
}

/** A task code from the report; marked when the runtime did not find it in the data it gave the model. */
function Ref({ code, unknown }: { code: string | null; unknown: Set<string> }) {
  const { t } = usePrefs();
  if (!code || !REF_RE.test(code)) return null;
  const bad = unknown.has(code);
  return (
    <>
      {" "}
      <bdi
      dir="ltr"
      className={`inline-block border px-1 font-mono text-[11px] ${bad ? "border-danger text-danger" : "border-border text-muted"}`}
      title={bad ? t("rpUnknownBadge") : undefined}
      data-testid={bad ? "ref-unknown" : "ref-ok"}
    >
      {code}
      {bad && " ⚠"}
      </bdi>
    </>
  );
}

/** The structured report and how it was checked. */
export function TaskReport({ task, agentKey, onChanged }: { task: AgentTaskDetail; agentKey?: string; onChanged?: (t: AgentTaskDetail) => void }) {
  const { t, td, lang } = usePrefs();
  const n = (v: number) => formatNumber(lang, v);
  const r = task.report;
  const unknown = new Set(task.checks.unknown_refs ?? []);
  const meta = [
    task.model_used && <bdi key="m" dir="ltr" className="font-mono">{task.model_used}</bdi>,
    task.latency_ms !== null && <bdi key="t">{t("aiMs", { n: n(task.latency_ms) })}</bdi>,
    task.total_tokens !== null && <bdi key="k">{t("aiTokensN", { n: n(task.total_tokens) })}</bdi>,
  ].filter(Boolean);

  return (
    <div className="grid min-w-0 gap-5" data-testid="task-report">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <bdi className="font-mono">{task.code}</bdi>
        <span>·</span>
        <span>{td(`kind_${task.kind}`, task.kind)}</span>
        <span>·</span>
        <bdi className="tabular-nums">{formatDateTime(lang, task.finished_at ?? task.started_at)}</bdi>
        {meta.length > 0 && <span>·</span>}
        {meta.map((m, i) => (
          <span key={i}>
            {i > 0 && " · "}
            {m}
          </span>
        ))}
      </div>
      {task.input_text && (
        <p className="border-s-2 border-border ps-3 text-sm text-muted" dir="auto">
          {task.input_text}
        </p>
      )}

      {task.status === "failed" && (
        <div role="alert" className="border border-danger bg-danger-soft p-4 text-sm" data-testid="task-failed">
          <p className="font-semibold text-danger">{t("rpFailed")}</p>
          <p className="mt-1">{td(`err_${task.error_code}`, task.error_message ?? task.error_code ?? "")}</p>
        </div>
      )}

      {r && (
        <>
          {r.answer && (
            <Section title={t("rpAnswer")} testId="report-answer">
              <p className="whitespace-pre-line text-sm leading-relaxed" dir="auto">{r.answer}</p>
            </Section>
          )}
          <Section title={t("rpSummary")} testId="report-summary">
            <p className="whitespace-pre-line text-sm leading-relaxed" dir="auto">{r.summary}</p>
          </Section>
          {(r.priorities ?? []).length > 0 && (
            <Section title={t("rpPriorities")} testId="report-priorities">
              <ol className="grid list-decimal gap-2 ps-5 text-sm">
                {(r.priorities ?? []).map((p, i) => (
                  <li key={i} dir="auto">
                    <span className="font-semibold">{p.title}</span>
                    <Ref code={p.ref} unknown={unknown} />
                    {(p.why || p.owner) && (
                      <span className="block text-xs text-muted">
                        {p.why}
                        {p.why && p.owner && " · "}
                        {p.owner}
                      </span>
                    )}
                  </li>
                ))}
              </ol>
            </Section>
          )}
          {(r.deadlines ?? []).length > 0 && (
            <Section title={t("rpDeadlines")} testId="report-deadlines">
              <ul className="grid gap-1.5 text-sm">
                {(r.deadlines ?? []).map((d, i) => (
                  <li key={i} className="flex flex-wrap items-center gap-2" dir="auto">
                    <Badge tone={d.state === "overdue" ? "danger" : d.state === "today" ? "warn" : "neutral"}>{td(`dstate_${d.state}`, d.state)}</Badge>
                    <span>{d.title}</span>
                    <Ref code={d.ref} unknown={unknown} />
                    {(d.due || d.owner) && (
                      <span className="text-xs text-muted">
                        <bdi>{d.due}</bdi>
                        {d.due && d.owner && " · "}
                        {d.owner}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {(r.escalations ?? []).length > 0 && (
            <Section title={t("rpEscalations")} testId="report-escalations">
              <ul className="grid gap-3">
                {(r.escalations ?? []).map((e, i) => (
                  <li key={i} className={`border-s-2 ps-3 text-sm ${e.urgency === "high" ? "border-danger" : e.urgency === "medium" ? "border-warn" : "border-border"}`} dir="auto">
                    <p className="flex flex-wrap items-center gap-2 font-semibold">
                      {e.decision}
                      <Badge tone={e.urgency === "high" ? "danger" : e.urgency === "medium" ? "warn" : "neutral"}>{td(`urgency_${e.urgency}`, e.urgency)}</Badge>
                    </p>
                    {e.options.length > 0 && (
                      <p className="mt-1 text-xs text-muted">
                        {t("rpOptions")}: {e.options.join(" · ")}
                      </p>
                    )}
                    {e.recommendation && (
                      <p className="mt-1 text-xs">
                        <span className="text-muted">{t("rpRecommendation")}:</span> {e.recommendation}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            </Section>
          )}
          <ProjectSections task={task} unknown={unknown} />
          <SalesSections task={task} />
          <ResearchSections task={task} />
          <DevSections task={task} />
          {r.risks.length > 0 && (
            <Section title={t("rpRisks")}>
              <ul className="grid list-disc gap-1 ps-5 text-sm">{r.risks.map((x, i) => <li key={i} dir="auto">{x}</li>)}</ul>
            </Section>
          )}
          {r.missing_data.length > 0 && (
            <Section title={t("rpMissing")}>
              <ul className="grid list-disc gap-1 ps-5 text-sm text-muted">{r.missing_data.map((x, i) => <li key={i} dir="auto">{x}</li>)}</ul>
            </Section>
          )}
        </>
      )}

      {agentKey && task.kind === "project_plan" && task.report?.plan && task.report.plan.length > 0 && <PlanCard task={task} agentKey={agentKey} onChanged={onChanged} />}
      <Checks task={task} />
    </div>
  );
}

const SEVERITY_TONE = { high: "danger", medium: "warn", low: "neutral" } as const;

/** WordPress Developer parts of a report: the site's technical picture, findings, plan with hours, code drafts, tests. */
function DevSections({ task }: { task: AgentTaskDetail }) {
  const { t, td } = usePrefs();
  const r = task.report;
  const audit = task.tools.find((x) => x.key === "site.audit" && x.ok)?.data as SiteAudit | undefined;
  if (!r || (!r.findings && !r.code && !audit && task.kind !== "implementation_plan")) return null;
  const steps = task.kind === "site_audit" || task.kind === "implementation_plan" || (task.kind === "question" && !!r.findings) ? ((r.plan ?? []) as unknown as DevStep[]) : [];
  const read = new Map((audit?.pages ?? []).map((p) => [normUrl(p.url), p.url]));
  const risky = new Map((task.checks.risky_code ?? []).map((x) => [x.draft, x.patterns]));
  const order = { high: 0, medium: 1, low: 2 } as const;
  const findings = [...(r.findings ?? [])].sort((a, b) => order[a.severity] - order[b.severity]);
  const wp = audit?.wordpress;
  const sec = audit?.security;
  const home = audit?.pages?.[0];
  return (
    <>
      {audit && (
        <Section title={t("wdSite")} testId="report-site">
          {!audit.site ? (
            <p className="text-sm text-muted">{t("wdNoSite")}</p>
          ) : !home ? (
            <p className="text-sm text-danger">{t("rsUnreadable")}</p>
          ) : (
            <div className="grid gap-2 text-sm">
              <p className="flex flex-wrap gap-1.5" data-testid="site-wordpress">
                {wp?.detected ? <Badge tone="primary">WordPress {wp.version ?? ""}</Badge> : <Badge>{t("wdNotWordpress")}</Badge>}
                {wp?.woocommerce && <Badge tone="primary">WooCommerce {wp.woocommerce_version ?? ""}</Badge>}
                {(wp?.themes ?? []).map((x) => (
                  <Badge key={x}>{t("wdTheme")}: {x}</Badge>
                ))}
                <Badge tone={sec?.https ? "accent" : "danger"}>{sec?.https ? "HTTPS" : t("rsNoHttps")}</Badge>
                {sec?.x_powered_by && <Badge tone="warn">{sec.x_powered_by}</Badge>}
              </p>
              {(wp?.plugins ?? []).length > 0 && (
                <p className="text-xs" data-testid="site-plugins">
                  <span className="text-muted">{t("wdPlugins", { n: wp?.plugins.length ?? 0 })}: </span>
                  <bdi dir="ltr" className="font-mono">{wp?.plugins.map((p) => (p.version ? `${p.name} ${p.version}` : p.name)).join(" · ")}</bdi>
                </p>
              )}
              <p className="flex flex-wrap gap-1.5 text-xs" data-testid="site-headers">
                {Object.entries(sec?.headers ?? {}).map(([k, on]) => (
                  <Badge key={k} tone={on ? "accent" : "neutral"}>
                    {on ? "✓" : "✗"} {td(`hdr_${k}`, k)}
                  </Badge>
                ))}
              </p>
              <p className="text-xs text-muted" data-testid="site-speed">
                {t("wdSpeed", { ms: home.ms ?? 0, kb: home.size_kb, scripts: home.scripts, blocking: home.render_blocking_scripts, styles: home.styles, images: home.images, noalt: home.images_without_alt })}
                {home.mixed_content > 0 && ` · ${t("wdMixed", { n: home.mixed_content })}`}
              </p>
            </div>
          )}
        </Section>
      )}
      {findings.length > 0 && (
        <Section title={t("wdFindings")} testId="report-findings">
          <ul className="grid gap-2.5">
            {findings.map((f, i) => (
              <li key={i} className={`border-s-2 ps-3 text-sm ${f.severity === "high" ? "border-danger" : f.severity === "medium" ? "border-warn" : "border-border"}`} dir="auto">
                <p className="flex flex-wrap items-center gap-2 font-semibold">
                  {f.title}
                  <Badge tone={SEVERITY_TONE[f.severity]}>{td(`sev_${f.severity}`, f.severity)}</Badge>
                  <Badge>{td(`area_${f.area}`, f.area)}</Badge>
                  {f.hours !== null && <span className="text-xs font-normal text-muted tabular-nums">{t("wdHours", { n: f.hours })}</span>}
                </p>
                {f.evidence && <p className="mt-0.5 text-xs text-muted">{f.evidence}</p>}
                {f.fix && (
                  <p className="mt-0.5 text-xs">
                    <span className="font-semibold">{t("wdFix")}: </span>
                    {f.fix}
                  </p>
                )}
                {f.source && !read.has(normUrl(f.source)) && (task.checks.unknown_sources ?? []).includes(f.source) && (
                  <p className="text-xs text-danger">⚠ {t("rsUnknownSource")}: {f.source}</p>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {(r.strengths ?? []).length > 0 && (
        <Section title={t("wdStrengths")} testId="report-strengths">
          <ul className="grid list-disc gap-1 ps-5 text-sm">{(r.strengths ?? []).map((x, i) => <li key={i} dir="auto">{x}</li>)}</ul>
        </Section>
      )}
      {steps.length > 0 && (
        <Section title={t("wdPlan")} testId="report-dev-plan">
          <ol className="grid gap-1.5 text-sm">
            {steps.map((s, i) => (
              <li key={i} dir="auto">
                <span className="font-semibold">
                  {i + 1}. {s.step}
                </span>
                {s.hours !== null && <span className="ms-2 text-xs text-muted tabular-nums">{t("wdHours", { n: s.hours })}</span>}
                {s.details && <span className="block text-xs text-muted">{s.details}</span>}
              </li>
            ))}
          </ol>
        </Section>
      )}
      {task.checks.estimate_hours !== undefined && (
        <p className="text-sm" data-testid="report-hours">
          <span className="font-semibold">{t("wdTotalHours", { n: task.checks.estimate_hours })}</span>{" "}
          <span className="text-xs text-muted">{t("wdTotalHint")}</span>
        </p>
      )}
      {(r.code ?? []).length > 0 && (
        <Section title={t("wdCode")} testId="report-code">
          <ul className="grid min-w-0 gap-3">
            {(r.code ?? []).map((c, i) => (
              <li key={i} className="min-w-0 border border-border" data-testid="code-draft">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border p-2">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-semibold" dir="auto">
                    <Badge>{c.language}</Badge>
                    {c.title}
                    {c.where && <span className="text-xs font-normal text-muted">→ <bdi dir="ltr" className="font-mono">{c.where}</bdi></span>}
                  </p>
                  <CopyButton text={c.code} />
                </div>
                {risky.has(i) && (
                  <p className="bg-danger-soft px-3 py-1.5 text-xs text-danger" data-testid="code-risky">
                    ⚠ {t("wdRisky", { patterns: (risky.get(i) ?? []).join(", ") })}
                  </p>
                )}
                <pre dir="ltr" className="max-h-80 max-w-full overflow-auto p-3 text-start font-mono text-xs leading-relaxed whitespace-pre"><code>{c.code}</code></pre>
                {c.how_to_test && <p className="border-t border-border p-2 text-xs text-muted" dir="auto">{t("wdHowToTest")}: {c.how_to_test}</p>}
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted">{t("wdCodeNote")}</p>
        </Section>
      )}
      {(r.tests ?? []).length > 0 && (
        <Section title={t("wdTests")} testId="report-tests">
          <ul className="grid list-disc gap-1 ps-5 text-sm">{(r.tests ?? []).map((x, i) => <li key={i} dir="auto">{x}</li>)}</ul>
        </Section>
      )}
    </>
  );
}

const LEVEL_TONE = { strong: "accent", some: "warn", none: "neutral", unknown: "neutral" } as const;

/** A page address as people read it: no "https://", Arabic letters instead of %d8%a7… (the link itself is unchanged). */
const readableUrl = (u: string) => {
  let out = u.replace(/^https?:\/\//, "");
  try {
    out = decodeURI(out);
  } catch {
    /* a malformed address is shown as it is */
  }
  return out;
};

const normUrl = (u: string) => u.trim().toLowerCase().split("#")[0].replace(/^https?:\/\/(www\.)?/, "").replace(/\/+$/, "");

/** Sales Researcher parts of a report: score, qualification, sourced facts, opportunities, and the website that was read. */
function ResearchSections({ task }: { task: AgentTaskDetail }) {
  const { t, td } = usePrefs();
  const r = task.report;
  const web = task.tools.find((x) => x.key === "website.check" && x.ok)?.data as WebsiteCheck | undefined;
  if (!r || (!r.qualification && !r.facts && !web)) return null;
  const read = new Map((web?.pages ?? []).map((p) => [normUrl(p.url), p.url]));
  const bad = new Set(task.checks.unknown_sources ?? []);
  // A source is a link only when it is a page that was actually read; anything else stays text.
  const Source = ({ s }: { s: string | null }) => {
    if (!s) return <span className="text-muted">{t("rsNoSource")}</span>;
    const page = read.get(normUrl(s));
    if (page)
      return (
        <a href={page} target="_blank" rel="noopener noreferrer nofollow" className="break-all text-primary hover:underline" dir="ltr">
          {readableUrl(page)}
        </a>
      );
    return bad.has(s) ? (
      <bdi className="text-danger" title={t("rsUnknownSource")}>
        {s} ⚠
      </bdi>
    ) : (
      <span className="text-muted">{t("rsRecord")}</span>
    );
  };
  const score = task.checks.score;
  const q = r.qualification ?? {};
  return (
    <>
      {score !== undefined && (
        <Section title={t("rsScore")} testId="report-score">
          <p className="flex flex-wrap items-baseline gap-3">
            <span className={`text-3xl font-bold tabular-nums ${score >= 60 ? "text-accent" : score >= 35 ? "text-warn" : "text-muted"}`} data-testid="score-value">
              {score}
            </span>
            <span className="text-sm text-muted">/ 100 · {t("rsScoreHint")}</span>
          </p>
        </Section>
      )}
      {Object.keys(q).length > 0 && (
        <Section title={t("rsQualification")} testId="report-qualification">
          <ul className="grid gap-2 text-sm">
            {QUAL_CRITERIA.map((k) => {
              const c = q[k];
              return (
                <li key={k} className="grid gap-0.5 sm:grid-cols-[150px_1fr]">
                  <span className="flex items-center gap-2 font-semibold">
                    {t(`qual_${k}`)} <Badge tone={LEVEL_TONE[c?.level ?? "unknown"]}>{td(`level_${c?.level ?? "unknown"}`, c?.level ?? "unknown")}</Badge>
                  </span>
                  <span className="text-xs" dir="auto">
                    {c?.evidence ?? "—"}
                    {c?.evidence && (
                      <span className="text-muted">
                        {" · "}
                        <Source s={c.source} />
                      </span>
                    )}
                  </span>
                </li>
              );
            })}
          </ul>
        </Section>
      )}
      {(r.facts ?? []).length > 0 && (
        <Section title={t("rsFacts")} testId="report-facts">
          <ul className="grid gap-1.5 text-sm">
            {(r.facts ?? []).map((f, i) => (
              <li key={i} dir="auto">
                {f.fact}
                <span className="block text-xs">
                  <Source s={f.source} />
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {(r.opportunities ?? []).length > 0 && (
        <Section title={t("rsOpportunities")} testId="report-opportunities">
          <ul className="grid gap-1.5 text-sm">
            {(r.opportunities ?? []).map((o, i) => (
              <li key={i} dir="auto">
                <span className="font-semibold">{o.service}</span>
                {o.why && <span className="block text-xs text-muted">{o.why}</span>}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {(r.questions ?? []).length > 0 && (
        <Section title={t("rsQuestions")} testId="report-questions">
          <ul className="grid list-disc gap-1 ps-5 text-sm">{(r.questions ?? []).map((x, i) => <li key={i} dir="auto">{x}</li>)}</ul>
        </Section>
      )}
      {web && (
        <Section title={t("rsWebsite")} testId="report-website">
          {!web.site ? (
            <p className="text-sm text-muted">{t("rsNoWebsite")}</p>
          ) : (
            <div className="grid gap-2 text-sm">
              <p className="flex flex-wrap gap-2">
                {(web.platform ?? []).map((p) => (
                  <Badge key={p} tone="primary">{td(`platform_${p}`, p)}</Badge>
                ))}
                <Badge tone={web.https ? "accent" : "danger"}>{web.https ? "HTTPS" : t("rsNoHttps")}</Badge>
                <Badge tone={web.mobile_viewport ? "accent" : "warn"}>{web.mobile_viewport ? t("rsMobileOk") : t("rsNoMobile")}</Badge>
                {web.has_whatsapp_link && <Badge>{t("rsWhatsapp")}</Badge>}
                {(web.social ?? []).map((s) => (
                  <Badge key={s}>{s}</Badge>
                ))}
              </p>
              <ul className="grid gap-1 text-xs" data-testid="website-pages">
                {(web.pages ?? []).map((p) => (
                  <li key={p.url} className="flex flex-wrap items-center gap-2">
                    <a href={p.url} target="_blank" rel="noopener noreferrer nofollow" className="break-all text-primary hover:underline" dir="ltr">
                      {readableUrl(p.url)}
                    </a>
                    <span className="text-muted tabular-nums" dir="ltr">
                      {p.status} · {p.ms} ms
                    </span>
                    {p.title && <bdi className="text-muted">{p.title}</bdi>}
                  </li>
                ))}
              </ul>
              {(web.blocked_by_robots ?? []).length > 0 && (
                <p className="text-xs text-muted" data-testid="website-robots">
                  {t("rsRobots", { n: (web.blocked_by_robots ?? []).length })}
                </p>
              )}
              {(web.errors ?? []).length > 0 && (web.pages ?? []).length === 0 && <p className="text-xs text-danger">{t("rsUnreadable")}</p>}
            </div>
          )}
        </Section>
      )}
    </>
  );
}

const RISK_TONE = { low: "neutral", medium: "warn", high: "danger" } as const;

/** Sales Manager parts of a report: next step per lead, follow-ups, performance, strategy and drafts. */
function SalesSections({ task }: { task: AgentTaskDetail }) {
  const { t, td, lang } = usePrefs();
  const r = task.report;
  const badLeads = new Set((task.checks.unknown_leads ?? []).map((x) => x.trim().toLowerCase()));
  const amounts = task.checks.unverified_amounts ?? [];
  if (!r) return null;
  const LeadName = ({ name }: { name: string }) => {
    const bad = badLeads.has(name.trim().toLowerCase());
    return (
      <bdi className={bad ? "font-semibold text-danger" : "font-semibold"} title={bad ? t("rpUnknownLead") : undefined}>
        {name}
        {bad && " ⚠"}
      </bdi>
    );
  };
  const steps = (list: typeof r.leads, testId: string, title: string) =>
    (list ?? []).length > 0 && (
      <Section title={title} testId={testId}>
        <ul className="grid gap-2 text-sm">
          {(list ?? []).map((x, i) => (
            <li key={i} dir="auto">
              <span className="flex flex-wrap items-center gap-2">
                <LeadName name={x.name} />
                {x.stage && <span className="text-xs text-muted">{td(`lstage_${x.stage}`, x.stage)}</span>}
                {testId === "report-leads" && <Badge tone={RISK_TONE[x.risk] ?? "neutral"}>{td(`risk_${x.risk}`, x.risk)}</Badge>}
              </span>
              <span className="block text-xs">
                {x.next_step}
                {x.when && (
                  <>
                    {" · "}
                    <bdi className="tabular-nums text-muted">{x.when}</bdi>
                  </>
                )}
              </span>
              {x.why && <span className="block text-xs text-muted">{x.why}</span>}
            </li>
          ))}
        </ul>
      </Section>
    );
  return (
    <>
      {steps(r.follow_ups, "report-follow-ups", t("rpFollowUps"))}
      {steps(r.leads, "report-leads", t("rpLeads"))}
      {(r.insights ?? []).length > 0 && (
        <Section title={t("rpInsights")} testId="report-insights">
          <ul className="grid list-disc gap-1 ps-5 text-sm">{(r.insights ?? []).map((x, i) => <li key={i} dir="auto">{x}</li>)}</ul>
        </Section>
      )}
      {(r.strategy ?? []).length > 0 && (
        <Section title={t("rpStrategy")} testId="report-strategy">
          <ol className="grid list-decimal gap-1 ps-5 text-sm">{(r.strategy ?? []).map((x, i) => <li key={i} dir="auto">{x}</li>)}</ol>
        </Section>
      )}
      {(r.drafts ?? []).length > 0 && (
        <Section title={t("rpDrafts")} testId="report-drafts">
          {amounts.length > 0 && (
            <p className="text-sm text-danger" data-testid="drafts-amounts">
              ⚠ {t("rpUnverifiedAmounts", { amounts: amounts.map((n) => formatNumber(lang, n)).join("، ") })}
            </p>
          )}
          <ul className="grid gap-3">
            {(r.drafts ?? []).map((d, i) => (
              <li key={i} className="border border-border p-3" data-testid="draft">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-semibold" dir="auto">
                    <Badge>{td(`draft_${d.type}`, d.type)}</Badge>
                    {d.title}
                  </p>
                  <span className="flex flex-wrap gap-1.5">
                    {(d.type === "quotation" || d.type === "proposal") && task.lead && <MakeQuotation taskId={task.id} draft={i} />}
                    <CopyButton text={d.content} />
                  </span>
                </div>
                <p className="mt-2 whitespace-pre-line text-sm leading-relaxed" dir="auto">{d.content}</p>
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted">{t("rpDraftsNote")}</p>
        </Section>
      )}
    </>
  );
}

/** Start a draft quotation from this draft: the platform takes the lead and prices the SRV- codes it names from the catalog. */
function MakeQuotation({ taskId, draft }: { taskId: string; draft: number }) {
  const { t } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorText = useApiErrorText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!session.can("quotations.manage")) return null;
  async function make() {
    setBusy(true);
    setError(null);
    try {
      const q = await quotationFromTask(taskId, draft);
      try {
        if (q.warnings.length) sessionStorage.setItem(WARNINGS_KEY(q.id), JSON.stringify(q.warnings));
      } catch {
        /* storage unavailable: the quotation still opens */
      }
      router.push(`/quotations/${q.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }
  return (
    <>
      <Button className="h-7 px-2 text-xs" onClick={() => void make()} disabled={busy} data-testid="draft-to-quotation">
        {t("qFromDraft")}
      </Button>
      {error && <span role="alert" className="text-xs text-danger">{error}</span>}
    </>
  );
}

function CopyButton({ text }: { text: string }) {
  const { t } = usePrefs();
  const [done, setDone] = useState(false);
  return (
    <Button
      className="h-7 px-2 text-xs"
      onClick={() => {
        void navigator.clipboard?.writeText(text).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        });
      }}
      data-testid="draft-copy"
    >
      {done ? t("copied") : t("copy")}
    </Button>
  );
}

const HEALTH_TONE = { on_track: "accent", at_risk: "warn", off_track: "danger" } as const;

/** Project Manager parts of a report: project health, blockers and who should take unassigned work. */
function ProjectSections({ task, unknown }: { task: AgentTaskDetail; unknown: Set<string> }) {
  const { t, td, lang } = usePrefs();
  const r = task.report;
  const badPeople = new Set((task.checks.unknown_people ?? []).map((x) => x.trim().toLowerCase()));
  if (!r) return null;
  const Person = ({ name }: { name: string | null }) =>
    name ? (
      <bdi className={badPeople.has(name.trim().toLowerCase()) ? "text-danger" : "font-semibold"} title={badPeople.has(name.trim().toLowerCase()) ? t("rpUnknownPerson") : undefined}>
        {name}
        {badPeople.has(name.trim().toLowerCase()) && " ⚠"}
      </bdi>
    ) : null;
  return (
    <>
      {(r.projects ?? []).length > 0 && (
        <Section title={t("rpProjects")} testId="report-projects">
          <ul className="grid gap-3">
            {(r.projects ?? []).map((p, i) => (
              <li key={i} className={`border-s-2 ps-3 text-sm ${p.health === "off_track" ? "border-danger" : p.health === "at_risk" ? "border-warn" : "border-accent"}`} dir="auto">
                <p className="flex flex-wrap items-center gap-2 font-semibold">
                  {p.name}
                  <Ref code={p.ref} unknown={unknown} />
                  <Badge tone={HEALTH_TONE[p.health] ?? "neutral"}>{td(`health_${p.health}`, p.health)}</Badge>
                </p>
                {p.why && <p className="mt-1 text-xs text-muted">{p.why}</p>}
                {p.next_steps.length > 0 && (
                  <ul className="mt-1 grid list-disc gap-0.5 ps-5 text-xs">{p.next_steps.map((x, j) => <li key={j}>{x}</li>)}</ul>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {(r.blockers ?? []).length > 0 && (
        <Section title={t("rpBlockers")} testId="report-blockers">
          <ul className="grid gap-2 text-sm">
            {(r.blockers ?? []).map((b, i) => (
              <li key={i} dir="auto">
                <span className="font-semibold">{b.title}</span>
                <Ref code={b.ref} unknown={unknown} />
                {(b.owner || b.suggestion) && (
                  <span className="block text-xs text-muted">
                    {b.owner}
                    {b.owner && b.suggestion && " · "}
                    {b.suggestion}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {(r.assignments ?? []).length > 0 && (
        <Section title={t("rpAssignments")} testId="report-assignments">
          <ul className="grid gap-1.5 text-sm">
            {(r.assignments ?? []).map((a, i) => (
              <li key={i} dir="auto">
                {a.title}
                <Ref code={a.ref} unknown={unknown} /> {lang === "ar" ? "←" : "→"} <Person name={a.owner} />
                {a.why && <span className="block text-xs text-muted">{a.why}</span>}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </>
  );
}

/** A Project Manager's plan: a draft until someone adds the chosen milestones (and their tasks) to the project. */
function PlanCard({ task, agentKey, onChanged }: { task: AgentTaskDetail; agentKey: string; onChanged?: (t: AgentTaskDetail) => void }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const plan = task.report?.plan ?? [];
  const [chosen, setChosen] = useState<Set<number>>(() => new Set(plan.map((_, i) => i)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const applied = task.checks.applied;
  const canApply = session.can("projects.manage") && session.can("tasks.manage") && !applied && task.project !== null;
  const badPeople = new Set((task.checks.unknown_people ?? []).map((x) => x.trim().toLowerCase()));
  const count = plan.filter((_, i) => chosen.has(i)).reduce((sum, m) => sum + m.tasks.length, 0);

  async function apply() {
    setBusy(true);
    setError(null);
    try {
      const updated = await applyAgentPlan(agentKey, task.id, [...chosen].sort((a, b) => a - b));
      onChanged?.(updated);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title={t("rpPlan")} testId="report-plan">
      {task.project && (
        <p className="text-xs text-muted">
          {t("rpPlanFor")}{" "}
          <Link href={`/projects/${task.project.id}`} className="font-semibold text-primary hover:underline">
            <bdi className="font-mono">{task.project.code}</bdi> <bdi>{task.project.name}</bdi>
          </Link>
        </p>
      )}
      <ol className="grid gap-3">
        {plan.map((m, i) => (
          <li key={i} className="border border-border p-3" data-testid="plan-milestone">
            <label className="flex items-start gap-2">
              {canApply && (
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={chosen.has(i)}
                  onChange={(e) =>
                    setChosen((prev) => {
                      const next = new Set(prev);
                      if (e.target.checked) next.add(i);
                      else next.delete(i);
                      return next;
                    })
                  }
                  data-testid="plan-choose"
                />
              )}
              <span className="flex flex-wrap items-center gap-2 text-sm font-semibold" dir="auto">
                {i + 1}. {m.title}
                {m.due && <bdi className="text-xs font-normal text-muted tabular-nums">{m.due}</bdi>}
              </span>
            </label>
            {m.tasks.length > 0 && (
              <ul className="mt-2 grid gap-1.5 ps-6 text-sm">
                {m.tasks.map((x, j) => (
                  <li key={j} dir="auto">
                    <span className="flex flex-wrap items-center gap-2">
                      {x.title}
                      {x.priority !== "normal" && <Badge tone={x.priority === "urgent" || x.priority === "high" ? "warn" : "neutral"}>{td(`ppriority_${x.priority}`, x.priority)}</Badge>}
                    </span>
                    <span className="block text-xs text-muted">
                      {[
                        x.due && <bdi key="d" className="tabular-nums">{x.due}</bdi>,
                        x.owner && (
                          <bdi key="o" className={badPeople.has(x.owner.trim().toLowerCase()) ? "text-danger" : undefined}>
                            {x.owner}
                            {badPeople.has(x.owner.trim().toLowerCase()) && ` ⚠ ${t("rpWillBeUnassigned")}`}
                          </bdi>
                        ),
                        x.acceptance && <span key="a">{t("rpAcceptance")}: {x.acceptance}</span>,
                      ]
                        .filter(Boolean)
                        .map((part, k) => (
                          <span key={k}>
                            {k > 0 && " · "}
                            {part}
                          </span>
                        ))}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>
      {applied ? (
        <p className="text-sm text-accent" data-testid="plan-applied">
          ✓ {t("rpPlanApplied", { by: applied.by, when: formatDateTime(lang, applied.at), n: applied.tasks.length })}{" "}
          {applied.tasks.length > 0 && <bdi className="font-mono text-xs text-muted">{applied.tasks.join(" ")}</bdi>}
        </p>
      ) : canApply ? (
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" disabled={busy || chosen.size === 0} onClick={() => void apply()} data-testid="plan-apply">
            {t("rpPlanApply", { m: chosen.size, n: count })}
          </Button>
          <span className="text-xs text-muted">{t("rpPlanDraft")}</span>
        </div>
      ) : (
        <p className="text-xs text-muted">{t("rpPlanDraft")}</p>
      )}
      {error && (
        <p role="alert" className="text-sm text-danger" data-testid="plan-error">
          {error}
        </p>
      )}
    </Section>
  );
}

function Checks({ task }: { task: AgentTaskDetail }) {
  const { t, td, lang } = usePrefs();
  const n = (v: number) => formatNumber(lang, v);
  const c = task.checks;
  const unknown = c.unknown_refs ?? [];
  return (
    <section className="grid gap-3 border-t border-border pt-4 text-sm" data-testid="report-checks">
      <h3 className="label">{t("rpChecks")}</h3>
      {task.report && (
        <p className={unknown.length ? "text-danger" : "text-accent"} data-testid="checks-refs">
          {unknown.length
            ? t("rpUnknownRefs", { refs: unknown.join("، ") })
            : `✓ ${t("rpRefsOk", { n: n((c.refs_checked ?? []).length) })}`}
        </p>
      )}
      <div>
        <p className="text-xs text-muted">{t("rpTools")}</p>
        <ul className="mt-1 flex flex-wrap gap-1.5" data-testid="checks-tools">
          {task.tools.map((x) => (
            <li key={x.key}>
              <Badge tone={x.ok ? "accent" : x.permitted ? "danger" : "warn"}>
                {td(`tool_${x.key}`, x.key)}
                {!x.ok && ` — ${x.permitted ? t("rpToolFailed") : t("rpToolNotPermitted")}`}
                {/* the error's type helps find the cause quickly (it never holds data or secrets) */}
                {!x.ok && x.permitted && x.error && <bdi className="font-mono"> ({x.error})</bdi>}
              </Badge>
            </li>
          ))}
        </ul>
      </div>
      {task.approval_requests.length > 0 && (
        <div data-testid="checks-approvals">
          <p className="text-xs text-muted">{t("rpApprovals")}</p>
          <ul className="mt-1 grid gap-1">
            {task.approval_requests.map((a) => (
              <li key={a.id}>
                <Link href={`/approvals/${a.id}`} className="font-semibold text-primary hover:underline">
                  <bdi className="font-mono">{a.code}</bdi> {a.title}
                </Link>{" "}
                <span className="text-xs text-muted">({td(`astatus_${a.status}`, a.status)})</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {(c.unknown_sources ?? []).length > 0 && (
        <p className="text-danger" data-testid="checks-sources">
          {t("rsUnknownSources", { n: (c.unknown_sources ?? []).length })}
        </p>
      )}
      {(c.unknown_leads ?? []).length > 0 && (
        <p className="text-danger" data-testid="checks-leads">
          {t("rpUnknownLeads", { names: (c.unknown_leads ?? []).join("، ") })}
        </p>
      )}
      {(c.unverified_amounts ?? []).length > 0 && (
        <p className="text-danger" data-testid="checks-amounts">
          {t("rpUnverifiedAmounts", { amounts: (c.unverified_amounts ?? []).map((n) => formatNumber(lang, n)).join("، ") })}
        </p>
      )}
      {(c.unknown_people ?? []).length > 0 && (
        <p className="text-danger" data-testid="checks-people">
          {t("rpUnknownPeople", { names: (c.unknown_people ?? []).join("، ") })}
        </p>
      )}
      {(c.dropped_actions ?? []).length > 0 && (
        <div data-testid="checks-dropped">
          <p className="text-xs text-muted">{t("rpDropped")}</p>
          <ul className="mt-1 grid gap-1 text-xs">
            {(c.dropped_actions ?? []).map((d, i) => (
              <li key={i} dir="auto">
                {td(`perm_${d.action}`, d.action)}: {d.title} — <span className="text-muted">{td(`drop_${d.reason}`, d.reason)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-xs text-muted">{t("rpNothingExecuted")}</p>
    </section>
  );
}

/** Give the employee a task, see the result, browse earlier tasks. */
export function AgentWork({ agent, runtime, onRan }: { agent: AgentDetail; runtime: AgentRuntime; onRan: () => void }) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const errorMessage = useErrorMessage();
  const name = lang === "ar" ? agent.name_ar ?? agent.name : agent.name;
  const [running, setRunning] = useState<AgentTaskKind | null>(null);
  const [question, setQuestion] = useState("");
  const [projectId, setProjectId] = useState("");
  const usesProjects = runtime.project_kinds.length > 0;
  const loadProjects = useCallback(() => (usesProjects ? listProjects({ status: "active", sort: "due", limit: 100 }) : Promise.resolve(null)), [usesProjects]);
  const { state: projects } = useApi(loadProjects);
  const [leadId, setLeadId] = useState("");
  const usesLeads = runtime.lead_kinds.length > 0;
  const loadLeads = useCallback(() => (usesLeads ? listLeads({ stage: "open", sort: "follow_up", limit: 100 }) : Promise.resolve(null)), [usesLeads]);
  const { state: leads } = useApi(loadLeads);
  // kinds that need written input (e.g. an implementation plan's requirement) sit next to the text box
  const textKinds: AgentTaskKind[] = runtime.kinds.filter((k) => runtime.needs_text.includes(k));
  const actions: AgentTaskKind[] = runtime.kinds.filter((k) => k !== "question" && !runtime.needs_text.includes(k));
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState<AgentTaskDetail | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const load = useCallback(() => {
    void version;
    return listAgentTasks(agent.key, 0, 10);
  }, [agent.key, version]);
  const { state } = useApi(load);
  const n = (v: number) => formatNumber(lang, v);
  const m = runtime.metrics;

  const blocked = !runtime.provider_configured ? t("awNoProvider") : agent.status !== "active" ? t("awNotActive", { name }) : null;

  async function go(kind: AgentTaskKind) {
    setRunning(kind);
    setError(null);
    try {
      const pid = runtime.project_kinds.includes(kind) ? projectId : "";
      const lid = runtime.lead_kinds.includes(kind) ? leadId : "";
      const text = kind === "question" || runtime.needs_text.includes(kind) ? question.trim() : undefined;
      const task = await runAgentTask(agent.key, kind, text, pid || undefined, lid || undefined);
      setCurrent(task);
      if (kind === "question" && task.status === "succeeded") setQuestion("");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setRunning(null);
      setVersion((v) => v + 1);
      onRan();
    }
  }

  return (
    <Card title={t("awTitle", { name })} id="work-title">
      <div data-testid="agent-work">
        {blocked ? (
          <p className="border border-dashed border-border p-3 text-sm text-muted" data-testid="work-blocked">
            {blocked}
          </p>
        ) : (
          <div className="grid gap-3">
            {usesProjects && (
              <label className="grid gap-1.5 text-sm font-semibold sm:max-w-md">
                {t("awProject")}
                <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className={inputClass} data-testid="work-project">
                  <option value="">{t("awAllProjects")}</option>
                  {projects.kind === "ready" &&
                    projects.data?.items.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.code} · {p.name}
                      </option>
                    ))}
                </select>
                <span className="text-xs font-normal text-muted">{projectId ? t("awProjectOneHint") : t("awProjectAllHint")}</span>
              </label>
            )}
            {usesLeads && (
              <label className="grid gap-1.5 text-sm font-semibold sm:max-w-md">
                {t("awLead")}
                <select value={leadId} onChange={(e) => setLeadId(e.target.value)} className={inputClass} data-testid="work-lead">
                  <option value="">{t("awAllLeads")}</option>
                  {leads.kind === "ready" &&
                    leads.data?.items.map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.name} · {td(`lstage_${x.stage}`, x.stage)}
                      </option>
                    ))}
                </select>
                <span className="text-xs font-normal text-muted">{leadId ? t("awLeadOneHint") : t("awLeadAllHint")}</span>
              </label>
            )}
            <div className="flex flex-wrap items-center gap-2">
              {actions.map((kind, i) => {
                const needs = (runtime.needs_project.includes(kind) && !projectId) || (runtime.needs_lead.includes(kind) && !leadId);
                return (
                  <Button key={kind} variant={i === 0 ? "primary" : "secondary"} disabled={running !== null || needs} onClick={() => void go(kind)}
                    title={needs ? t(runtime.needs_lead.includes(kind) ? "awChooseLead" : "awChooseProject") : undefined} data-testid={KIND_TESTID[kind] ?? `run-${kind}`}>
                    {td(`kind_${kind}`, kind)}
                  </Button>
                );
              })}
              {runtime.needs_project.some((k) => actions.includes(k)) && !projectId && <span className="text-xs text-muted">{t("awChooseProject")}</span>}
              {runtime.needs_lead.some((k) => actions.includes(k)) && !leadId && <span className="text-xs text-muted">{t("awChooseLead")}</span>}
            </div>
            <form
              className="flex flex-col gap-2 sm:flex-row"
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                if (question.trim()) void go("question");
              }}
            >
              <label className="sr-only" htmlFor="agent-question">{t("awQuestion")}</label>
              <textarea id="agent-question" name="question" dir="auto" rows={2} maxLength={2000} value={question} onChange={(e) => setQuestion(e.target.value)}
                placeholder={textKinds.length ? t("awQuestionOrNeedPh") : t("awQuestionPh")} className={`${inputClass} h-auto min-w-0 flex-1 py-2`} data-testid="question-input" />
              <Button type="submit" disabled={running !== null || !question.trim()} data-testid="run-question">
                {t("awAsk")}
              </Button>
              {textKinds.map((kind) => {
                const needs = runtime.needs_project.includes(kind) && !projectId;
                return (
                  <Button key={kind} type="button" variant="primary" disabled={running !== null || !question.trim() || needs}
                    title={needs ? t("awChooseProject") : !question.trim() ? t("awWriteNeed") : undefined}
                    onClick={() => void go(kind)} data-testid={`run-${kind}`}>
                    {td(`kind_${kind}`, kind)}
                  </Button>
                );
              })}
            </form>
            {running && (
              <p role="status" className="flex items-center gap-2 text-sm text-muted" data-testid="work-running">
                <span className="h-2 w-2 animate-pulse rounded-full bg-primary" aria-hidden />
                {t("awWorking", { name })}
              </p>
            )}
            {error && (
              <p role="alert" className="text-sm text-danger" data-testid="work-error">
                {error}
              </p>
            )}
          </div>
        )}

        {current && (
          <div className="mt-5 border-t border-border pt-5">
            <TaskReport task={current} agentKey={agent.key} onChanged={setCurrent} />
          </div>
        )}

        <div className="mt-6 border-t border-border pt-4">
          <p className="flex flex-wrap items-baseline justify-between gap-2">
            <span className="label">{t("awHistory")}</span>
            <span className="text-xs text-muted tabular-nums" data-testid="work-metrics">
              {t("awMetrics", { n: n(m.tasks_30d), ok: n(m.succeeded_30d), s: m.avg_latency_ms !== null ? t("aiMs", { n: n(m.avg_latency_ms) }) : "—", tokens: n(m.tokens_30d) })}
            </span>
          </p>
          {state.kind === "loading" && <Skeleton className="mt-2 h-20 w-full" />}
          {state.kind === "error" && <ErrorBox message={errorMessage(state)} />}
          {state.kind === "ready" && state.data.items.length === 0 && <p className="mt-2 text-sm text-muted">{t("awNoTasks")}</p>}
          {state.kind === "ready" && state.data.items.length > 0 && (
            <ul className="mt-2 divide-y divide-border border-y border-border" data-testid="task-history">
              {state.data.items.map((x) => (
                <li key={x.id}>
                  <button type="button" onClick={() => setOpen(x.id)} className="flex w-full flex-wrap items-center justify-between gap-2 py-2.5 text-start hover:bg-surface-2"
                    data-testid="task-row" data-status={x.status}>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold">
                        {td(`kind_${x.kind}`, x.kind)} <bdi className="font-mono text-xs font-normal text-muted">{x.code}</bdi>
                        {x.project && <>{" "}<bdi className="font-mono text-xs font-normal text-primary">{x.project.code}</bdi></>}
                        {x.lead && <>{" "}<bdi className="text-xs font-normal text-primary">{x.lead.name}</bdi></>}
                      </span>
                      <span className="block truncate text-xs text-muted" dir="auto">
                        {x.status === "failed" ? td(`err_${x.error_code}`, x.error_code ?? "") : x.input_text ?? x.summary}
                      </span>
                    </span>
                    <span className="flex items-center gap-2 text-xs text-muted">
                      <bdi className="tabular-nums">{formatShortDateTime(lang, x.started_at)}</bdi>
                      {x.unknown_refs > 0 && <Badge tone="warn">⚠ {n(x.unknown_refs)}</Badge>}
                      <Badge tone={x.status === "succeeded" ? "accent" : x.status === "failed" ? "danger" : "neutral"}>{td(`tstatus_${x.status}`, x.status)}</Badge>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <Dialog title={t("awTask")} open={open !== null} onClose={() => setOpen(null)} testId="task-dialog" wide>
        {open && <TaskLoader key={open} agentKey={agent.key} id={open} />}
      </Dialog>
    </Card>
  );
}

export function TaskLoader({ agentKey, id }: { agentKey: string; id: string }) {
  const errorMessage = useErrorMessage();
  const load = useCallback(() => getAgentTask(agentKey, id), [agentKey, id]);
  const { state, setData } = useApi(load);
  if (state.kind === "loading") return <Skeleton className="h-60 w-full" />;
  if (state.kind === "error") return <ErrorBox message={errorMessage(state)} />;
  return <TaskReport task={state.data} agentKey={agentKey} onChanged={setData} />;
}

/** Memory: notes from people (read before every task) and the employee's recent report summaries. */
export function AgentMemoryCard({ agent, onChanged }: { agent: AgentDetail; onChanged: (a: AgentDetail) => void }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const errorMessage = useErrorMessage();
  const canManage = session.can("agents.manage");
  const load = useCallback(() => getAgentMemory(agent.key), [agent.key]);
  const { state, reload, setData } = useApi(load);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [forget, setForget] = useState<AgentMemoryItem | null>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!note.trim() || state.kind !== "ready") return;
    setBusy(true);
    setError(null);
    try {
      const m = await addAgentNote(agent.key, note.trim());
      setData({ ...state.data, notes: [m, ...state.data.notes] });
      setNote("");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function toggle(enabled: boolean) {
    setBusy(true);
    setError(null);
    try {
      onChanged(await updateAgent(agent.key, { memory_enabled: enabled }));
      void reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove(m: AgentMemoryItem) {
    setBusy(true);
    try {
      await deleteAgentMemory(agent.key, m.id);
      setForget(null);
      void reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title={t("mmTitle")}
      id="memory-title"
      action={
        state.kind === "ready" && (
          <span className="flex items-center gap-2">
            <Badge tone={state.data.enabled ? "accent" : "neutral"}>{state.data.enabled ? t("mmEnabled") : t("mmDisabled")}</Badge>
            {canManage && (
              <Button onClick={() => void toggle(!state.data.enabled)} disabled={busy} data-testid="memory-toggle">
                {state.data.enabled ? t("mmTurnOff") : t("mmTurnOn")}
              </Button>
            )}
          </span>
        )
      }
    >
      <div data-testid="agent-memory">
        <p className="text-xs text-muted">{t("mmHint")}</p>
        {state.kind === "loading" && <Skeleton className="mt-3 h-24 w-full" />}
        {state.kind === "error" && <ErrorBox message={errorMessage(state)} />}
        {state.kind === "ready" && (
          <div className="mt-4 grid gap-5">
            <div>
              <p className="label">{t("mmNotes")}</p>
              {canManage && (
                <form className="mt-2 flex flex-col gap-2 sm:flex-row" onSubmit={(e) => void add(e)}>
                  <label className="sr-only" htmlFor="memory-note">{t("mmAdd")}</label>
                  <input id="memory-note" name="note" dir="auto" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("mmNotePh")}
                    className={`${inputClass} min-w-0 flex-1`} data-testid="memory-input" />
                  <Button type="submit" disabled={busy || !note.trim()} data-testid="memory-add">
                    {t("mmAdd")}
                  </Button>
                </form>
              )}
              {error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
              {state.data.notes.length === 0 ? (
                <p className="mt-2 text-sm text-muted">{t("mmNoNotes")}</p>
              ) : (
                <ul className="mt-2 grid gap-1.5" data-testid="memory-notes">
                  {state.data.notes.map((m) => (
                    <MemoryRow key={m.id} m={m} canManage={canManage} onForget={() => setForget(m)} />
                  ))}
                </ul>
              )}
            </div>
            <div>
              <p className="label">{t("mmReports")}</p>
              {state.data.reports.length === 0 ? (
                <p className="mt-2 text-sm text-muted">—</p>
              ) : (
                <ul className="mt-2 grid gap-1.5" data-testid="memory-reports">
                  {state.data.reports.map((m) => (
                    <MemoryRow key={m.id} m={m} canManage={canManage} onForget={() => setForget(m)} extra={m.expires_at ? t("mmExpires", { date: formatShortDateTime(lang, m.expires_at) }) : undefined} />
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </div>
      <ConfirmDialog open={forget !== null} title={t("mmForget")} message={forget?.content ?? ""} confirmLabel={t("mmForget")} busy={busy} danger
        onConfirm={() => forget && void remove(forget)} onClose={() => setForget(null)} />
    </Card>
  );
}

function MemoryRow({ m, canManage, onForget, extra }: { m: AgentMemoryItem; canManage: boolean; onForget: () => void; extra?: string }) {
  const { t } = usePrefs();
  return (
    <li className="flex items-start justify-between gap-3 border border-border bg-surface-2 px-3 py-2 text-sm">
      <span className="min-w-0" dir="auto">
        {m.content}
        {extra && <span className="block text-xs text-muted">{extra}</span>}
      </span>
      {canManage && (
        <button type="button" onClick={onForget} className="shrink-0 text-xs font-semibold text-danger hover:underline" data-testid="memory-forget">
          {t("mmForget")}
        </button>
      )}
    </li>
  );
}

/** Which read-only tools the employee has, and whether its permissions allow each one. */
export function AgentToolsCard({ agent, runtime, onChanged }: { agent: AgentDetail; runtime: AgentRuntime; onChanged: (a: AgentDetail) => void }) {
  const { t, td } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const canManage = session.can("agents.manage");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function toggle(key: string, on: boolean) {
    setBusy(true);
    setError(null);
    try {
      const tools = on ? [...agent.tools, key] : agent.tools.filter((x) => x !== key);
      onChanged(await updateAgent(agent.key, { tools }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t("agTools")} id="tools-title">
      <p className="text-xs text-muted">{t("agToolsHint")}</p>
      <ul className="mt-3 grid gap-2" data-testid="agent-tools">
        {runtime.tools.map((x) => {
          const assigned = agent.tools.includes(x.key);
          return (
            <li key={x.key} className="flex items-start gap-2 text-sm">
              <input id={`tool-${x.key}`} type="checkbox" className="mt-1" checked={assigned} disabled={!canManage || busy}
                onChange={(e) => void toggle(x.key, e.target.checked)} data-testid={`tool-${x.key}`} />
              <label htmlFor={`tool-${x.key}`} className="min-w-0">
                <span className="font-semibold">{td(`tool_${x.key}`, x.key)}</span>
                <span className={`block text-xs ${assigned && !x.permitted ? "text-warn" : "text-muted"}`}>
                  {t("agToolNeeds", { perm: td(`perm_${x.permission}`, x.permission) })}
                  {assigned && !x.permitted && ` — ${t("rpToolNotPermitted")}`}
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      {error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
    </Card>
  );
}

/** The model it uses: the company model unless it has its own. */
export function AgentModel({ agent, runtime, onChanged }: { agent: AgentDetail; runtime: AgentRuntime; onChanged: (a: AgentDetail) => void }) {
  const { t } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState(agent.model_name ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onChanged(await updateAgent(agent.key, { model_name: value.trim() || null }));
      setOpen(false);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <dt className="label">{t("agModel")}</dt>
      <dd className="mt-1 flex flex-wrap items-center gap-2" data-testid="agent-model">
        {!runtime.provider_configured ? (
          <span className="text-muted">{t("agModelNoProvider")}</span>
        ) : runtime.model_source === "agent" ? (
          <span>
            {t("agModelOwn")}: <bdi dir="ltr" className="font-mono text-xs">{runtime.model}</bdi>
          </span>
        ) : (
          <span>{t("agModelCompany", { model: runtime.model ?? "—" })}</span>
        )}
        {session.can("agents.manage") && runtime.provider_configured && (
          <button type="button" onClick={() => setOpen(true)} className="text-xs font-semibold text-primary hover:underline" data-testid="agent-model-change">
            {t("agModelChange")}
          </button>
        )}
      </dd>
      <Dialog title={t("agModel")} open={open} onClose={() => setOpen(false)} testId="agent-model-dialog">
        <form className="grid gap-3" onSubmit={(e) => void save(e)}>
          <label className="label" htmlFor="agent-model-input">{t("agModel")}</label>
          <input id="agent-model-input" dir="ltr" maxLength={100} value={value} onChange={(e) => setValue(e.target.value)} className={`${inputClass} font-mono`} placeholder="auto" />
          <p className="text-xs text-muted">{t("agModelHint")}</p>
          {error && <p role="alert" className="text-sm text-danger">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button onClick={() => setOpen(false)}>{t("cancel")}</Button>
            <Button type="submit" variant="primary" disabled={busy}>{t("save")}</Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
