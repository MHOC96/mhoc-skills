import { bundle } from "@remotion/bundler";
import { getCompositions, renderStill } from "@remotion/renderer";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync } from "node:fs";
import path from "node:path";

/**
 * Render one still per proof composition and stitch them into proof_sheet.jpg.
 * Run from your `remotion/` directory:
 *   node render_cutaway_proof.mjs                      # every composition whose id starts with "Proof"
 *   node render_cutaway_proof.mjs ProofHook ProofCta:24  # only these, optionally at a given frame
 *
 * The frame is, in order: the `:frame` argument, the composition's `proofFrame` default prop,
 * or a settled frame at 60% of its duration (frame 0 for a <Still>).
 *
 * Environment: PROOF_ENTRY (default src/cutawayProofIndex.ts), PROOF_PREFIX (default Proof),
 * PROOF_OUT (default ../work/cutaway_proof), PROOF_COLS (default 4).
 */
const ENTRY = path.resolve(process.env.PROOF_ENTRY ?? path.join("src", "cutawayProofIndex.ts"));
const PREFIX = process.env.PROOF_PREFIX ?? "Proof";
const OUT_DIR = path.resolve(process.env.PROOF_OUT ?? path.join("..", "work", "cutaway_proof"));
const COLS = Math.max(1, Number(process.env.PROOF_COLS ?? 4));
const TILE = { w: 540, h: 960, gap: 18, pad: 24 };

if (!existsSync(ENTRY)) {
  console.error(`[cutaway_proof] Entry not found: ${ENTRY}. Create it or set PROOF_ENTRY.`);
  process.exit(1);
}
mkdirSync(OUT_DIR, { recursive: true });

console.log(`[cutaway_proof] Bundling ${path.relative(process.cwd(), ENTRY)}...`);
const serveUrl = await bundle({ entryPoint: ENTRY, publicDir: path.resolve("public") });
const all = await getCompositions(serveUrl);
const available = `Available: ${all.map((c) => c.id).join(", ") || "none"}`;

const wanted = process.argv.slice(2).map((arg) => {
  const [, id, frame] = /^(.*?)(?::(\d+))?$/.exec(arg);
  return { id, frame: frame === undefined ? undefined : Number(frame) };
});
const jobs = (wanted.length > 0 ? wanted : all.filter((c) => c.id.startsWith(PREFIX)).map((c) => ({ id: c.id }))).map(
  ({ id, frame }) => {
    const composition = all.find((c) => c.id === id);
    if (!composition) {
      console.error(`[cutaway_proof] No composition "${id}". ${available}`);
      process.exit(1);
    }
    const last = composition.durationInFrames - 1;
    const chosen = frame ?? composition.props?.proofFrame ?? Math.floor(composition.durationInFrames * 0.6);
    return { composition, frame: Math.min(last, Math.max(0, chosen)) };
  },
);
if (jobs.length === 0) {
  console.error(`[cutaway_proof] No composition id starts with "${PREFIX}". ${available}`);
  process.exit(1);
}

const files = [];
for (const [i, { composition, frame }] of jobs.entries()) {
  const output = path.join(OUT_DIR, `${String(i + 1).padStart(2, "0")}_${composition.id}.jpg`);
  await renderStill({ composition, serveUrl, output, frame, inputProps: composition.props, imageFormat: "jpeg", jpegQuality: 94 });
  files.push(output);
  console.log(`[cutaway_proof] Saved ${path.basename(output)} (frame ${frame})`);
}

const sheetPath = path.join(OUT_DIR, "proof_sheet.jpg");
const pyScript = `
import sys
from PIL import Image
cols, tw, th, gap, pad = map(int, sys.argv[1:6])
sheet_path, files = sys.argv[6], sys.argv[7:]
cols = min(cols, len(files))
rows = (len(files) + cols - 1) // cols
sheet = Image.new("RGB", (pad * 2 + cols * tw + (cols - 1) * gap, pad * 2 + rows * th + (rows - 1) * gap), (18, 20, 26))
for i, f in enumerate(files):
    im = Image.open(f).convert("RGB")
    im.thumbnail((tw, th), Image.Resampling.LANCZOS)
    r, c = divmod(i, cols)
    sheet.paste(im, (pad + c * (tw + gap) + (tw - im.width) // 2, pad + r * (th + gap) + (th - im.height) // 2))
sheet.save(sheet_path, "JPEG", quality=93)
`;

const stitchWithPillow = () => {
  for (const python of [process.env.PYTHON, "python", "python3"].filter(Boolean)) {
    try {
      const { w, h, gap, pad } = TILE;
      execFileSync(python, ["-c", pyScript, ...[COLS, w, h, gap, pad].map(String), sheetPath, ...files], { stdio: "ignore" });
      return true;
    } catch {
      // Try the next interpreter, then FFmpeg.
    }
  }
  return false;
};

const stitchWithFfmpeg = () => {
  const { w, h, gap } = TILE;
  const fit = files.map(
    (_, i) => `[${i}:v]scale=${w}:${h}:force_original_aspect_ratio=decrease,pad=${w}:${h}:(ow-iw)/2:(oh-ih)/2,setsar=1[v${i}]`,
  );
  const labels = files.map((_, i) => `[v${i}]`).join("");
  const layout = files.map((_, i) => `${(i % COLS) * (w + gap)}_${Math.floor(i / COLS) * (h + gap)}`).join("|");
  const stack = files.length === 1 ? `${labels}null[out]` : `${labels}xstack=inputs=${files.length}:layout=${layout}:fill=0x12141a[out]`;
  execFileSync(
    "ffmpeg",
    ["-y", "-loglevel", "error", ...files.flatMap((f) => ["-i", f]), "-filter_complex", [...fit, stack].join(";"), "-map", "[out]", "-frames:v", "1", "-q:v", "2", sheetPath],
    { stdio: "inherit" },
  );
};

if (!stitchWithPillow()) {
  stitchWithFfmpeg();
}
console.log(`[cutaway_proof] Saved ${sheetPath}`);
