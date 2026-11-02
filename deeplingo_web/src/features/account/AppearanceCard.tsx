import { useState } from "react";
import { T, useT } from "../../i18n/i18n";
import { THEME_CHOICES, saveTheme, storedTheme, type ThemeChoice } from "../../design/theme";

const LABEL: Record<ThemeChoice, string> = { system: "Match device", light: "Light", dark: "Dark" };

export function AppearanceCard() {
  const t = useT();
  const [choice, setChoice] = useState<ThemeChoice>(storedTheme);
  function choose(next: ThemeChoice) { setChoice(next); saveTheme(next); }
  return <section className="card stack" aria-labelledby="appearance-title">
    <h2 id="appearance-title"><T>Appearance</T></h2>
    <div className="theme-choices" role="group" aria-label={t("Appearance")}>
      {THEME_CHOICES.map(value => <button key={value} type="button" className="dl-chip dl-chip--neutral" aria-pressed={choice === value}
        onClick={() => choose(value)}>{t(LABEL[value])}</button>)}
    </div>
    <p className="small muted"><T>Saved on this device only.</T></p>
  </section>;
}
