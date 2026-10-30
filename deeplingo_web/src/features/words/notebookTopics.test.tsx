import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { NotebookTopicSuggestions } from "./NotebookTopicSuggestions";

const id = "11111111-2222-4333-8444-555555555555";
function mount(post: ReturnType<typeof vi.fn>) {
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ContainerProvider container={{ client: { post }, words: { list: async () => ({ words: [
      { conceptId: id, text: "apple", saved: true, languageCode: "en" },
      { conceptId: "known", text: "known only", saved: false, languageCode: "en" },
    ] }) } } as unknown as AppContainer}><NotebookTopicSuggestions language="en" /></ContainerProvider>
  </QueryClientProvider></MemoryRouter>);
}
describe("agent notebook proposals", () => {
  it("does not request proposals or write when opened or dismissed", async () => {
    const post = vi.fn().mockResolvedValue({ groups: [{ name: "Food", concept_ids: [id] }] });
    mount(post); const user = userEvent.setup();
    await screen.findByLabelText("apple"); expect(post).not.toHaveBeenCalled();
    expect(screen.queryByText("known only")).not.toBeInTheDocument();
    await user.click(screen.getByLabelText("apple"));
    await user.click(screen.getByRole("button", { name: "Propose groups" }));
    await user.click(await screen.findByRole("button", { name: "Discard proposal / choose again" }));
    expect(post).toHaveBeenCalledTimes(1);
    expect(post.mock.calls[0]).toEqual(["/learner/me/lists/topic-proposals", { concept_ids: [id] }]);
  });
  it("applies only on confirmation and retries the same group after an unknown outcome", async () => {
    const post = vi.fn().mockResolvedValueOnce({ groups: [{ name: "Food", concept_ids: [id] }] })
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce({ group_id: "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee" });
    mount(post); const user = userEvent.setup();
    await user.click(await screen.findByLabelText("apple"));
    await user.click(screen.getByRole("button", { name: "Propose groups" }));
    const confirm = await screen.findByRole("button", { name: "Confirm group Food" });
    expect(post).toHaveBeenCalledTimes(1);
    await user.click(confirm); expect(await screen.findByRole("alert")).toHaveTextContent(/confirm again/);
    await user.click(confirm);
    expect(await screen.findByRole("link", { name: "Open notebook Food" })).toHaveAttribute("href", "/words/lists/aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee");
    expect(post.mock.calls[1]).toEqual(post.mock.calls[2]);
    expect(post.mock.calls[1]).toEqual(["/learner/me/lists/apply-topic-proposal", { name: "Food", concept_ids: [id] }]);
  });
  it("does not offer confirmation for model IDs outside the selected words", async () => {
    const post = vi.fn().mockResolvedValue({ groups: [{ name: "Bad", concept_ids: ["foreign"] }] });
    mount(post); const user = userEvent.setup();
    await user.click(await screen.findByLabelText("apple"));
    await user.click(screen.getByRole("button", { name: "Propose groups" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/valid proposal/);
    expect(screen.queryByRole("button", { name: /Confirm group/ })).not.toBeInTheDocument();
  });
});
