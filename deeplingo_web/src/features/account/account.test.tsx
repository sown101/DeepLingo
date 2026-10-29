import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import type { LearnerLanguageProfile } from "../../lib/api/dto";
import { parseAgentSignals, type AgentConsent, type AgentSignal } from "../companion/companionModels";
import { AccountScreen } from "./AccountScreen";

const signOut = vi.fn(async () => undefined);
vi.mock("../../app/AuthProvider", () => ({ useAuth: () => ({ signOut }) }));

function agentApi(consent: AgentConsent["status"] = "ask", signals: AgentSignal[] = []) {
  const state = { consent, signals: [...signals] };
  const view = () => ({ status: state.consent, decided_at: state.consent === "ask" ? null : "2026-10-29T10:00:00Z" });
  return {
    state,
    getAgentConsent: vi.fn(async () => view()),
    setAgentConsent: vi.fn(async (granted: boolean) => { state.consent = granted ? "granted" : "revoked"; return view(); }),
    getAgentSignals: vi.fn(async () => [...state.signals]),
    deleteAgentSignal: vi.fn(async (id: string) => { state.signals = state.signals.filter(item => item.id !== id); }),
    deleteAllAgentSignals: vi.fn(async () => { state.signals = []; }),
  };
}

const TRAVEL: AgentSignal = { id: "11111111-1111-4111-8111-111111111111", language_code: "en", kind: "topic", code: "travel", usage_count: 1 };
const TENSE: AgentSignal = { id: "22222222-2222-4222-8222-222222222222", language_code: "en", kind: "error_type", code: "verb_tense", usage_count: 3 };

function mount(failed = false, companion = agentApi(), client: unknown = { post: vi.fn(async () => undefined) }) {
  let profile: LearnerLanguageProfile = { learning_language: "en", support_language: "vi", is_complete: true, declared_level: "A2" };
  const saveProfile = vi.fn(async (selection: { learningLanguageCode: string; supportLanguageCode: string; declaredLevel?: string }) => {
    if (failed) throw Error("private provider detail");
    profile = { ...profile, learning_language: selection.learningLanguageCode, support_language: selection.supportLanguageCode,
      declared_level: selection.declaredLevel === undefined ? "HSK4" : selection.declaredLevel || null };
    return profile;
  });
  const onboarding = { loadProfile: async () => profile, saveProfile,
    loadLanguages: async () => [
      { code: "en", name_en: "English", is_active: true }, { code: "zh", name_en: "Chinese", is_active: true },
      { code: "vi", name_en: "Vietnamese", is_active: true },
    ] };
  const query = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  query.setQueryData(["my-words", "en"], { words: [] });
  render(<MemoryRouter initialEntries={["/account"]}><QueryClientProvider client={query}><ContainerProvider container={{ onboarding, companion, client } as unknown as AppContainer}>
    <Routes>
      <Route path="/account" element={<AccountScreen />} />
      <Route path="/signin" element={<p>Signed out</p>} />
    </Routes>
  </ContainerProvider></QueryClientProvider></MemoryRouter>);
  return { saveProfile, query, companion, client: client as { post: ReturnType<typeof vi.fn> } };
}

describe("Profile language settings", () => {
  it("saves the declared level through the language profile without a daily limit", async () => {
    const api = mount();
    expect(await screen.findByLabelText("My level")).toHaveValue("A2");
    expect(screen.queryByLabelText("New words per day")).not.toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("My level"), "B1");
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(api.saveProfile).toHaveBeenCalledWith({ learningLanguageCode: "en", supportLanguageCode: "vi", declaredLevel: "B1" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Profile saved.");
    expect(api.query.getQueryData(["language-profile"])).toMatchObject({ declared_level: "B1" });
    expect(api.query.getQueryState(["my-words", "en"])?.isInvalidated).toBe(true);
  });

  it("switches language and support, clears the previous scale, and submits the chosen HSK level", async () => {
    const api = mount();
    await userEvent.selectOptions(await screen.findByLabelText("Learning language"), "zh");
    expect(screen.getByLabelText("My level")).toHaveValue("");
    expect(screen.queryByRole("option", { name: "A2" })).not.toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("My level"), "HSK3");
    await userEvent.selectOptions(screen.getByLabelText("Support language"), "en");
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(api.saveProfile).toHaveBeenCalledWith({ learningLanguageCode: "zh", supportLanguageCode: "en", declaredLevel: "HSK3" }));
  });

  it("preserves a different language's stored level when it was not edited", async () => {
    const api = mount();
    await userEvent.selectOptions(await screen.findByLabelText("Learning language"), "zh");
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(api.saveProfile).toHaveBeenCalledWith({ learningLanguageCode: "zh", supportLanguageCode: "vi" }));
    await waitFor(() => expect(screen.getByLabelText("My level")).toHaveValue("HSK4"));
  });

  it("can clear a declared level and rejects equal learning and support languages", async () => {
    const api = mount();
    await userEvent.selectOptions(await screen.findByLabelText("My level"), "");
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(api.saveProfile).toHaveBeenCalledWith({ learningLanguageCode: "en", supportLanguageCode: "vi", declaredLevel: "" }));
    await userEvent.selectOptions(screen.getByLabelText("Support language"), "en");
    expect(screen.getByRole("button", { name: "Save profile" })).toBeDisabled();
    expect(api.saveProfile).toHaveBeenCalledTimes(1);
  });

  it("reports a failed save without replacing the authoritative cached profile", async () => {
    const api = mount(true);
    await userEvent.selectOptions(await screen.findByLabelText("My level"), "B1");
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your profile could not be saved.");
    expect(screen.queryByText("private provider detail")).not.toBeInTheDocument();
    expect(api.query.getQueryData(["language-profile"])).toMatchObject({ declared_level: "A2" });
  });
});

describe("Profile agent consent and personalization signals", () => {
  it("asks once, grants the single voice consent and can revoke it", async () => {
    const api = mount(false, agentApi("ask"));
    expect(await screen.findByText("You have not decided yet.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Allow voice processing" }));
    expect(await screen.findByText("Voice processing is on.")).toBeInTheDocument();
    expect(api.companion.setAgentConsent).toHaveBeenCalledWith(true);
    await userEvent.click(screen.getByRole("button", { name: "Turn off voice processing" }));
    expect(await screen.findByText("Voice processing is off.")).toBeInTheDocument();
    expect(api.companion.setAgentConsent).toHaveBeenLastCalledWith(false);
    expect(screen.getByRole("button", { name: "Turn on voice processing" })).toBeInTheDocument();
  });

  it("lists signals as plain labels, deletes one, then all, and keeps them visible after revoking", async () => {
    const api = mount(false, agentApi("revoked", [TRAVEL, TENSE]));
    expect(await screen.findByText("Travel")).toBeInTheDocument();
    expect(screen.getByText("Verb tense")).toBeInTheDocument();
    expect(screen.queryByText(/quote|transcript/i)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Delete signal: Travel" }));
    await waitFor(() => expect(screen.queryByText("Travel")).not.toBeInTheDocument());
    expect(api.companion.deleteAgentSignal).toHaveBeenCalledWith(TRAVEL.id);
    await userEvent.click(screen.getByRole("button", { name: "Delete everything the agent knows" }));
    expect(await screen.findByText("The agent has not noted anything about you yet.")).toBeInTheDocument();
    expect(api.companion.deleteAllAgentSignals).toHaveBeenCalledTimes(1);
  });

  it("shows a retryable error instead of an empty list when signals cannot load", async () => {
    const companion = agentApi("granted");
    companion.getAgentSignals.mockRejectedValueOnce(new Error("private provider detail"));
    mount(false, companion);
    const alert = await screen.findByText("Your agent settings could not be loaded.");
    expect(alert).toBeInTheDocument();
    expect(screen.queryByText("private provider detail")).not.toBeInTheDocument();
    expect(screen.queryByText("The agent has not noted anything about you yet.")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry agent settings" }));
    expect(await screen.findByText("The agent has not noted anything about you yet.")).toBeInTheDocument();
  });
});

describe("agent signal parsing", () => {
  it("rejects a kind or id the server contract does not allow", () => {
    const row = { id: TRAVEL.id, language_code: "en", kind: "topic", code: "travel", usage_count: 1 };
    expect(parseAgentSignals({ signals: [row] })).toEqual([row]);
    expect(() => parseAgentSignals({ signals: [{ ...row, kind: "quote" }] })).toThrow();
    expect(() => parseAgentSignals({ signals: [{ ...row, id: "not-a-uuid" }] })).toThrow();
  });
});

describe("delete my account (FR-6.1)", () => {
  beforeEach(() => signOut.mockClear());

  it("asks for a typed confirmation and deletes nothing until it is exact", async () => {
    const api = mount();
    await userEvent.click(await screen.findByRole("button", { name: "Delete my account" }));
    const confirm = screen.getByRole("button", { name: "Delete my account and data" });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Type DELETE to confirm"), "delete");
    expect(confirm).toBeDisabled();
    await userEvent.clear(screen.getByLabelText("Type DELETE to confirm"));
    await userEvent.type(screen.getByLabelText("Type DELETE to confirm"), "DELETE");
    expect(confirm).toBeEnabled();
    expect(api.client.post).not.toHaveBeenCalled();
  });

  it("deletes through the server, signs out and leaves", async () => {
    const api = mount();
    await userEvent.click(await screen.findByRole("button", { name: "Delete my account" }));
    await userEvent.type(screen.getByLabelText("Type DELETE to confirm"), "DELETE");
    await userEvent.click(screen.getByRole("button", { name: "Delete my account and data" }));
    expect(api.client.post).toHaveBeenCalledWith("/learner/me/account/delete", { confirm: "DELETE" });
    expect(await screen.findByText("Signed out")).toBeInTheDocument();
    expect(signOut).toHaveBeenCalledTimes(1);
  });

  it("reports a failure without signing the learner out or claiming it is done", async () => {
    const api = mount(false, agentApi(), { post: vi.fn().mockRejectedValue(new Error("private detail")) });
    await userEvent.click(await screen.findByRole("button", { name: "Delete my account" }));
    await userEvent.type(screen.getByLabelText("Type DELETE to confirm"), "DELETE");
    await userEvent.click(screen.getByRole("button", { name: "Delete my account and data" }));
    expect(await screen.findByText("Your account could not be deleted. Nothing was removed. Please try again.")).toBeInTheDocument();
    expect(screen.queryByText("private detail")).not.toBeInTheDocument();
    expect(signOut).not.toHaveBeenCalled();
    expect(api.client.post).toHaveBeenCalledTimes(1);
  });

  it("can be cancelled", async () => {
    mount();
    await userEvent.click(await screen.findByRole("button", { name: "Delete my account" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByLabelText("Type DELETE to confirm")).not.toBeInTheDocument();
  });
});

