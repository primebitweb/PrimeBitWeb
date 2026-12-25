"use client";

import { useId, useMemo, useState } from "react";
import { inputClass } from "@/components/ui";
import { checkPhone, type CountryCode, countryOptions, examplePhone } from "@/lib/phone";
import { usePrefs } from "@/lib/prefs";

export type PhoneValue = { country: CountryCode; national: string };

/**
 * Country code + number. The number is checked against the chosen country's rules
 * (length and prefix); typing a full +international number switches the country.
 */
export function PhoneInput({
  label,
  value,
  onChange,
  serverError,
}: {
  label: string;
  value: PhoneValue;
  onChange: (v: PhoneValue) => void;
  serverError?: boolean;
}) {
  const { t, lang } = usePrefs();
  const id = useId();
  const [touched, setTouched] = useState(false);
  const options = useMemo(() => countryOptions(lang), [lang]);
  const selected = options.find((o) => o.code === value.country);
  const check = checkPhone(value.national, value.country);
  const showError = (touched && !check.valid) || serverError;
  // Numbers are left-to-right even inside Arabic text: wrap them in Unicode isolates (LRI … PDI).
  const ltr = (x: string) => `\u2066${x}\u2069`;
  const example = ltr(examplePhone(value.country));

  function onNumber(text: string) {
    // "+966…" or "00966…" typed or pasted: pick that country automatically.
    const r = checkPhone(text, value.country);
    if (/^\s*(\+|00)/.test(text) && r.country && r.country !== value.country) {
      onChange({ country: r.country, national: text });
      return;
    }
    onChange({ ...value, national: text });
  }

  return (
    <div className="grid gap-1.5">
      <label htmlFor={`${id}-n`} className="text-sm font-semibold">
        {label}
      </label>
      <div className="flex" dir="ltr">
        {/* The closed box shows our own label (so "+20" is always written left-to-right);
            the real <select> sits on top of it, invisible, and still opens the normal list. */}
        <div className={`${inputClass} relative flex w-[9.5rem] shrink-0 items-center gap-1.5 border-e-0 px-2 focus-within:border-primary sm:w-44`}>
          <span className="truncate" dir={lang === "ar" ? "rtl" : "ltr"} data-testid="phone-country-label">
            <bdi dir="ltr" className="font-semibold tabular-nums">+{selected?.dial}</bdi> {selected?.name}
          </span>
          <svg aria-hidden viewBox="0 0 12 12" className="ms-auto h-3 w-3 shrink-0 text-muted">
            <path d="M2 4l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.5" />
          </svg>
          <select
            aria-label={t("phoneCountry")}
            name="phone_country"
            value={value.country}
            onChange={(e) => onChange({ ...value, country: e.target.value as CountryCode })}
            className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
            data-testid="phone-country"
          >
            {options.map((o) => (
              <option key={o.code} value={o.code}>
                {ltr(`+${o.dial}`)} {o.name}
              </option>
            ))}
          </select>
        </div>
        <input
          id={`${id}-n`}
          name="phone"
          type="tel"
          inputMode="tel"
          autoComplete="tel-national"
          maxLength={25}
          value={value.national}
          placeholder={examplePhone(value.country)}
          onChange={(e) => onNumber(e.target.value)}
          onBlur={() => setTouched(true)}
          aria-invalid={showError || undefined}
          aria-describedby={`${id}-h`}
          className={`${inputClass} min-w-0 flex-1${showError ? " !border-danger" : ""}`}
        />
      </div>
      <p id={`${id}-h`} className={`text-xs ${showError ? "text-danger" : "text-muted"}`} data-testid="phone-hint">
        {showError
          ? t("phoneInvalid", { country: selected?.name ?? value.country, code: ltr(`+${selected?.dial ?? ""}`), example })
          : t("phoneHint", { example })}
      </p>
    </div>
  );
}
