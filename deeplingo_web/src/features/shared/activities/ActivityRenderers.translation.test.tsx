import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  SentenceBuildRenderer,
  TranslationRenderer,
  UnknownActivityRenderer,
} from "./ActivityRenderers";
import type { ActivityExecutionResult, ActivityType } from "../../../lib/api/dto";
import type { ParsedActivity } from "./activityModels";
import { parseActivityResult } from "./activityModels";

const LO_ID = "55555555-6666-7777-8888-999999999999";

function translationActivity(): ParsedActivity {
  return {
    sessionActivityId: "act-t1",
    activityType: "translation",
    languageCode: "en",
    learningObjectId: LO_ID,
    payload: {
      kind: "translation",
      execution: {
        instruction: "Translate the sentence into English",
        source_text: "Der Hund läuft im Park",
        target_text: "Der Hund läuft im Park",
        response_language: "en",
      },
    },
  };
}

function sentenceBuildActivity(): ParsedActivity {
  return {
    sessionActivityId: "act-s1",
    activityType: "sentence_build",
    languageCode: "en",
    learningObjectId: LO_ID,
    payload: {
      kind: "sentence_build",
      execution: {
        instruction: "Build the English sentence",
        target_expression: "The dog runs in the park",
        meaning_hint: "a dog, running, park",
        response_language: "en",
      },
    },
  };
}

describe("TranslationRenderer (review-capable activity)", () => {
  it("renders only learner-safe execution fields", () => {
    render(<TranslationRenderer activity={translationActivity()} busy={false} onSubmit={vi.fn()} />);
    expect(screen.getByText("Translate the sentence into English")).toBeInTheDocument();
    expect(screen.getByText("Der Hund läuft im Park")).toBeInTheDocument();
    // response_language is transport metadata, not displayed content.
    expect(screen.queryByText("en")).toBeNull();
  });

  it("submits only the learner's typed input", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<TranslationRenderer activity={translationActivity()} busy={false} onSubmit={onSubmit} />);
    await user.type(screen.getByLabelText("Your translation"), "The dog runs in the park");
    await user.click(screen.getByRole("button", { name: "Check" }));
    expect(onSubmit).toHaveBeenCalledWith({ text: "The dog runs in the park" });
  });

  it("disables input and button while busy", () => {
    render(<TranslationRenderer activity={translationActivity()} busy onSubmit={vi.fn()} />);
    expect(screen.getByLabelText("Your translation")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Submitting…" })).toBeDisabled();
  });
});

describe("SentenceBuildRenderer (review-capable activity)", () => {
  it("renders instruction and hint but never the target expression", () => {
    render(<SentenceBuildRenderer activity={sentenceBuildActivity()} busy={false} onSubmit={vi.fn()} />);
    expect(screen.getByText("Build the English sentence")).toBeInTheDocument();
    expect(screen.getByText("Hint: a dog, running, park")).toBeInTheDocument();
    // The target expression is grading-adjacent content — it must never render.
    expect(screen.queryByText(/dog runs in the park/i)).toBeNull();
  });

  it("submits only the learner's typed sentence", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<SentenceBuildRenderer activity={sentenceBuildActivity()} busy={false} onSubmit={onSubmit} />);
    await user.type(screen.getByLabelText("Your sentence"), "The dog is running in the park");
    await user.click(screen.getByRole("button", { name: "Check" }));
    expect(onSubmit).toHaveBeenCalledWith({ text: "The dog is running in the park" });
  });
});

describe("malformed/unknown execution payloads fail safely", () => {
  function parseOf(kind: string, execution: object): ParsedActivity {
    return (
      parseActivityResult({
        status: "ready",
        activity: {
          session_activity_id: "act-x",
          activity_type: kind as ActivityType,
          learning_object_id: null,
          language_code: "en",
          execution,
        },
      } as ActivityExecutionResult) ?? {
        sessionActivityId: "act-x",
        activityType: "unknown",
        languageCode: "en",
        learningObjectId: null,
        payload: { kind: "unknown" as const },
      }
    );
  }

  it("malformed translation payload maps to the safe unknown renderer", () => {
    const parsed = parseActivityResult({
      status: "ready",
      activity: {
        session_activity_id: "act-x",
        activity_type: "translation" as ActivityType,
        learning_object_id: null,
        language_code: "en",
        execution: { instruction: "", source_text: "", target_text: "", response_language: "" },
      },
    } as ActivityExecutionResult);
    expect(parsed?.payload.kind).toBe("unknown");
    render(<UnknownActivityRenderer activity={parsed!} />);
    expect(screen.getByText(/not supported/i)).toBeInTheDocument();
    // No learner input can be submitted against an unknown activity.
    expect(screen.queryByLabelText("Your translation")).toBeNull();
  });

  it("unknown renderer offers no submit path", () => {
    const parsed = parseOf("sentence_build", { instruction: "x" });
    render(<UnknownActivityRenderer activity={parsed} />);
    expect(screen.queryByRole("button", { name: /Check/i })).toBeNull();
  });
});
