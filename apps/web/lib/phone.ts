// Phone numbers in the UI. Uses the full ("max") rules so the browser accepts exactly what
// the API accepts (the API uses the same Google libphonenumber rules in Python).
import { type CountryCode, getCountries, getCountryCallingCode, getExampleNumber, parsePhoneNumberFromString, type PhoneNumber } from "libphonenumber-js/max";
import examples from "libphonenumber-js/mobile/examples";

export type { CountryCode };

export const DEFAULT_COUNTRY: CountryCode = "EG";
// Shown first in the country list: where PrimeBitWeb's clients usually are.
const FIRST: CountryCode[] = ["EG", "SA", "AE", "KW", "QA", "BH", "OM", "JO", "LB", "MA", "US", "GB"];

export type CountryOption = { code: CountryCode; dial: string; name: string };

const nameCache = new Map<string, CountryOption[]>();

/** All countries with their calling code, named in the UI language; common ones first. */
export function countryOptions(lang: "ar" | "en"): CountryOption[] {
  const cached = nameCache.get(lang);
  if (cached) return cached;
  let names: Intl.DisplayNames | null = null;
  try {
    names = new Intl.DisplayNames([lang], { type: "region" });
  } catch {
    names = null;
  }
  const all = getCountries().map((code) => ({ code, dial: getCountryCallingCode(code), name: names?.of(code) ?? code }));
  const first = FIRST.map((c) => all.find((o) => o.code === c)!).filter(Boolean);
  const rest = all.filter((o) => !FIRST.includes(o.code)).sort((a, b) => a.name.localeCompare(b.name, lang));
  const list = [...first, ...rest];
  nameCache.set(lang, list);
  return list;
}

// Egyptian mobiles (01x + 8 digits) are written 0100 123 4567 / +20 100 123 4567 in Egypt;
// the library's default grouping ("010 01234567") looks wrong to Egyptian readers.
const EG_MOBILE = /^(1\d{2})(\d{3})(\d{4})$/;
function nationalText(n: PhoneNumber): string {
  const m = n.country === "EG" ? EG_MOBILE.exec(n.nationalNumber) : null;
  return m ? `0${m[1]} ${m[2]} ${m[3]}` : n.formatNational();
}
function internationalText(n: PhoneNumber): string {
  const m = n.country === "EG" ? EG_MOBILE.exec(n.nationalNumber) : null;
  return m ? `+20 ${m[1]} ${m[2]} ${m[3]}` : n.formatInternational();
}

/** Example national number for a country, e.g. "0100 123 4567" for Egypt. */
export function examplePhone(country: CountryCode): string {
  const n = getExampleNumber(country, examples);
  return n ? nationalText(n) : "";
}

/** Check a national (or +international) number for a country. */
export function checkPhone(text: string, country: CountryCode): { valid: boolean; e164: string | null; country: CountryCode | null } {
  const t = text.trim().replace(/^00/, "+");
  if (!t) return { valid: true, e164: null, country: null };
  const n = parsePhoneNumberFromString(t, t.startsWith("+") ? undefined : country);
  if (!n || !n.isValid()) return { valid: false, e164: null, country: n?.country ?? null };
  return { valid: true, e164: n.number, country: n.country ?? null };
}

/** Split a stored E.164 number into country + national text for editing. */
export function splitPhone(e164: string | null | undefined): { country: CountryCode; national: string } {
  const n = e164 ? parsePhoneNumberFromString(e164) : undefined;
  if (n?.country) return { country: n.country, national: nationalText(n) };
  return { country: DEFAULT_COUNTRY, national: e164 ?? "" };
}

/** "+20 100 123 4567" for display. */
export function formatPhone(e164: string): string {
  const n = parsePhoneNumberFromString(e164);
  return n ? internationalText(n) : e164;
}

/** https://wa.me/201001234567 */
export const whatsappLink = (e164: string) => `https://wa.me/${e164.replace(/\D/g, "")}`;
