import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "./AppShell";

vi.mock("./AuthProvider", () => ({ useAuth: () => ({ signOut: vi.fn() }) }));
vi.mock("../features/companion/AgentConversation", () => ({
  AgentConversation: () => <><p>Agent reply</p><p>Learner reply</p></>,
}));

beforeEach(() => vi.stubGlobal("scrollTo", vi.fn()));
afterEach(() => vi.unstubAllGlobals());

function mount(path = "/words") {
  return render(<MemoryRouter initialEntries={[path]}><Routes>
    <Route element={<AppShell />}><Route path={path} element={<h1>My words stay visible</h1>} /></Route>
  </Routes></MemoryRouter>);
}

describe("Agent in the app shell", () => {
  it.each(["/library", "/learning-progress"])("does not show a persistent Tata launcher on %s", path => {
    mount(path);
    expect(screen.queryByRole("button", { name: "Open agent" })).not.toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Primary" })).toBeVisible();
  });
  it("opens the shared conversation over the current screen and restores focus on close", async () => {
    mount();
    const launcher = screen.getByRole("button", { name: "Open agent" });
    expect(screen.queryByRole("link", { name: "Speaking" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review" })).toHaveAttribute("href", "/review/quick");
    expect(screen.getByRole("link", { name: "Notebook" })).toHaveAttribute("href", "/words/lists");
    expect(within(screen.getByRole("navigation", { name: "Primary" })).getAllByRole("link")).toHaveLength(5);
    expect(screen.getByRole("link", { name: "Talk with Tata" })).toHaveAttribute("href", "/agent?mode=voice&entry=home");
    await userEvent.click(launcher);
    const panel = await screen.findByRole("dialog", { name: "Agent conversation" });
    expect(within(panel).getByText("Agent reply")).toBeVisible();
    expect(within(panel).getByText("Learner reply")).toBeVisible();
    expect(screen.getByRole("heading", { name: "My words stay visible" })).toBeVisible();
    expect(within(panel).getByRole("link", { name: "Open full conversation" })).toHaveAttribute("href", "/agent?entry=home");
    await userEvent.click(within(panel).getByRole("button", { name: "Close agent" }));
    expect(screen.queryByRole("dialog", { name: "Agent conversation" })).not.toBeInTheDocument();
    expect(launcher).toHaveFocus();
  });

  it.each(["ctrlKey", "metaKey"])("toggles the panel with %s + L and closes with Escape", async modifier => {
    mount();
    fireEvent.keyDown(window, { key: "l", [modifier]: true });
    await screen.findByRole("dialog", { name: "Agent conversation" });
    fireEvent.keyDown(window, { key: "l", [modifier]: true });
    expect(screen.queryByRole("dialog", { name: "Agent conversation" })).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: "l", [modifier]: true });
    await screen.findByRole("dialog", { name: "Agent conversation" });
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "Agent conversation" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open agent" })).toHaveFocus();
  });
});
