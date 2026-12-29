"use client";

import { type FormEvent, useState } from "react";
import { cleanAmount } from "@/components/leads/lead-form";
import { Button, Field, inputClass, useApiErrorText } from "@/components/ui";
import {
  createService,
  CURRENCIES,
  type Currency,
  PRICING_TYPES,
  type PricingType,
  SERVICE_CATEGORIES,
  type ServiceCategory,
  type ServiceDetail,
  type ServiceInput,
  updateService,
} from "@/lib/api";
import { usePrefs } from "@/lib/prefs";

type PriceRow = { currency: Currency; amount: string };

/** Add or edit a service / package. Prices: one per currency; empty amounts are dropped. */
export function ServiceForm({ service, onSaved, onCancel }: { service?: ServiceDetail; onSaved: (s: ServiceDetail) => void; onCancel: () => void }) {
  const { t, td } = usePrefs();
  const errorText = useApiErrorText();
  const [f, setF] = useState({
    name: service?.name ?? "",
    name_ar: service?.name_ar ?? "",
    category: (service?.category ?? "website") as ServiceCategory,
    pricing: (service?.pricing ?? "fixed") as PricingType,
    description: service?.description ?? "",
    description_ar: service?.description_ar ?? "",
    includes: (service?.includes ?? []).join("\n"),
    delivery_days: service?.delivery_days ? String(service.delivery_days) : "",
    active: service?.active ?? true,
  });
  const [prices, setPrices] = useState<PriceRow[]>(
    service?.prices.length ? service.prices.map((p) => ({ currency: p.currency, amount: String(Number(p.amount)) })) : [{ currency: "EGP", amount: "" }],
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const used = new Set(prices.map((p) => p.currency));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: ServiceInput = {
      name: f.name,
      name_ar: f.name_ar || null,
      category: f.category,
      pricing: f.pricing,
      description: f.description || null,
      description_ar: f.description_ar || null,
      includes: f.includes.split("\n").map((x) => x.trim()).filter(Boolean),
      delivery_days: f.delivery_days ? Number(f.delivery_days) : null,
      active: f.active,
      prices: prices.filter((p) => p.amount).map((p) => ({ currency: p.currency, amount: p.amount.replace(/\.$/, "") })),
    };
    try {
      onSaved(service ? await updateService(service.id, body) : await createService(body));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4" data-testid="service-form">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("svName")}>
          <input name="name" required maxLength={150} value={f.name} onChange={set("name")} className={inputClass} dir="auto" />
        </Field>
        <Field label={t("svNameAr")}>
          <input name="name_ar" maxLength={150} value={f.name_ar} onChange={set("name_ar")} className={inputClass} dir="rtl" />
        </Field>
        <Field label={t("svCategory")}>
          <select name="category" value={f.category} onChange={set("category")} className={inputClass}>
            {SERVICE_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {td(`svcat_${c}`, c)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("svPricing")}>
          <select name="pricing" value={f.pricing} onChange={set("pricing")} className={inputClass}>
            {PRICING_TYPES.map((p) => (
              <option key={p} value={p}>
                {td(`svprice_${p}`, p)}
              </option>
            ))}
          </select>
        </Field>
      </div>

      <fieldset className="grid gap-2" data-testid="service-prices">
        <legend className="mb-1 text-sm font-semibold">{t("svPrices")}</legend>
        {prices.map((p, i) => (
          <div key={i} className="flex gap-2" dir="ltr">
            <input
              name={`amount-${i}`}
              inputMode="decimal"
              autoComplete="off"
              placeholder="0"
              aria-label={t("svAmount")}
              value={p.amount}
              onChange={(e) => setPrices((rows) => rows.map((r, j) => (j === i ? { ...r, amount: cleanAmount(e.target.value) } : r)))}
              className={`${inputClass} min-w-0 flex-1 tabular-nums`}
            />
            <select
              name={`currency-${i}`}
              aria-label={t("ldCurrency")}
              value={p.currency}
              onChange={(e) => setPrices((rows) => rows.map((r, j) => (j === i ? { ...r, currency: e.target.value as Currency } : r)))}
              className={`${inputClass} !w-[5.5rem] shrink-0 px-2`}
            >
              {CURRENCIES.filter((c) => c === p.currency || !used.has(c)).map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <Button type="button" onClick={() => setPrices((rows) => rows.filter((_, j) => j !== i))} aria-label={t("svRemovePrice")} disabled={prices.length === 1}>
              ×
            </Button>
          </div>
        ))}
        {prices.length < CURRENCIES.length && (
          <button
            type="button"
            className="justify-self-start text-sm font-semibold text-primary hover:underline"
            onClick={() => setPrices((rows) => [...rows, { currency: CURRENCIES.find((c) => !used.has(c)) ?? "USD", amount: "" }])}
            data-testid="service-add-price"
          >
            + {t("svAddPrice")}
          </button>
        )}
        <p className="text-xs font-normal text-muted">{t("svPricesHint")}</p>
      </fieldset>

      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("svIncludes")} hint={t("svIncludesHint")}>
          <textarea name="includes" rows={4} value={f.includes} onChange={set("includes")} className={`${inputClass} h-auto py-2`} dir="auto" />
        </Field>
        <div className="grid content-start gap-4">
          <Field label={t("svDelivery")}>
            <input name="delivery_days" inputMode="numeric" value={f.delivery_days} onChange={(e) => setF((x) => ({ ...x, delivery_days: e.target.value.replace(/\D/g, "").slice(0, 3) }))} className={`${inputClass} tabular-nums`} dir="ltr" />
          </Field>
          <label className="flex items-center gap-2 text-sm font-semibold">
            <input type="checkbox" name="active" checked={f.active} onChange={(e) => setF((x) => ({ ...x, active: e.target.checked }))} />
            {t("svActive")}
          </label>
        </div>
        <Field label={t("svDescription")}>
          <textarea name="description" rows={3} maxLength={4000} value={f.description} onChange={set("description")} className={`${inputClass} h-auto py-2`} dir="auto" />
        </Field>
        <Field label={t("svDescriptionAr")}>
          <textarea name="description_ar" rows={3} maxLength={4000} value={f.description_ar} onChange={set("description_ar")} className={`${inputClass} h-auto py-2`} dir="rtl" />
        </Field>
      </div>

      {error && (
        <p role="alert" className="text-sm text-danger" data-testid="service-error">
          {error}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button type="button" onClick={onCancel}>
          {t("cancel")}
        </Button>
        <Button type="submit" variant="primary" disabled={busy || !f.name.trim()} data-testid="service-save">
          {busy ? t("saving") : t("save")}
        </Button>
      </div>
    </form>
  );
}
