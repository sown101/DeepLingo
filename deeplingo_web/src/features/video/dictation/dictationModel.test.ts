import { describe, expect, it } from "vitest";
import {
  correctCount,
  diffAnswer,
  dictationTokens,
  isPerfect,
  lengthHint,
  shuffledTokens,
} from "./dictationModel";

describe("dictation model", () => {
  it("tokenizes words without punctuation, and Chinese per character", () => {
    expect(dictationTokens("I'm fine, thanks!", false)).toEqual(["I'm", "fine", "thanks"]);
    expect(dictationTokens("我很好，谢谢！", true)).toEqual(["我", "很", "好", "谢", "谢"]);
  });

  it("shuffles deterministically and never returns the original order for two or more words", () => {
    const tokens = ["I", "like", "coffee"];
    expect(shuffledTokens(tokens, 7)).toEqual(shuffledTokens(tokens, 7));
    for (let seed = 1; seed < 50; seed++) {
      const shuffled = shuffledTokens(tokens, seed);
      expect([...shuffled].sort()).toEqual([...tokens].sort());
      expect(shuffled).not.toEqual(tokens);
    }
    expect(shuffledTokens(["hi"], 3)).toEqual(["hi"]);
  });

  it("hints the number of words and the letters in each", () => {
    expect(lengthHint(["I", "like", "tea"], false)).toEqual(["_", "_ _ _ _", "_ _ _"]);
    expect(lengthHint(["我", "很", "好"], true)).toEqual(["□", "□", "□"]);
  });

  it("diffs answers word by word, ignoring case and curly apostrophes", () => {
    const expected = ["I'm", "very", "well", "thank", "you"];
    expect(isPerfect(diffAnswer(expected, ["i’m", "very", "well", "thank", "you"]))).toBe(true);
    const items = diffAnswer(expected, ["I'm", "well", "thanks", "you", "Georgie"]);
    expect(items.map((item) => item.kind)).toEqual(["correct", "missing", "correct", "wrong", "correct", "extra"]);
    expect(correctCount(items)).toBe(3);
    expect(diffAnswer(["a"], []).map((item) => item.kind)).toEqual(["missing"]);
    expect(isPerfect(diffAnswer([], []))).toBe(false);
  });
});
