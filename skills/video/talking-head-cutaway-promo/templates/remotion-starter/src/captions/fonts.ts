/**
 * Caption fonts. Anton: tall, condensed and heavy, so long Singlish words stay
 * large. Gemunu Libre ExtraBold is its Sinhala partner: also condensed, square
 * and heavy, with letters that stay open at phone size.
 * Both are SIL Open Font License 1.1, served by Google Fonts.
 */
import { useEffect, useState } from "react";
import { cancelRender, continueRender, delayRender } from "remotion";
import { loadFont as loadAnton } from "@remotion/google-fonts/Anton";
import { loadFont as loadSinhala } from "@remotion/google-fonts/GemunuLibre";

const anton = loadAnton("normal", { weights: ["400"], subsets: ["latin", "latin-ext"] });
const sinhala = loadSinhala("normal", { weights: ["800"], subsets: ["sinhala", "latin"] });

export interface CaptionFont {
  /** Single family name: used for measuring. */
  family: string;
  weight: number;
  /**
   * Font size relative to the caption size. Chosen so that both scripts look
   * equally tall and equally heavy at the same caption size.
   */
  scale: number;
}

export const LATIN_FONT: CaptionFont = { family: anton.fontFamily, weight: 400, scale: 1 };
export const SINHALA_FONT: CaptionFont = { family: sinhala.fontFamily, weight: 800, scale: 1.25 };

let ready = false;
let pending: Promise<void> | null = null;

/** Resolves once both fonts can be measured. Safe to call many times. */
export const waitForCaptionFonts = (): Promise<void> => {
  pending ??= Promise.all([
    anton.waitUntilDone(),
    sinhala.waitUntilDone(),
    document.fonts.load(`400 100px "${anton.fontFamily}"`, "AW1"),
    document.fonts.load(`800 100px "${sinhala.fontFamily}"`, "\u0d9a\u0dca"),
  ]).then(() => {
    ready = true;
  });
  return pending;
};

/** True when text can be measured. Holds the render until then. */
export const useCaptionFonts = (): boolean => {
  const [isReady, setReady] = useState(ready);
  const [handle] = useState(() => (ready ? null : delayRender("Loading caption fonts")));
  useEffect(() => {
    if (handle === null) return;
    waitForCaptionFonts()
      .then(() => {
        setReady(true);
        continueRender(handle);
      })
      .catch((err) => cancelRender(err));
  }, [handle]);
  return isReady;
};
