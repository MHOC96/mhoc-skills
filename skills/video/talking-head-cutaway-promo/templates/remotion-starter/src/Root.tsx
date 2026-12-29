import React from "react";
import { Composition } from "remotion";
import {
  SubtitlesFx,
  calculateSubtitlesFxMetadata,
  defaultSubtitlesFxProps,
} from "./SubtitlesFx";

// Size, fps and duration below are placeholders: calculateMetadata replaces
// them with the values in the edit plan.
export const Root: React.FC = () => (
  <Composition
    id="SubtitlesFx"
    component={SubtitlesFx}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={1}
    defaultProps={defaultSubtitlesFxProps}
    calculateMetadata={calculateSubtitlesFxMetadata}
  />
);
