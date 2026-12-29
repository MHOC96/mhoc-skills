import React, { useMemo } from "react";
import { Audio } from "@remotion/media";
import { Sequence, staticFile, useCurrentFrame } from "remotion";
import type { EditPlan } from "../types";
import { cueVolume, resolveCues, speechFrames, type ResolvedCue } from "./mix";

const Effect: React.FC<{
  cue: ResolvedCue;
  all: ResolvedCue[];
  speech: Set<number>;
}> = ({ cue, all, speech }) => {
  // Inside the Sequence frame 0 is cue.from.
  const frame = useCurrentFrame() + cue.from;
  return (
    <Audio src={staticFile(cue.file)} volume={cueVolume(cue, all, speech, frame)} />
  );
};

/** Plays the voice untouched and plan.sfx beneath it. See mix.ts for the rules. */
export const SoundLayer: React.FC<{ plan: EditPlan; voiceSrc: string }> = ({
  plan,
  voiceSrc,
}) => {
  const cues = useMemo(() => resolveCues(plan.sfx), [plan]);
  const speech = useMemo(() => speechFrames(plan), [plan]);
  return (
    <>
      <Audio src={staticFile(voiceSrc)} />
      {cues.map((cue) => (
        <Sequence
          key={cue.key}
          from={cue.from}
          durationInFrames={cue.durationInFrames}
          layout="none"
          name={`sfx ${cue.file}`}
        >
          <Effect cue={cue} all={cues} speech={speech} />
        </Sequence>
      ))}
    </>
  );
};
