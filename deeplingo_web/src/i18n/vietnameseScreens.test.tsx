import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../app/container";
import { GrammarReview } from "../features/learningSession/GrammarReview";
import { NotebookTopicSuggestions } from "../features/words/NotebookTopicSuggestions";
import { I18nProvider } from "./i18n";

// The screens that used to hold Vietnamese text now take English keys: a Vietnamese learner must still see the same words.
function mount(container: object, children: React.ReactNode) {
  render(<I18nProvider language="vi"><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ContainerProvider container={container as AppContainer}>{children}</ContainerProvider>
  </QueryClientProvider></I18nProvider>);
}

describe("Vietnamese interface on the newest screens (FR-6.1)", () => {
  it("shows the grammar review in Vietnamese", async () => {
    const catalog = { language: "en", support_language: "vi", levels: ["A1"], bank_hash: "a".repeat(64),
      topics: [{ key: "t", title: "Chủ đề" }],
      points: [{ key: "en.a1.t", title: "Điểm", topic_key: "t", correct_count: 2, incorrect_count: 1 }], questions: [] };
    mount({ client: { get: async () => catalog } }, <GrammarReview />);
    expect(await screen.findByRole("button", { name: "Bắt đầu" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Ôn tập ngữ pháp" })).toBeInTheDocument();
    expect(screen.getByText("Điểm: 2 đúng, 1 sai")).toBeInTheDocument();
    expect(screen.getByText("Tất cả nhóm")).toBeInTheDocument();
  });

  it("shows the notebook proposals in Vietnamese", async () => {
    const words = { list: vi.fn().mockResolvedValue({ words: [] }) };
    mount({ words, client: { post: vi.fn() } }, <NotebookTopicSuggestions language="en" />);
    expect(await screen.findByRole("heading", { name: "Agent đề xuất gom từ" })).toBeInTheDocument();
    expect(await screen.findByText("Bạn chưa có từ đã lưu cho ngôn ngữ này.")).toBeInTheDocument();
    expect(screen.getByText("Chọn từ đã lưu (0/50)")).toBeInTheDocument();
  });
});
