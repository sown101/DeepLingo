import { lazy, useCallback, useMemo } from "react";
import { Routes, Route, Navigate, useLocation, useParams } from "react-router-dom";
import { AuthProvider, useAuth } from "./app/AuthProvider";
import { RequireAuth } from "./app/RequireAuth";
import { RequireOnboarding } from "./app/RequireOnboarding";
import { RouteSuspense } from "./app/RouteSuspense";
import { ContainerProvider, buildContainer } from "./app/container";
import { loadConfig, isConfigured } from "./lib/config";
import { createSupabaseGateway } from "./lib/auth/authGateway";
import { AuthScreen } from "./features/auth/AuthScreen";
import { ForgotPasswordScreen } from "./features/auth/ForgotPasswordScreen";
import { ResetPasswordScreen } from "./features/auth/ResetPasswordScreen";
import { I18nProvider, T } from "./i18n/i18n";

// Feature screens load on demand per route (see RouteSuspense). Auth stays
// eager: it is the first surface every visitor reaches.
const AppShell = lazy(() =>
  import("./app/AppShell").then((m) => ({ default: m.AppShell })),
);
const OnboardingScreen = lazy(() =>
  import("./features/onboarding/OnboardingScreen").then((m) => ({ default: m.OnboardingScreen })),
);
const HomeScreen = lazy(() =>
  import("./features/home/HomeScreen").then((m) => ({ default: m.HomeScreen })),
);
const WatchScreen = lazy(() =>
  import("./features/video/WatchScreen").then((m) => ({ default: m.WatchScreen })),
);
const ProgressScreen = lazy(() => import("./features/progress/ProgressScreen").then((m) => ({ default: m.ProgressScreen })));
const QuickReviewScreen = lazy(() =>
  import("./features/learningSession/ReviewScreen").then((m) => ({ default: m.ReviewScreen })),
);
const ShadowingScreen = lazy(() =>
  import("./features/speaking/ShadowingScreen").then((m) => ({ default: m.ShadowingScreen })),
);
const WordListsScreen = lazy(() =>
  import("./features/words/WordListsScreen").then((m) => ({ default: m.WordListsScreen })),
);
const WordListScreen = lazy(() =>
  import("./features/words/WordListScreen").then((m) => ({ default: m.WordListScreen })),
);
const WordSetScreen = lazy(() => import("./features/words/WordSetScreen").then((m) => ({ default: m.WordSetScreen })));
const FlashcardScreen = lazy(() => import("./features/notebookStudy/FlashcardScreen").then((m) => ({ default: m.FlashcardScreen })));
const WritingScreen = lazy(() => import("./features/notebookStudy/WritingScreen").then((m) => ({ default: m.WritingScreen })));
const PracticeScreen = lazy(() => import("./features/notebookStudy/PracticeScreen").then((m) => ({ default: m.PracticeScreen })));
const MyWordsScreen = lazy(() =>
  import("./features/words/MyWordsScreen").then((m) => ({ default: m.MyWordsScreen })),
);
const PrivacyScreen = lazy(() =>
  import("./features/privacy/PrivacyScreen").then((m) => ({ default: m.PrivacyScreen })),
);
const AccountScreen = lazy(() =>
  import("./features/account/AccountScreen").then((m) => ({ default: m.AccountScreen })),
);

const LearningSessionScreen = lazy(() =>
  import("./features/learningSession/LearningSessionScreen").then((m) => ({ default: m.LearningSessionScreen })),
);
const AgentScreen = lazy(() => import("./features/companion/AgentScreen").then(module => ({ default: module.AgentScreen })));
const LandingScreen = lazy(() => import("./features/landing/LandingScreen").then(module => ({ default: module.LandingScreen })));

function AgentRedirect({ mode, practice }: { mode: string; practice?: string }) {
  const location = useLocation();
  const params = new URLSearchParams(location.search);
  params.set("mode", mode);
  if (practice) params.set("practice", practice);
  return <Navigate replace to={{ pathname: "/agent", search: `?${params}`, hash: location.hash }} state={location.state} />;
}

// The video detail page was removed: a video opens straight into Watch, which has every practice tool.
function VideoRedirect() {
  const { libraryItemId } = useParams();
  return <Navigate replace to={`/library/videos/${libraryItemId}/watch`} />;
}

function ConfigGate({ children }: { children: React.ReactNode }) {
  const config = loadConfig();
  // Production builds enforce the safe API-origin policy (HTTPS, no
  // localhost/dev infrastructure); development stays permissive.
  if (!isConfigured(config, import.meta.env.PROD)) {
    return (
      <div className="page-center">
        <h1><T>Configuration required</T></h1>
        <p>
          <T>This build is missing valid browser configuration. Required variables:</T>{" "}
          <code>VITE_API_BASE_URL</code>, <code>VITE_SUPABASE_URL</code>,{" "}
          <code>VITE_SUPABASE_PUBLISHABLE_KEY</code><T>. In production builds the API origin must use HTTPS (same-origin</T> <code>/api/v1/v3</code> <T>is also supported) and must not point at development infrastructure.</T>
        </p>
      </div>
    );
  }
  return children;
}

export function App() {
  return <Routes>
    <Route path="/" element={<RouteSuspense><LandingScreen /></RouteSuspense>} />
    <Route path="/landing" element={<RouteSuspense><LandingScreen /></RouteSuspense>} />
    <Route path="*" element={<ConfiguredApp />} />
  </Routes>;
}

function ConfiguredApp() {
  const gateway = useMemo(() => createSupabaseGateway(loadConfig()), []);
  return (
    <ConfigGate>
      <AuthProvider gateway={gateway}>
        <AppRoutesWithContainer />
      </AuthProvider>
    </ConfigGate>
  );
}

function AppRoutesWithContainer() {
  const { gateway, signOut, requestScope } = useAuth();
  const onUnauthorized = useCallback(() => { void signOut().catch(() => {}); }, [signOut]);
  const container = useMemo(() => buildContainer(loadConfig(), gateway, onUnauthorized, requestScope), [gateway, onUnauthorized, requestScope]);
  return (
    <ContainerProvider container={container}>
      <RouteSuspense>
        <Routes>
          <Route path="/signin" element={<I18nProvider language="vi"><AuthGate /></I18nProvider>} />
          <Route path="/forgot-password" element={<I18nProvider language="vi"><ForgotPasswordScreen /></I18nProvider>} />
          <Route path="/privacy" element={<I18nProvider language="vi"><PrivacyScreen /></I18nProvider>} />
          <Route path="/reset-password" element={<I18nProvider language="vi"><ResetPasswordScreen /></I18nProvider>} />
          <Route element={<RequireAuth />}>
            {/* Like sign-in, set-up speaks Vietnamese before the learner has chosen a support language. */}
            <Route path="/onboarding" element={<I18nProvider language="vi"><OnboardingGate /></I18nProvider>} />
            <Route element={<RequireOnboarding />}>
              <Route element={<AppShell />}>
                <Route path="/home" element={<HomeScreen />} />
                {/* The Library screen was folded into Home. */}
                <Route path="/library" element={<Navigate to="/home" replace />} />
                <Route path="/library/videos/:libraryItemId" element={<VideoRedirect />} />
                <Route path="/library/videos/:libraryItemId/watch" element={<WatchScreen />} />
                <Route
                  path="/library/videos/:libraryItemId/known-check/:learningObjectId"
                  element={<LearningSessionScreen />}
                />
                {/* The Progress screen was folded into Home's weekly card and the notebook's word stages. */}
                <Route path="/learning-progress" element={<Navigate to="/home" replace />} />
                <Route path="/words" element={<MyWordsScreen />} />
                <Route path="/words/lists" element={<WordListsScreen />} />
                <Route path="/words/lists/:listId" element={<WordListScreen />} />
                <Route path="/words/sets/:setKey" element={<WordSetScreen />} />
                <Route path="/notebook/:scope/flashcards" element={<FlashcardScreen />} />
                <Route path="/notebook/:scope/writing" element={<WritingScreen />} />
                <Route path="/notebook/:scope/practice" element={<PracticeScreen />} />
                {/* The one-word practice was removed (2026-11-05): the notebook's Learn mode asks the same questions. */}
                <Route path="/words/:conceptId/practice" element={<Navigate to="/words" replace />} />
                <Route path="/review/quick" element={<QuickReviewScreen />} />
                <Route path="/library/videos/:libraryItemId/shadowing" element={<ShadowingScreen />} />
                <Route path="/agent" element={<AgentScreen />} />
                <Route path="/speaking/jam" element={<AgentRedirect mode="voice" practice="jam" />} />
                <Route path="/speaking" element={<AgentRedirect mode="conversation" />} />
                <Route path="/companion" element={<AgentRedirect mode="conversation" />} />
                <Route path="/companion/realtime" element={<AgentRedirect mode="voice" />} />
                <Route path="/companion/speak" element={<AgentRedirect mode="voice" />} />
                {/* M1 Q1: the mastery-based Progress screen is hidden on web; its data is kept. */}
                <Route path="/progress" element={<ProgressScreen />} />
                <Route path="/account" element={<AccountScreen />} />
              </Route>
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/signin" replace />} />
        </Routes>
      </RouteSuspense>
    </ContainerProvider>
  );
}

function AuthGate() {
  return (
    <AuthAware>
      {(status) => (status === "authenticated" ? <Navigate to="/onboarding" replace /> : <AuthScreen />)}
    </AuthAware>
  );
}

function AuthAware({ children }: { children: (status: "loading" | "authenticated" | "unauthenticated") => React.ReactNode }) {
  const { status } = useAuth();
  return <>{children(status)}</>;
}

function OnboardingGate() {
  const { status } = useAuth();
  return status === "authenticated" ? <OnboardingScreen /> : <Navigate to="/signin" replace />;
}
