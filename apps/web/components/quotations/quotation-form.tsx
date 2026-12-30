"use client";

import { useEffect, useMemo, useState } from "react";
import { cleanAmount } from "@/components/leads/lead-form";
import { withAmount } from "@/components/quotations/quotation-document";
import { Button, Field, inputClass, useApiErrorText } from "@/components/ui";
import {
  createInvoice,
  createQuotation,
  type InvoiceDetail,
  CURRENCIES,
  type ClientItem,
  type Currency,
  type DiscountType,
  type LeadItem,
  listClients,
  listLeads,
  listServices,
  PRICING_TYPES,
  type PricingType,
  type QuotationDetail,
  type QuotationInput,
  type ServiceItem,
  updateInvoice,
  updateQuotation,
} from "@/lib/api";
import { formatMoney } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";

type Line = { key: number; service_id: string | null; name: string; description: string; pricing: PricingType; quantity: string; unit_price: string };
let nextKey = 1;

const catalogName = (s: ServiceItem, language: "ar" | "en") => (language === "ar" && s.name_ar ? s.name_ar : s.name);
const priceIn = (s: ServiceItem, currency: Currency) => s.prices.find((p) => p.currency === currency)?.amount ?? "";
const round2 = (n: number) => Math.round((n + Number.EPSILON) * 100) / 100;

/** Write or change a draft quotation. Totals shown here are a preview: the platform computes the real ones on save. */
export function QuotationForm({ quotation, kind: docKind = "quotation", initialLead, initialClient, onSaved, onCancel }: {
  /** the document being edited: a quotation, or an invoice when kind is "invoice" (Phase 10.3) */
  quotation?: QuotationDetail | InvoiceDetail;
  kind?: "quotation" | "invoice";
  initialLead?: string;
  initialClient?: string;
  onSaved: (q: { id: string }) => void;
  onCancel: () => void;
}) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [services, setServices] = useState<ServiceItem[]>([]);
  const [leads, setLeads] = useState<LeadItem[]>([]);
  const [clients, setClients] = useState<ClientItem[]>([]);
  const [title, setTitle] = useState(quotation?.title ?? "");
  const [kind, setKind] = useState<"lead" | "client">(quotation?.customer.kind ?? (initialClient ? "client" : "lead"));
  const [customerId, setCustomerId] = useState(quotation?.customer.id ?? initialClient ?? initialLead ?? "");
  const [currency, setCurrency] = useState<Currency>(quotation?.currency ?? "EGP");
  const [language, setLanguage] = useState<"ar" | "en">(quotation?.language ?? "ar");
  const [issueDate, setIssueDate] = useState(quotation?.issue_date ?? "");
  const [validUntil, setValidUntil] = useState(quotation ? ("due_date" in quotation ? quotation.due_date : quotation.valid_until) : "");
  const [discountType, setDiscountType] = useState<DiscountType>(quotation?.discount_type ?? "none");
  const [discountValue, setDiscountValue] = useState(quotation && quotation.discount_type !== "none" ? String(Number(quotation.discount_value)) : "");
  const [taxRate, setTaxRate] = useState(quotation && Number(quotation.tax_rate) > 0 ? String(Number(quotation.tax_rate)) : "");
  const [taxLabel, setTaxLabel] = useState(quotation?.tax_label ?? "");
  const [notes, setNotes] = useState(quotation?.notes ?? "");
  const [terms, setTerms] = useState(quotation?.terms ?? "");
  const [lines, setLines] = useState<Line[]>(
    () =>
      quotation?.items.map((i) => ({
        key: nextKey++,
        service_id: i.service_id,
        name: i.name,
        description: i.description ?? "",
        pricing: i.pricing,
        quantity: String(Number(i.quantity)),
        unit_price: String(Number(i.unit_price)),
      })) ?? [],
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [touchedCurrency, setTouchedCurrency] = useState(Boolean(quotation));
  const [touchedLanguage, setTouchedLanguage] = useState(Boolean(quotation));

  useEffect(() => {
    listServices({ active: true }).then((r) => setServices(r.items), () => setServices([]));
    listLeads({ sort: "name", limit: 200 }).then(
      (r) => {
        setLeads(r.items);
        const l = !quotation && initialLead ? r.items.find((x) => x.id === initialLead) : undefined;
        if (l) setCurrency(l.currency); // a new quotation follows the lead's currency
      },
      () => setLeads([]),
    );
    listClients({ sort: "name", limit: 100 }).then((r) => setClients(r.items), () => setClients([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- loaded once when the form opens
  }, []);

  const people = kind === "lead" ? leads : clients;
  function pickCustomer(id: string) {
    setCustomerId(id);
    const l = kind === "lead" && !touchedCurrency ? leads.find((x) => x.id === id) : undefined;
    if (l) changeCurrency(l.currency, false);
  }
  const setLine = (key: number, patch: Partial<Line>) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));

  function chooseService(key: number, id: string) {
    const s = services.find((x) => x.id === id);
    if (!s) return setLine(key, { service_id: null });
    setLine(key, { service_id: s.id, name: catalogName(s, language), description: "", pricing: s.pricing, unit_price: String(priceIn(s, currency) ? Number(priceIn(s, currency)) : "") });
  }

  function changeCurrency(c: Currency, byHand = true) {
    if (byHand) setTouchedCurrency(true);
    setCurrency(c);
    // catalog lines take the catalog price in the new currency
    setLines((ls) =>
      ls.map((l) => {
        const s = l.service_id ? services.find((x) => x.id === l.service_id) : undefined;
        return s ? { ...l, unit_price: priceIn(s, c) ? String(Number(priceIn(s, c))) : "" } : l;
      }),
    );
  }

  const preview = useMemo(() => {
    const sub = round2(lines.reduce((sum, l) => sum + round2((Number(l.quantity) || 0) * (Number(l.unit_price) || 0)), 0));
    const dv = Number(discountValue) || 0;
    const disc = discountType === "percent" ? round2((sub * dv) / 100) : discountType === "amount" ? dv : 0;
    const tax = round2(((sub - disc) * (Number(taxRate) || 0)) / 100);
    const monthly = round2(lines.filter((l) => l.pricing === "monthly").reduce((s, l) => s + (Number(l.quantity) || 0) * (Number(l.unit_price) || 0), 0));
    return { sub, disc, tax, total: round2(sub - disc + tax), monthly };
  }, [lines, discountType, discountValue, taxRate]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: QuotationInput = {
      title: title.trim(),
      client_id: kind === "client" ? customerId || null : null,
      lead_id: kind === "lead" ? customerId || null : null,
      currency,
      language: touchedLanguage || kind === "lead" ? language : undefined,
      discount_type: discountType,
      discount_value: discountType === "none" ? "0" : discountValue || "0",
      tax_rate: taxRate || "0",
      tax_label: taxLabel.trim() || null,
      notes: notes.trim() || null,
      items: lines.map((l) => ({
        service_id: l.service_id,
        name: l.name.trim() || null,
        description: l.description.trim() || null,
        pricing: l.pricing,
        quantity: l.quantity || "1",
        unit_price: l.unit_price === "" ? null : l.unit_price,
      })),
    };
    if (issueDate) body.issue_date = issueDate;
    if (validUntil) body.valid_until = validUntil;
    if (quotation) body.terms = terms.trim() || null;
    try {
      if (docKind === "invoice") {
        const { valid_until: due, ...rest } = body;
        const inv = { ...rest, ...(due ? { due_date: due } : {}) };
        onSaved(quotation ? await updateInvoice(quotation.id, inv) : await createInvoice(inv));
      } else {
        onSaved(quotation ? await updateQuotation(quotation.id, body) : await createQuotation(body));
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const money = (n: number) => formatMoney(lang, n, currency);
  return (
    <form onSubmit={(e) => void save(e)} className="grid gap-5" data-testid="quotation-form">
      <div className="grid gap-4 md:grid-cols-2">
        <Field label={t("qTitleField")}>
          <input required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} className={inputClass} data-testid="q-title" dir="auto" />
        </Field>
        <Field label={t("qCustomer")}>
          <div className="flex gap-2">
            <select value={kind} onChange={(e) => { setKind(e.target.value as "lead" | "client"); setCustomerId(""); }} className={`${inputClass} !w-36`} aria-label={t("qCustomerKind")} data-testid="q-kind">
              <option value="lead">{t("qKindLead")}</option>
              <option value="client">{t("qKindClient")}</option>
            </select>
            <select required value={customerId} onChange={(e) => pickCustomer(e.target.value)} className={`${inputClass} min-w-0`} aria-label={t("qCustomer")} data-testid="q-customer">
              <option value="">{t("qChoose")}</option>
              {customerId && !people.some((p) => p.id === customerId) && quotation && <option value={customerId}>{quotation.customer.name}</option>}
              {people.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label={t("qCurrency")}>
          <select value={currency} onChange={(e) => changeCurrency(e.target.value as Currency)} className={inputClass} data-testid="q-currency">
            {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </Field>
        <Field label={t("qLanguage")} hint={t("qLanguageHint")}>
          <select value={language} onChange={(e) => { setTouchedLanguage(true); setLanguage(e.target.value as "ar" | "en"); }} className={inputClass} data-testid="q-language">
            <option value="ar">العربية</option>
            <option value="en">English</option>
          </select>
        </Field>
        <Field label={t("qIssueDate")} hint={quotation ? undefined : t("qIssueHint")}>
          <input type="date" value={issueDate} onChange={(e) => setIssueDate(e.target.value)} className={inputClass} />
        </Field>
        <Field label={t(docKind === "invoice" ? "iDueDate" : "qValidUntil")} hint={quotation ? undefined : t(docKind === "invoice" ? "iDueHint" : "qValidHint")}>
          <input type="date" value={validUntil} onChange={(e) => setValidUntil(e.target.value)} className={inputClass} data-testid="q-valid" />
        </Field>
      </div>

      <fieldset className="grid gap-3">
        <legend className="mb-2 text-sm font-semibold">{t("qLines")}</legend>
        {lines.length === 0 && <p className="text-sm text-muted">{t("qNoLines")}</p>}
        {lines.map((l, idx) => {
          const s = l.service_id ? services.find((x) => x.id === l.service_id) : undefined;
          const missingPrice = s && !priceIn(s, currency) && l.unit_price === "";
          return (
            <div key={l.key} className="grid gap-2 border border-border p-3" data-testid="q-line">
              <div className="grid gap-2 md:grid-cols-[1.2fr_1.5fr]">
                <select value={l.service_id ?? ""} onChange={(e) => chooseService(l.key, e.target.value)} className={inputClass} aria-label={t("qFromCatalog")} data-testid="q-line-service">
                  <option value="">{t("qCustomLine")}</option>
                  {services.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.code} · {catalogName(x, lang)}
                    </option>
                  ))}
                </select>
                <input value={l.name} onChange={(e) => setLine(l.key, { name: e.target.value })} maxLength={200} placeholder={t("qLineName")} aria-label={t("qLineName")} className={inputClass} dir="auto" data-testid="q-line-name" />
              </div>
              <textarea value={l.description} onChange={(e) => setLine(l.key, { description: e.target.value })} maxLength={2000} rows={2}
                placeholder={l.service_id ? t("qLineDescCatalog") : t("qLineDesc")} aria-label={t("qLineDesc")} className={`${inputClass} !h-auto py-2`} dir="auto" />
              <div className="flex flex-wrap items-end gap-2">
                <label className="grid gap-1 text-xs text-muted">
                  {t("qPricing")}
                  <select value={l.pricing} onChange={(e) => setLine(l.key, { pricing: e.target.value as PricingType })} className={`${inputClass} !w-36`}>
                    {PRICING_TYPES.map((p) => <option key={p} value={p}>{td(`qpricing_${p}`, p)}</option>)}
                  </select>
                </label>
                <label className="grid gap-1 text-xs text-muted">
                  {t("qQty")}
                  <input inputMode="decimal" value={l.quantity} onChange={(e) => setLine(l.key, { quantity: cleanAmount(e.target.value) })} className={`${inputClass} !w-20`} data-testid="q-line-qty" />
                </label>
                <label className="grid gap-1 text-xs text-muted">
                  {t("qUnitPrice", { currency })}
                  <input inputMode="decimal" value={l.unit_price} onChange={(e) => setLine(l.key, { unit_price: cleanAmount(e.target.value) })} className={`${inputClass} !w-36`} data-testid="q-line-price" />
                </label>
                <span className="ms-auto pb-2 text-sm font-semibold tabular-nums">
                  <bdi dir="ltr">{money(round2((Number(l.quantity) || 0) * (Number(l.unit_price) || 0)))}</bdi>
                </span>
                <Button variant="ghost" className="text-danger" onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))} aria-label={t("qRemoveLine", { n: idx + 1 })} data-testid="q-line-remove">
                  {t("qRemove")}
                </Button>
              </div>
              {missingPrice && <p className="text-xs text-warn" data-testid="q-line-noprice">{t("qNoPriceIn", { code: s.code, currency })}</p>}
            </div>
          );
        })}
        <div>
          <Button onClick={() => setLines((ls) => [...ls, { key: nextKey++, service_id: null, name: "", description: "", pricing: "fixed", quantity: "1", unit_price: "" }])} data-testid="q-add-line">
            {t("qAddLine")}
          </Button>
        </div>
      </fieldset>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("qDiscount")}>
            <select value={discountType} onChange={(e) => setDiscountType(e.target.value as DiscountType)} className={inputClass} data-testid="q-discount-type">
              <option value="none">{t("qDiscountNone")}</option>
              <option value="percent">{t("qDiscountPercent")}</option>
              <option value="amount">{t("qDiscountAmount", { currency })}</option>
            </select>
          </Field>
          {discountType !== "none" && (
            <Field label={t("qDiscountValue")}>
              <input inputMode="decimal" value={discountValue} onChange={(e) => setDiscountValue(cleanAmount(e.target.value))} className={inputClass} data-testid="q-discount-value" />
            </Field>
          )}
          <Field label={t("qTaxRate")} hint={t("qTaxHint")}>
            <input inputMode="decimal" value={taxRate} onChange={(e) => setTaxRate(cleanAmount(e.target.value))} className={inputClass} data-testid="q-tax" />
          </Field>
          <Field label={t("qTaxLabel")}>
            <input value={taxLabel} maxLength={40} onChange={(e) => setTaxLabel(e.target.value)} placeholder="VAT" className={inputClass} dir="auto" />
          </Field>
        </div>
        <dl className="grid content-start grid-cols-[1fr_auto] gap-x-4 gap-y-1 border border-border bg-surface-2 p-4 text-sm" data-testid="q-preview">
          <dt className="text-muted">{t("qSubtotal")}</dt>
          <dd className="text-end tabular-nums"><bdi dir="ltr">{money(preview.sub)}</bdi></dd>
          <dt className="text-muted">{t("qDiscount")}</dt>
          <dd className="text-end tabular-nums"><bdi dir="ltr">− {money(preview.disc)}</bdi></dd>
          <dt className="text-muted">{t("qTax")}</dt>
          <dd className="text-end tabular-nums"><bdi dir="ltr">{money(preview.tax)}</bdi></dd>
          <dt className="font-bold">{t("qTotal")}</dt>
          <dd className="text-end font-bold tabular-nums" data-testid="q-preview-total"><bdi dir="ltr">{money(preview.total)}</bdi></dd>
          {preview.monthly > 0 && <dd className="col-span-2 text-xs text-muted">{withAmount(t("qThenMonthly"), money(preview.monthly))}</dd>}
          <dd className="col-span-2 mt-1 text-xs text-muted">{t("qPreviewNote")}</dd>
        </dl>
      </div>

      <Field label={t("qNotes")} hint={t("qNotesHint")}>
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={4000} rows={3} className={`${inputClass} !h-auto py-2`} dir="auto" />
      </Field>
      {quotation ? (
        <Field label={t("qTerms")}>
          <textarea value={terms} onChange={(e) => setTerms(e.target.value)} maxLength={4000} rows={4} className={`${inputClass} !h-auto py-2`} dir="auto" data-testid="q-terms" />
        </Field>
      ) : (
        <p className="text-xs text-muted">{t(docKind === "invoice" ? "iTermsDefault" : "qTermsDefault")}</p>
      )}

      {error && <p role="alert" className="text-sm text-danger" data-testid="q-error">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" disabled={busy} data-testid="q-save">
          {quotation ? t("qSave") : t("qCreate")}
        </Button>
        <Button onClick={onCancel} disabled={busy}>
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}
