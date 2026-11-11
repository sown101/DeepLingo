import { lazy } from "react";
import { Navigate, useParams } from "react-router-dom";

// One app route for the notebook's study screens keeps their loaders out of the first download.
const FlashcardScreen = lazy(() => import("./FlashcardScreen").then((m) => ({ default: m.FlashcardScreen })));
const WritingScreen = lazy(() => import("./WritingScreen").then((m) => ({ default: m.WritingScreen })));
const PracticeScreen = lazy(() => import("./PracticeScreen").then((m) => ({ default: m.PracticeScreen })));

export function StudyRoute() {
  const { mode } = useParams();
  if (mode === "flashcards") return <FlashcardScreen />;
  if (mode === "writing") return <WritingScreen />;
  if (mode === "practice") return <PracticeScreen />;
  return <Navigate to="/words" replace />;
}
