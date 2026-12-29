/**
 * edit_plan.json contract. Single source of truth for the subtitles-fx mode.
 * All times are integer FRAMES at video.fps. Ranges are [startFrame, endFrame).
 * All positions are pixels in the 1080x1920 output frame.
 */
export type CaptionStyle =
  | "pop"      // default: quick clean word pops
  | "slam"     // key word crashes in large, with motion blur and settle
  | "cascade"  // letters arrive one by one
  | "stack"    // 2-3 lines of mixed size building up
  | "sweep"    // accent box wipes behind the key word
  | "behind";  // giant word between background and speaker (needs a matte)

/** chest = default zone (dark torso). lower = under chest. top = above head, used by "behind". */
export type CaptionAnchor = "chest" | "lower" | "top";

export interface PlanWord {
  text: string;
  startFrame: number;
  endFrame: number;
  /** 0 = normal, 1 = accent colour, 2 = hero (big treatment) */
  emphasis: 0 | 1 | 2;
}

export interface PlanPhrase {
  id: string;
  /** First frame anything is visible. */
  startFrame: number;
  /** First frame nothing is visible; exit animation finishes before this. */
  endFrame: number;
  style: CaptionStyle;
  anchor: CaptionAnchor;
  words: PlanWord[];
  /** Replaces safe.bottom for this phrase. */
  safeBottom?: number;
}

/** Eased camera segment. Outside all segments scale is 1. Must not overlap. */
export interface CameraSegment {
  startFrame: number;
  endFrame: number;
  /** punch = fast overshoot to toScale then hold; push = slow eased move; hold = constant toScale */
  type: "punch" | "push" | "hold";
  fromScale: number;
  toScale: number;
  /** Transform origin in percent of frame. */
  originX: number;
  originY: number;
}

export interface Impact {
  frame: number;
  /** 0..1 */
  strength: number;
}

export interface PlanTransition {
  /** Cut frame: first frame of the new shot. Effect is centred here. */
  frame: number;
  type: "whip" | "zoomblur" | "flash" | "rgbsplit";
  durationInFrames: number;
  direction?: "left" | "right" | "up" | "down";
}

export interface SfxCue {
  frame: number;
  /** Path relative to public/, e.g. "sfx/whoosh_fast.wav" */
  file: string;
  gainDb: number;
}

export interface MatteClip {
  startFrame: number;
  endFrame: number;
  /** VP9-alpha webm relative to public/; its frame 0 is startFrame. */
  src: string;
}

export interface Box { x: number; y: number; w: number; h: number }

export type GraphicKind =
  | "sweat" | "flame" | "splash" | "paper" | "scale" | "battery" | "checklist";

/** Small illustration of what is being said. Positions are output pixels, not moved by the camera. */
export interface PlanGraphic {
  id: string;
  kind: GraphicKind;
  /** Range [startFrame, endFrame), entry and exit included. */
  startFrame: number;
  endFrame: number;
  /** Centre and width of the graphic's box in px. */
  x: number;
  y: number;
  size: number;
  /** front = above the speaker; behind = between background and speaker (needs a matte). */
  layer: "front" | "behind";
  /** Absolute frames where something happens, meaning defined per kind (see graphics/README.md). */
  beats: number[];
  /** Short text taken from the spoken words only. */
  labels?: string[];
  /** checklist only; default grid. size is the width of the whole graphic. */
  layout?: "grid" | "column" | "row";
}

export type SceneKind = "fire" | "heatice" | "water" | "research" | "battery" | "habits";

/** Full-frame animated background that replaces the room while the speaker stays in front (needs a full-body matte). */
export interface PlanScene {
  id: string;
  kind: SceneKind;
  /** Range [startFrame, endFrame), including the reveal and the return to the room. */
  startFrame: number;
  endFrame: number;
  /** Absolute frames where something happens, meaning per kind (see scenes/README.md). */
  beats: number[];
  labels?: string[];
}

export interface EditPlan {
  version: 1;
  video: {
    src: string;
    width: 1080;
    height: 1920;
    fps: 30;
    durationInFrames: number;
    /** Hold this frame of the footage from the start until it is reached. Sound is not affected. */
    freezeUntil?: number;
  };
  theme: {
    base: string;
    accent: string;
    accent2: string;
  };
  /** Distance in px from each frame edge that captions must not enter. */
  safe: { top: number; bottom: number; left: number; right: number };
  /** Union of the face position over the video at scale 1. */
  faceBox: Box;
  /** Optional boxes in SOURCE pixels (camera scale 1) that settled captions should not cover, e.g. a shirt logo. */
  avoid?: Box[];
  phrases: PlanPhrase[];
  camera: CameraSegment[];
  impacts: Impact[];
  transitions: PlanTransition[];
  sfx: SfxCue[];
  mattes: MatteClip[];
  graphics?: PlanGraphic[];
  scenes?: PlanScene[];
  /** Drops running down the whole picture like water on glass, in front of everything except captions. */
  glassSweat?: { startFrame: number; endFrame: number }[];
}
