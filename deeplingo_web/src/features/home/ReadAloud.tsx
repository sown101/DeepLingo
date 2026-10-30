import { useEffect, useState } from "react";
import { useT } from "../../i18n/i18n";

// FR-4.2: the Home greeting can be read aloud. The device's own speech synthesis reads the text on a press;
// nothing is sent anywhere, no model is called and nothing starts by itself. Without that support the button is absent.
export function ReadAloud({ text, lang }: { text: string; lang: string }) {
  const t = useT();
  const [speaking, setSpeaking] = useState(false);
  const supported = typeof window !== "undefined" && "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined";

  // Leaving Home or changing the text stops what is being read.
  useEffect(() => () => { if (supported) window.speechSynthesis?.cancel(); }, [supported, text]);

  if (!supported) return null;

  function toggle() {
    const synth = window.speechSynthesis;
    synth.cancel();
    if (speaking) {
      setSpeaking(false);
      return;
    }
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = lang;
    utterance.onend = () => setSpeaking(false);
    utterance.onerror = () => setSpeaking(false);
    setSpeaking(true);
    synth.speak(utterance);
  }

  return (
    <div className="row">
      <button type="button" className="btn ghost small" aria-pressed={speaking} onClick={toggle}>
        {speaking ? t("Stop listening") : t("Listen to the greeting")}
      </button>
    </div>
  );
}
