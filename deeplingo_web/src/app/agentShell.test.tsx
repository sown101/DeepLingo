import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "./AppShell";

vi.mock("./AuthProvider", () => ({ useAuth: () => ({ signOut: vi.fn() }) }));
vi.mock("../features/companion/CompanionConversation", () => ({
  CompanionConversation: () => <><p>Agent reply</p><p>Learner reply</p></>,
}));

beforeEach(() => vi.stubGlobal("scrollTo", vi.fn()));
afterEach(() => vi.unstubAllGlobals());

function mount() {
  return render(<MemoryRouter initialEntries={["/words"]}><Routes>
    <Route element={<AppShell />}><Route path="/words" element={<h1>My words stay visible</h1>} /></Route>
  </Routes></MemoryRouter>);
}

describe("Agent in the app shell", () => {
  it("opens the shared conversation beside the current screen and restores focus on close", async () => {
    mount();
    const launcher = screen.getByRole("button", { name: "Open agent" });
    expect(screen.queryByRole("link", { name: "Speaking" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review" })).toHaveAttribute("href", "/review/quick");
    await userEvent.click(launcher);
    const panel = await screen.findByRole("complementary", { name: "Agent conversation" });
    expect(within(panel).getByText("Agent reply")).toBeVisible();
    expect(within(panel).getByText("Learner reply")).toBeVisible();
    expect(screen.getByRole("heading", { name: "My words stay visible" })).toBeVisible();
    expect(within(panel).getByRole("link", { name: "Open full conversation" })).toHaveAttribute("href", "/agent?entry=home");
    await userEvent.click(within(panel).getByRole("button", { name: "Close agent" }));
    expect(screen.queryByRole("complementary", { name: "Agent conversation" })).not.toBeInTheDocument();
    expect(launcher).toHaveFocus();
  });

  it.each(["ctrlKey", "metaKey"])("toggles the panel with %s + L and closes with Escape", async modifier => {
    mount();
    fireEvent.keyDown(window, { key: "l", [modifier]: true });
    await screen.findByRole("complementary", { name: "Agent conversation" });
    fireEvent.keyDown(window, { key: "l", [modifier]: true });
    expect(screen.queryByRole("complementary", { name: "Agent conversation" })).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: "l", [modifier]: true });
    await screen.findByRole("complementary", { name: "Agent conversation" });
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("complementary", { name: "Agent conversation" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open agent" })).toHaveFocus();
  });
});
