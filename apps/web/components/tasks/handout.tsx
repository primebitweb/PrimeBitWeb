"use client";

/** Phase 12.1: hand overdue tasks to AI employees (suggested from the task's words, no AI), optionally start them. */
import { useEffect, useState } from "react";
import { Button, Dialog, Skeleton, useApiErrorText } from "@/components/ui";
import { handoutOverdue, type HandoutRow } from "@/lib/api";
import { DueDate } from "@/components/projects/project-form";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

export function HandoutDialog({ open, onClose, onDone, projectId }: { open: boolean; onClose: () => void; onDone: () => void; projectId?: string }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const [rows, setRows] = useState<HandoutRow[] | null>(null);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    handoutOverdue(projectId ? { project_id: projectId } : {})
      .then((r) => {
        if (!alive) return;
        setRows(r.tasks);
        setPicked(Object.fromEntries(r.tasks.filter((x) => x.agent).map((x) => [x.task.id, true])));
        setResult(null);
        setError(null);
      })
      .catch((err) => alive && setError(err));
    return () => {
      alive = false;
    };
  }, [open, projectId]);

  const ids = rows?.filter((r) => r.agent && picked[r.task.id]).map((r) => r.task.id) ?? [];
  async function go(run: boolean) {
    setBusy(true);
    setError(null);
    try {
      const r = await handoutOverdue({ apply: true, run, task_ids: ids, ...(projectId ? { project_id: projectId } : {}) });
      setResult(t("hoDone", { given: r.tasks.filter((x) => x.assigned).length, started: r.tasks.filter((x) => x.started).length }));
      setRows(null);
      onDone();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  const close = () => {
    setRows(null);
    onClose();
  };

  return (
    <Dialog title={projectId ? t("hoTitleProject") : t("hoTitle")} open={open} onClose={close} testId="handout-dialog" wide>
      <div className="grid gap-4">
        <p className="text-sm text-muted">{t("hoHint")}</p>
        {result && <p role="status" className="text-sm font-semibold text-accent" data-testid="handout-result">{result}</p>}
        {!rows && !result && error === null && <Skeleton className="h-24 w-full" />}
        {rows && rows.length === 0 && <p className="text-sm">{projectId ? t("hoNoneProject") : t("hoNone")}</p>}
        {rows && rows.length > 0 && (
          <ul className="grid gap-2 text-sm" data-testid="handout-list">
            {rows.map((r) => (
              <li key={r.task.id} className="flex flex-wrap items-center gap-3 border-b border-border pb-2 last:border-0">
                <input type="checkbox" disabled={!r.agent} checked={Boolean(r.agent && picked[r.task.id])} onChange={(e) => setPicked((p) => ({ ...p, [r.task.id]: e.target.checked }))} aria-label={r.task.title} />
                <span className="min-w-0 flex-1">
                  <bdi className="font-mono text-xs text-muted">{r.task.code}</bdi> <span dir="auto">{r.task.title}</span>
                  {r.task.due_date && <> · <DueDate iso={r.task.due_date} overdue={!projectId} /></>}
                </span>
                <span className="text-sm font-semibold">{r.agent ? (lang === "ar" && r.agent.name_ar) || r.agent.name : <span className="text-muted">{t("hoNoAgent")}</span>}</span>
              </li>
            ))}
          </ul>
        )}
        {error !== null && <p role="alert" className="text-sm text-danger">{errorText(error)}</p>}
        {rows && ids.length > 0 && (
          <>
            {session.can("agents.run") && <p className="text-xs text-muted">{t("hoRunNote")}</p>}
            <div className="flex flex-wrap justify-end gap-2">
              <Button onClick={close}>{t("cancel")}</Button>
              <Button disabled={busy} onClick={() => void go(false)} data-testid="handout-give">{t("hoGive")}</Button>
              {session.can("agents.run") && (
                <Button variant="primary" disabled={busy} onClick={() => void go(true)} data-testid="handout-run">{t("hoGiveRun", { n: ids.length })}</Button>
              )}
            </div>
          </>
        )}
      </div>
    </Dialog>
  );
}
