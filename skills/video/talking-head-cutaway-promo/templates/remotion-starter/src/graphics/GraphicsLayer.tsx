import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { cameraAt } from "../motion/CameraRig";
import type { EditPlan, GraphicKind, PlanGraphic } from "../types";
import { Battery } from "./Battery";
import { Checklist } from "./Checklist";
import { Flame } from "./Flame";
import { Paper } from "./Paper";
import { Scale } from "./Scale";
import type { GraphicComponent } from "./shared";
import { Splash } from "./Splash";
import { Sweat } from "./Sweat";

const DRAWINGS: Record<GraphicKind, GraphicComponent> = {
  sweat: Sweat,
  flame: Flame,
  splash: Splash,
  paper: Paper,
  scale: Scale,
  battery: Battery,
  checklist: Checklist,
};

export const GraphicsLayer: React.FC<{ plan: EditPlan; layer: PlanGraphic["layer"] }> = ({ plan, layer }) => {
  const frame = useCurrentFrame();
  const active = (plan.graphics ?? []).filter(
    (g) => g.layer === layer && frame >= g.startFrame && frame < g.endFrame,
  );
  if (active.length === 0) return null;

  // "behind" lives inside the camera rig, under the matte. Undo the camera so
  // that positions stay output pixels, as for the front layer.
  let undo: React.CSSProperties = {};
  if (layer === "behind") {
    const c = cameraAt(plan, frame);
    undo = {
      transformOrigin: `${c.originX}% ${c.originY}%`,
      transform: `scale(${1 / c.scale}) rotate(${-c.rotate}deg) translate(${-c.dx}px, ${-c.dy}px)`,
    };
  }
  const { width, height } = plan.video;
  return (
    <AbsoluteFill style={{ pointerEvents: "none", ...undo }}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} style={{ position: "absolute", inset: 0 }}>
        {active.map((g) => {
          const Drawing = DRAWINGS[g.kind];
          return (
            <g key={g.id} transform={`translate(${g.x} ${g.y})`}>
              <Drawing g={g} frame={frame} theme={plan.theme} />
            </g>
          );
        })}
      </svg>
    </AbsoluteFill>
  );
};
