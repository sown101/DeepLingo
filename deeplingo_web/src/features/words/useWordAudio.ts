import { useCallback, useEffect, useRef, useState } from "react";
import { useContainer } from "../../app/container";

/** Plays a word from the dictionary. One word at a time; `playing` names the word being read. */
export function useWordAudio() {
  const { notebook } = useContainer();
  const audio = useRef<HTMLAudioElement | null>(null);
  const urls = useRef(new Map<string, string>());
  const [playing, setPlaying] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => () => {
    audio.current?.pause();
    urls.current.forEach(url => URL.revokeObjectURL(url));
  }, []);

  const play = useCallback(async (languageCode: string, text: string, rate = 1) => {
    setFailed(false);
    setPlaying(text);
    try {
      const key = `${languageCode}:${text}`;
      const url = urls.current.get(key) ?? await notebook.audioUrl(languageCode, text);
      urls.current.set(key, url);
      audio.current?.pause();
      const element = new Audio(url);
      element.playbackRate = rate;
      element.onended = () => setPlaying(null);
      audio.current = element;
      await element.play();
    } catch {
      setPlaying(null);
      setFailed(true);
    }
  }, [notebook]);

  return { play, playing, failed };
}
