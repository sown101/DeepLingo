import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../../app/container";
import { useModalDialog } from "../../../lib/modalA11y";
import type { GrammarScope } from "./grammarModels";

export function GrammarSheet({ libraryItemId, segmentId, span, initialScope, supportLanguage, onClose }: {
  libraryItemId: string; segmentId: string; span: { start: number; end: number }; initialScope: GrammarScope;
  supportLanguage: string; onClose: () => void;
}) {
  const { playback } = useContainer();
  const ref = useModalDialog(onClose);
  const [scope, setScope] = useState(initialScope);
  const query = useQuery({
    queryKey: ["transcript-grammar", libraryItemId, segmentId, span.start, span.end, scope, supportLanguage],
    queryFn: () => playback.explainGrammar(libraryItemId, segmentId, span, scope),
    retry: false, staleTime: Infinity, refetchOnWindowFocus: false, refetchOnReconnect: false,
  });
  const data = query.data;
  return <div className="dialog-backdrop">
    <div ref={ref} className="card dialog concept-sheet" role="dialog" aria-modal="true"
      aria-labelledby="grammar-sheet-title" tabIndex={-1}>
      <div className="row between">
        <h2 id="grammar-sheet-title">Giải thích ngữ pháp</h2>
        <button type="button" className="btn ghost" onClick={onClose} aria-label="Đóng giải thích ngữ pháp">Đóng</button>
      </div>
      {query.isLoading ? <p role="status">Đang phân tích đoạn đã chọn…</p> : null}
      {query.isError ? <div>
        <p role="alert">Chưa giải thích được đoạn này. Bạn có thể chọn đoạn ngắn hơn hoặc thử lại.</p>
        <button type="button" className="btn secondary" onClick={() => void query.refetch()}>Thử lại</button>
      </div> : null}
      {data ? <>
        <blockquote>{data.source_text}</blockquote>
        <p className="small muted" role="note">{data.source === "ai_unverified"
          ? "AI giải thích, chưa kiểm chứng" : "Nội dung soạn sẵn, chưa duyệt"}</p>
        {(["sentence_structure", "grammar", "important_words"] as const).map(key => <section key={key}>
          <h3>{data.explanation[key].title}</h3>
          <p style={{ whiteSpace: "pre-line" }}>{data.explanation[key].text}</p>
        </section>)}
      </> : null}
      {scope === "selection" ? <button type="button" className="btn secondary" disabled={query.isLoading}
        onClick={() => setScope("sentence")}>Phân tích cả câu</button> : null}
    </div>
  </div>;
}
