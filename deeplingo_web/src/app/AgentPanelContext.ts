import { createContext } from "react";
import type { CompanionPhase } from "../features/companion/CompanionConversation";

// The video keeps its player context; its conversation is displayed in the shared Tata panel.
export const AgentPanelContext = createContext<{
  host: HTMLDivElement | null;
  onPhaseChange: (phase: CompanionPhase) => void;
  onSegmentChange?: (segmentId: string | null) => void;
} | null>(null);
