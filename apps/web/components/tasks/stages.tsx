"use client";

/** Phase 12.4: a task's stages between departments — choose a template, see where the task is, skip or remove. */
import { useState } from "react";
import { Button, ConfirmDialog, Field, inputClass } from "@/components/ui";
import { type DeptRef, getStageTemplates, removeTaskStages, setTaskStages, skipTaskStage, type StageTemplate, type TaskDetail, type TaskOutputsView, type TaskStagesView } from "@/lib/api";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

export const deptName = (d: DeptRef | null, lang: string) => (d ? (lang === "ar" && d.name_ar) || d.name : "—");
const title = (x: { title: string | null; title_ar: string | null }, lang: string) => (lang === "ar" && x.title_ar) || x.title || "";

/** "Sales → Operations → …" for a template. */
function Chain({ tpl }: { tpl: StageTemplate }) {
  const { lang } = usePrefs();
  return (
    <ol className="flex flex-wrap items-center gap-1 text-xs" data-testid="stage-template-chain">
      {tpl.stages.map((s, i) => (
        <li key={s.key} className="flex items-center gap-1">
          {i > 0 && <span className="text-muted rtl:rotate-180">→</span>}
          <span className={`rounded-md border px-2 py-0.5 ${s.ready ? "border-border" : "border-danger text-danger"}`}>
            {title(s, lang)} · {deptName(s.department, lang)}
          </span>
        </li>
      ))}
    </ol>
  );
}

export function StagesPanel({
  task,
  view,
  working,
  busy,
  act,
  setData,
}: {
  task: TaskDetail;
  view: TaskStagesView | null;
  working: boolean;
  busy: boolean;
  act: (f: () => Promise<void>) => Promise<void>;
  setData: (v: TaskOutputsView) => void;
}) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const canManage = session.can("tasks.manage");
  const canRun = session.can("agents.run");
  const [tpls, setTpls] = useState<StageTemplate[] | null>(null);
  const [chosen, setChosen] = useState("");
  const [start, setStart] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const done = task.status === "done";

  if (!view) {
    if (!canManage || done || task.parent) return null;
    const tpl = tpls?.find((x) => x.key === chosen);
    return (
      <div className="grid gap-2 border-b border-border pb-4" data-testid="stages-setup">
        {tpls === null ? (
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={() => void act(async () => setTpls(await getStageTemplates()))} disabled={busy} data-testid="stages-open">
              {t("stSetUp")}
            </Button>
            <p className="flex-1 text-xs text-muted">{t("stSetUpHint")}</p>
          </div>
        ) : (
          <>
            <Field label={t("stTemplate")}>
              <select value={chosen} onChange={(e) => setChosen(e.target.value)} className={inputClass} data-testid="stages-template">
                <option value="">—</option>
                {tpls.map((x) => (
                  <option key={x.key} value={x.key} disabled={!x.ready}>
                    {(lang === "ar" && x.name_ar) || x.name}
                  </option>
                ))}
              </select>
            </Field>
            {tpl && (
              <>
                <p className="text-sm" dir="auto">{(lang === "ar" && tpl.description_ar) || tpl.description}</p>
                <Chain tpl={tpl} />
              </>
            )}
            {canRun && (
              <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-1" checked={start} onChange={(e) => setStart(e.target.checked)} data-testid="stages-start-now" />
                <span>
                  {t("stStartNow")}
                  <span className="block text-xs text-muted">{t("stTokens")}</span>
                </span>
              </label>
            )}
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" disabled={busy || !tpl || working} onClick={() => void act(async () => setData(await setTaskStages(task.id, chosen, start)))} data-testid="stages-apply">
                {t("stApply")}
              </Button>
              <Button onClick={() => setTpls(null)}>{t("cancel")}</Button>
            </div>
          </>
        )}
      </div>
    );
  }

  const current = view.stages.find((s) => s.status === "active");
  return (
    <div className="grid gap-3 border-b border-border pb-4" data-testid="stages">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-sm font-semibold">
          {t("stTitle")} · <span dir="auto">{(lang === "ar" && view.template.name_ar) || view.template.name}</span>
        </p>
        {current && <p className="text-xs text-muted" data-testid="stages-now">{t("stNow", { n: current.position + 1, of: view.stages.length })}</p>}
        {view.finished && <p className="text-xs font-semibold text-accent" data-testid="stages-finished">{t("stFinished")}</p>}
      </div>
      <ol className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3" data-testid="stages-list">
        {view.stages.map((s) => (
          <li
            key={s.id}
            data-testid={`stage-${s.position}`}
            data-status={s.status}
            className={`border p-2 text-sm ${s.status === "active" ? "border-primary bg-primary/5" : "border-border"} ${s.status === "skipped" ? "opacity-60" : ""}`}
          >
            <p className="flex items-center gap-2 font-semibold">
              <span className={`grid h-5 w-5 shrink-0 place-items-center rounded-full text-[11px] ${s.status === "done" ? "bg-accent text-white" : s.status === "active" ? "bg-primary text-white" : "bg-surface-2"}`}>
                {s.status === "done" ? "✓" : s.status === "skipped" ? "–" : s.position + 1}
              </span>
              <span dir="auto">{title(s, lang)}</span>
            </p>
            <p className="mt-1 text-xs text-muted">
              {deptName(s.department, lang)}
              {s.agent && <> · 🤖 {(lang === "ar" && s.agent.name_ar) || s.agent.name}</>}
              {" · "}
              {t(`stStatus_${s.status}`)}
            </p>
          </li>
        ))}
      </ol>
      {current && !current.agent && <p className="text-sm text-danger" role="alert">{t("stNobody")}</p>}
      {canManage && current && !done && (
        <div className="flex flex-wrap gap-2">
          <Button disabled={busy || working} onClick={() => void act(async () => setData(await skipTaskStage(task.id, false)))} data-testid="stage-skip">
            {t("stSkip")}
          </Button>
          <Button className="text-danger" disabled={busy || working} onClick={() => setConfirm(true)} data-testid="stages-remove">
            {t("stRemove")}
          </Button>
        </div>
      )}
      <ConfirmDialog
        open={confirm}
        title={t("stRemove")}
        message={t("stRemoveConfirm")}
        confirmLabel={t("stRemove")}
        danger
        busy={busy}
        onConfirm={() => void act(async () => { setData(await removeTaskStages(task.id)); setConfirm(false); })}
        onClose={() => setConfirm(false)}
      />
    </div>
  );
}
