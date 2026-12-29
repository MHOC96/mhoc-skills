import type React from "react";
import type { EditPlan, PlanScene } from "../types";

/** A scene paints the full 1080x1920 frame, opaque. The scene layer handles reveal, return, matte and camera. */
export interface SceneProps {
  scene: PlanScene;
  frame: number;
  theme: EditPlan["theme"];
}
export type SceneComponent = React.FC<SceneProps>;
