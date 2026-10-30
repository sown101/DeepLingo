import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { useModalDialog } from "../../lib/modalA11y";
import type { LibraryVideoSummary } from "../../lib/api/dto";
import { CoverageBadge } from "../coverage/CoverageViews";
import type { CoverageSummary } from "../coverage/coverageModels";
import { T, useT, tr } from "../../i18n/i18n";

const POLL_INTERVAL_MS = 4_000;

export function LibraryScreen() {
  const t = useT();
  const { library, coverage } = useContainer();
  const queryClient = useQueryClient();
  const [importOpen, setImportOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const libraryQuery = useQuery({
    queryKey: ["library"],
    queryFn: () => library.listVideos(),
  });

  // Memoize the list identity so downstream memos/effects keyed on it do not
  // recompute on every render of the polling loop.
  const videos = useMemo(() => libraryQuery.data ?? [], [libraryQuery.data]);

  // L1c: an estimate of how much of each video the learner can follow. It only decorates the cards:
  // while it loads, or if it fails, the Library looks exactly as before.
  const hasReadyVideo = videos.some((video) => video.processing_status === "ready");
  const coverageQuery = useQuery({
    queryKey: ["video-coverage"],
    queryFn: () => coverage.forLibrary(),
    enabled: hasReadyVideo,
    retry: false,
    staleTime: 60_000,
  });
  const coverageById = useMemo(
    () => new Map((coverageQuery.data ?? []).map((item) => [item.libraryItemId, item] as const)),
    [coverageQuery.data],
  );
  const activeIds = useMemo(
    () =>
      videos
        .filter((v) => v.processing_status === "pending" || v.processing_status === "processing")
        .map((v) => v.library_item_id),
    [videos],
  );

  // One-shot polling timer: refresh only while an item is pending/processing.
  const pollTimer = useRef<number | null>(null);
  useEffect(() => {
    if (activeIds.length === 0) {
      if (pollTimer.current !== null) {
        window.clearTimeout(pollTimer.current);
        pollTimer.current = null;
      }
      return;
    }
    if (pollTimer.current !== null) return;
    pollTimer.current = window.setTimeout(() => {
      pollTimer.current = null;
      libraryQuery.refetch().finally(() => {
        // next timer is scheduled by the effect rerun after data changes
      });
    }, POLL_INTERVAL_MS);
    return () => {
      if (pollTimer.current !== null) {
        window.clearTimeout(pollTimer.current);
        pollTimer.current = null;
      }
    };
  }, [activeIds.length, libraryQuery]);

  const importMutation = useMutation({
    mutationFn: (url: string) => library.importVideo(url),
    onSuccess: () => {
      setImportOpen(false);
      setActionError(null);
      queryClient.invalidateQueries({ queryKey: ["library"] });
    },
    onError: (error) => {
      setActionError(importErrorMessage(error));
    },
  });

  const retryMutation = useMutation({
    mutationFn: (libraryItemId: string) => library.retryVideo(libraryItemId),
    onSuccess: () => {
      setActionError(null);
      queryClient.invalidateQueries({ queryKey: ["library"] });
    },
    onError: (error) => {
      setActionError(importErrorMessage(error));
    },
  });

  const retryLearningMutation = useMutation({
    mutationFn: (libraryItemId: string) => library.retryLearning(libraryItemId),
    onSuccess: () => {
      setActionError(null);
      queryClient.invalidateQueries({ queryKey: ["library"] });
    },
    onError: (error) => {
      setActionError(importErrorMessage(error));
    },
  });

  const [filter, setFilter] = useState<FilterKey>("all");

  function refresh() {
    libraryQuery.refetch();
  }

  return (
    <section className="stack">
      <div className="page-head">
        <div className="stack tight">
          <h1><T>Library</T></h1>
          <p className="muted page-sub"><T>Import a YouTube video to start learning from real content.</T></p>
        </div>
        <div className="row">
          <button type="button" className="btn primary" onClick={() => setImportOpen(true)}>
            <T>Add video</T>
          </button>
        </div>
      </div>

      {actionError ? (
        <div className="banner error" role="alert">
          {actionError}
        </div>
      ) : null}

      {libraryQuery.isLoading ? <p role="status"><T>Loading your Library…</T></p> : null}

      {libraryQuery.isError ? (
        <div className="card error-card" role="alert">
          <p><T>Your Library could not be loaded.</T></p>
          <button type="button" className="btn secondary" onClick={refresh}>
            <T>Retry</T>
          </button>
        </div>
      ) : null}

      {!libraryQuery.isLoading && !libraryQuery.isError && videos.length === 0 ? (
        <div className="card empty-state">
          <h2><T>Your Library is empty</T></h2>
          <p className="muted"><T>Import a YouTube video to start learning from real content.</T></p>
          <button type="button" className="btn primary" onClick={() => setImportOpen(true)}>
            <T>Add your first video</T>
          </button>
        </div>
      ) : null}

      {videos.length > 0 ? (
        <div className="segmented" role="group" aria-label={t("Filter videos")}>
          <span
            className="segmented-thumb"
            aria-hidden="true"
            style={{ transform: `translateX(${FILTERS.findIndex((f) => f.key === filter) * 100}%)` }}
          />
          {FILTERS.map((f) => (
            <button
              key={f.key}
              type="button"
              aria-pressed={filter === f.key}
              className={filter === f.key ? "active" : ""}
              onClick={() => setFilter(f.key)}
            >
              {t(f.label)}
            </button>
          ))}
        </div>
      ) : null}

      <ul className="library-list">
        {videos.filter((video) => matchesFilter(video, filter)).map((video) => (
          <LibraryCard
            key={video.library_item_id}
            video={video}
            coverage={coverageById.get(video.library_item_id) ?? null}
            onRetry={() => retryMutation.mutate(video.library_item_id)}
            onRetryLearning={() => retryLearningMutation.mutate(video.library_item_id)}
            busy={
              retryMutation.isPending && retryMutation.variables === video.library_item_id
            }
          />
        ))}
      </ul>

      {importOpen ? (
        <ImportDialog
          busy={importMutation.isPending}
          onCancel={() => {
            setImportOpen(false);
            setActionError(null);
          }}
          onSubmit={(url) => importMutation.mutate(url)}
        />
      ) : null}
    </section>
  );
}

function LibraryCard({
  video,
  coverage,
  onRetry,
  onRetryLearning,
  busy,
}: {
  video: LibraryVideoSummary;
  coverage: CoverageSummary | null;
  onRetry: () => void;
  onRetryLearning: () => void;
  busy: boolean;
}) {
  const t = useT();
  const ready = video.processing_status === "ready";
  const learningFailed = video.learning_status === "failed";
  const retryable = video.failure?.retryable === true;
  return (
    <li className="card library-card">
      <div className="library-thumb">
        {video.thumbnail_url ? (
          <img src={video.thumbnail_url} alt="" loading="lazy" />
        ) : (
          <div className="thumb-fallback" aria-hidden="true" />
        )}
      </div>
      <div className="library-body">
        <h2>{video.title}</h2>
        <p className="muted">
          {t(formatDuration(video.duration_ms))} · {video.language_code}
          {ready && video.learning_status === "ready"
            ? ` · ${t(video.learning_object_count === 1 ? "{n} learning item" : "{n} learning items", { n: video.learning_object_count })}`
            : ""}
        </p>
        <StatusLine video={video} />
        {ready && coverage?.label && coverage.coverage !== null ? (
          <p><CoverageBadge label={coverage.label} coverage={coverage.coverage} languageCode={coverage.languageCode} /></p>
        ) : null}
      </div>
      <div className="library-actions">
        {ready ? (
          <Link className="btn primary" to={`/library/videos/${video.library_item_id}`}>
            <T>Open</T>
          </Link>
        ) : null}
        {video.processing_status === "failed" && retryable ? (
          <button type="button" className="btn secondary" onClick={onRetry} disabled={busy}>
            {busy ? <T>Retrying…</T> : <T>Retry</T>}
          </button>
        ) : null}
        {ready && learningFailed ? (
          <button type="button" className="btn secondary" onClick={onRetryLearning} disabled={busy}>
            {busy ? <T>Retrying…</T> : <T>Retry preparation</T>}
          </button>
        ) : null}
      </div>
    </li>
  );
}

function StatusLine({ video }: { video: LibraryVideoSummary }) {
  switch (video.processing_status) {
    case "pending":
      return (
        <p className="status pending" role="status">
          <T>Pending — waiting to be processed</T>
        </p>
      );
    case "processing":
      return (
        <p className="status processing" role="status">
          <T>Processing…</T>
        </p>
      );
    case "ready":
      switch (video.learning_status) {
        case "ready":
          return <p className="status ready"><T>Ready for practice</T></p>;
        case "processing":
          return (
            <p className="status processing" role="status">
              <T>Preparing learning material…</T>
            </p>
          );
        case "not_started":
          return <p className="status"><T>Ready to watch</T></p>;
        case "no_content":
          return <p className="status muted"><T>No practice material available</T></p>;
        case "failed":
          return <p className="status failed"><T>Practice preparation failed</T></p>;
        default:
          return null;
      }
    case "failed":
      return (
        <p className="status failed" role="alert">
          <T>{failureCopy(video.failure?.code) ?? "Processing failed"}</T>
          {video.failure?.retryable ? <T>— you can retry.</T> : <T>— this video cannot be retried.</T>}
        </p>
      );
    default:
      return null;
  }
}

function failureCopy(code: string | undefined): string | null {
  switch (code) {
    case "invalid_video_url":
      return "The video link was not valid";
    case "video_unavailable":
      return "The video is unavailable";
    case "transcript_unavailable":
      return "No transcript was available for this video";
    case "unsupported_content":
      return "This content is not supported yet";
    case "processing_failed":
      return "Processing failed unexpectedly";
    default:
      return null;
  }
}

function formatDuration(durationMs: number | null): string {
  if (durationMs === null || durationMs <= 0) return "Unknown length";
  const totalSeconds = Math.floor(durationMs / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

function ImportDialog({
  busy,
  onSubmit,
  onCancel,
}: {
  busy: boolean;
  onSubmit: (url: string) => void;
  onCancel: () => void;
}) {
  const t = useT();
  const [url, setUrl] = useState("");
  const dialogRef = useModalDialog<HTMLFormElement>(onCancel);
  const valid = /^https?:\/\/[^\s]+$/i.test(url.trim());
  function submit(event: FormEvent) {
    event.preventDefault();
    if (valid) onSubmit(url.trim());
  }
  return (
    <div className="dialog-backdrop">
      <form
        ref={dialogRef}
        className="card dialog"
        onSubmit={submit}
        role="dialog"
        aria-modal="true"
        aria-labelledby="import-dialog-title"
        tabIndex={-1}
      >
        <h2 id="import-dialog-title"><T>Import YouTube video</T></h2>
        <p className="muted"><T>Paste a YouTube link. Processing may take a few minutes.</T></p>
        <label htmlFor="video-url"><T>Video URL</T></label>
        <input
          id="video-url"
          type="url"
          required
          placeholder={t("https://www.youtube.com/watch?v=…")}
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          autoFocus
        />
        <div className="row end">
          <button type="button" className="btn ghost" onClick={onCancel}>
            <T>Cancel</T>
          </button>
          <button type="submit" className="btn primary" disabled={busy || !valid}>
            {busy ? <T>Importing…</T> : <T>Import</T>}
          </button>
        </div>
      </form>
    </div>
  );
}

export function importErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.detail.code === "invalid_video_url") {
      return tr("That link is not a valid YouTube URL.");
    }
    // O12: importing a video that still needs AI work spends a per-learner budget.
    if (error.detail.code === "new_video_budget_exhausted") {
      return tr("You have reached the limit for importing new videos for now. Videos that are already prepared do not count. Please try again later.");
    }
    if (error.detail.code === "import_rate_limited") {
      return tr("Too many import requests. Please wait a moment and try again.");
    }
    if (error.kind === "network" || error.kind === "timeout") {
      return tr("We could not reach the server. Please try again.");
    }
    if (error.kind === "server") {
      return tr("The service is temporarily unavailable. Please try again.");
    }
    return tr("The video could not be imported. Please check the link and try again.");
  }
  return tr("The video could not be imported. Please try again.");
}

type FilterKey = "all" | "ready" | "preparing";

const FILTERS: { key: FilterKey; label: string }[] = [
  { key: "all", label: "All" },
  { key: "ready", label: "Ready" },
  { key: "preparing", label: "Preparing" },
];

// Presentation-only filter over server statuses; it never changes them.
function matchesFilter(video: LibraryVideoSummary, filter: FilterKey): boolean {
  if (filter === "all") return true;
  const ready = video.processing_status === "ready" && video.learning_status === "ready";
  if (filter === "ready") return ready;
  return (
    video.processing_status === "pending" ||
    video.processing_status === "processing" ||
    (video.processing_status === "ready" &&
      (video.learning_status === "processing" || video.learning_status === "not_started"))
  );
}
