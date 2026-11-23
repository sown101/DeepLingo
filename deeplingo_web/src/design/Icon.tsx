import type { ComponentType } from "react";
import BarChart2 from "lucide-react/icons/bar-chart-2";
import Book from "lucide-react/icons/book";
import BookOpen from "lucide-react/icons/book-open";
import Calendar from "lucide-react/icons/calendar";
import Captions from "lucide-react/icons/captions";
import Check from "lucide-react/icons/check";
import ChevronLeft from "lucide-react/icons/chevron-left";
import ChevronRight from "lucide-react/icons/chevron-right";
import Film from "lucide-react/icons/film";
import Flame from "lucide-react/icons/flame";
import HelpCircle from "lucide-react/icons/help-circle";
import Home from "lucide-react/icons/home";
import Layers from "lucide-react/icons/layers";
import LogOut from "lucide-react/icons/log-out";
import Mic from "lucide-react/icons/mic";
import MoreHorizontal from "lucide-react/icons/more-horizontal";
import Pause from "lucide-react/icons/pause";
import PenLine from "lucide-react/icons/pen-line";
import Play from "lucide-react/icons/play";
import Plus from "lucide-react/icons/plus";
import RefreshCw from "lucide-react/icons/refresh-cw";
import Scissors from "lucide-react/icons/scissors";
import Search from "lucide-react/icons/search";
import SlidersHorizontal from "lucide-react/icons/sliders-horizontal";
import Sparkles from "lucide-react/icons/sparkles";
import Trash2 from "lucide-react/icons/trash-2";
import User from "lucide-react/icons/user";
import X from "lucide-react/icons/x";

const ICONS = {
  home: Home,
  library: Film,
  notebook: BookOpen,
  review: Layers,
  chart: BarChart2,
  back: ChevronLeft,
  chevron: ChevronRight,
  close: X,
  profile: User,
  settings: SlidersHorizontal,
  logout: LogOut,
  search: Search,
  plus: Plus,
  flame: Flame,
  calendar: Calendar,
  check: Check,
  analyze: Sparkles,
  subtitles: Captions,
  scissors: Scissors,
  dictation: PenLine,
  mic: Mic,
  questions: HelpCircle,
  more: MoreHorizontal,
  refresh: RefreshCw,
  book: Book,
  pause: Pause,
  play: Play,
  trash: Trash2,
} satisfies Record<string, ComponentType<{ size?: number; strokeWidth?: number; "aria-hidden"?: boolean }>>;

export function Icon({ name }: { name: keyof typeof ICONS }) {
  const Component = ICONS[name];
  return <Component size={20} strokeWidth={1.8} aria-hidden />;
}

export function IconGlyph({ d, filled = false }: { d: string; filled?: boolean }) {
  return <svg width="20" height="20" viewBox="0 0 24 24" fill={filled ? "currentColor" : "none"} stroke={filled ? undefined : "currentColor"} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;
}
