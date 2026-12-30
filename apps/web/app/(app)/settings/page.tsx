"use client";

import { EmailNotificationsCard, EmailServerCard } from "@/components/settings/email-cards";
import { OnlineAccessCard } from "@/components/settings/online-card";
import { PushCard } from "@/components/settings/push-card";
import { Guard } from "@/components/shell/app-shell";
import { IconGlobe, IconMoon, IconSettings, IconSun } from "@/components/icons";
import { Card, PageHeader } from "@/components/ui";
import type { Lang } from "@/lib/i18n";
import { type Theme, usePrefs } from "@/lib/prefs";

function Choice<T extends string>({ name, value, options, onChange }: { name: string; value: T; options: { value: T; label: string; icon?: React.ReactNode }[]; onChange: (v: T) => void }) {
  return (
    <div role="radiogroup" aria-label={name} className="grid gap-2 sm:grid-cols-3">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          data-testid={`${name}-${o.value}`}
          className={`flex h-11 items-center gap-2 rounded-md border px-3 text-sm font-semibold transition ${
            value === o.value ? "border-primary bg-primary/10 text-primary" : "border-border bg-surface hover:bg-surface-2"
          }`}
        >
          {o.icon}
          {o.label}
        </button>
      ))}
    </div>
  );
}

function SettingsPage() {
  const { t, lang, setLang, theme, setTheme } = usePrefs();
  return (
    <>
      <PageHeader title={t("settingsTitle")} subtitle={t("settingsSubtitle")} />
      <div className="grid max-w-2xl gap-6">
        <Card title={t("langLabel")} id="lang-title">
          <Choice<Lang>
            name="lang"
            value={lang}
            onChange={setLang}
            options={[
              { value: "ar", label: t("langAr"), icon: <IconGlobe className="h-4 w-4" /> },
              { value: "en", label: t("langEn"), icon: <IconGlobe className="h-4 w-4" /> },
            ]}
          />
          <p className="mt-3 text-xs text-muted">{t("languageHint")}</p>
        </Card>
        <Card title={t("themeLabel")} id="theme-title">
          <Choice<Theme>
            name="theme"
            value={theme}
            onChange={setTheme}
            options={[
              { value: "light", label: t("themeLight"), icon: <IconSun className="h-4 w-4" /> },
              { value: "dark", label: t("themeDark"), icon: <IconMoon className="h-4 w-4" /> },
              { value: "system", label: t("themeSystem"), icon: <IconSettings className="h-4 w-4" /> },
            ]}
          />
          <p className="mt-3 text-xs text-muted">{t("themeHint")}</p>
        </Card>
        <PushCard />
        <EmailNotificationsCard />
        <EmailServerCard />
        <OnlineAccessCard />
      </div>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <SettingsPage />
    </Guard>
  );
}
