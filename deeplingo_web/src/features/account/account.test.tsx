import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import type { LearnerLanguageProfile } from "../../lib/api/dto";
import { AccountScreen } from "./AccountScreen";

function mount(failed = false) {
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
  render(<MemoryRouter><QueryClientProvider client={query}><ContainerProvider container={{ onboarding } as unknown as AppContainer}>
    <AccountScreen />
  </ContainerProvider></QueryClientProvider></MemoryRouter>);
  return { saveProfile, query };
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
