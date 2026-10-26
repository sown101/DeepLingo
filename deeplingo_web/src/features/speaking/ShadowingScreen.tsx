import { Navigate, useParams } from "react-router-dom";

// Shadowing now lives beside the video on the watch page; old links land there.
export function ShadowingScreen() {
  const { libraryItemId = "" } = useParams();
  return <Navigate to={`/library/videos/${libraryItemId}/watch?mode=shadowing`} replace />;
}
