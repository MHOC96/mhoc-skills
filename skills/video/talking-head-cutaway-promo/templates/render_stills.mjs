import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import path from "node:path";

/**
 * Generic keyframe QA still renderer + automatic contact-sheet stitcher.
 * Run from your `remotion/` directory:
 *   node render_stills.mjs                # renders all frames + stitched sheets
 *   node render_stills.mjs 01_open 03_cta # renders only named frames + stitched sheets
 *
 * Customize `COMPOSITION_ID`, `OUT_DIR`, and `FRAMES` for your project timeline.
 */
const COMPOSITION_ID = process.env.COMPOSITION_ID ?? "MainPromo";
const ENTRY_POINT = path.resolve("src", "index.ts");
const PUBLIC_DIR = path.resolve("public");
const OUT_DIR = path.resolve("..", "work", "stills");
const SHEET_COLS = 4;
const SHEET_ROWS = 2;

const FRAMES = [
  ["01_open", 15],
  ["02_c01_mid", 48],
  ["03_c01_settled", 68],
  ["04_speaker_clean", 180],
  ["05_proof_mid", 420],
  ["06_phone_mid", 600],
  ["07_phone_end", 690],
  ["08_outro", 840],
];

mkdirSync(OUT_DIR, { recursive: true });

const filter = new Set(process.argv.slice(2));
const selected = filter.size > 0 ? FRAMES.filter(([name]) => filter.has(name)) : FRAMES;

console.log(`[stills] Bundling ${ENTRY_POINT}...`);
const serveUrl = await bundle({
  entryPoint: ENTRY_POINT,
  publicDir: PUBLIC_DIR,
});

const composition = await selectComposition({ serveUrl, id: COMPOSITION_ID });
console.log(
  `[stills] ${composition.id}: ${composition.width}x${composition.height} @ ${composition.fps}fps, ${composition.durationInFrames} frames`,
);

for (const [name, frame] of selected) {
  const output = path.join(OUT_DIR, `${name}.jpg`);
  await renderStill({
    composition,
    serveUrl,
    output,
    frame,
    imageFormat: "jpeg",
    jpegQuality: 90,
  });
  console.log(`[stills] Saved ${name}.jpg (frame ${frame})`);
}

// Stitch rendered frames into compact contact sheets (Pillow primary, skip cleanly if missing).
const perSheet = SHEET_COLS * SHEET_ROWS;
const allNames = FRAMES.map(([name]) => name);
const pyScript = `
import math, os
from PIL import Image, ImageDraw

out_dir = r"${OUT_DIR}"
names = ${JSON.stringify(allNames)}
files = [os.path.join(out_dir, f"{n}.jpg") for n in names if os.path.exists(os.path.join(out_dir, f"{n}.jpg"))]
cols, rows = ${SHEET_COLS}, ${SHEET_ROWS}
per_sheet = cols * rows
tw, th, gap, pad, label_h = 440, 782, 18, 24, 34

for s_idx in range(math.ceil(len(files) / per_sheet)):
    chunk = files[s_idx * per_sheet : (s_idx + 1) * per_sheet]
    use_rows = math.ceil(len(chunk) / cols)
    sw = pad * 2 + cols * tw + (cols - 1) * gap
    sh = pad * 2 + use_rows * (th + label_h) + (use_rows - 1) * gap
    sheet = Image.new("RGB", (sw, sh), (18, 20, 26))
    draw = ImageDraw.Draw(sheet)
    for i, fp in enumerate(chunk):
        r, c = divmod(i, cols)
        x = pad + c * (tw + gap)
        y = pad + r * (th + label_h + gap)
        im = Image.open(fp).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        sheet.paste(im, (x, y))
        draw.rectangle([x, y + th, x + tw, y + th + label_h], fill=(30, 34, 44))
        draw.text((x + 10, y + th + 10), os.path.basename(fp), fill=(235, 240, 248))
    dest = os.path.join(out_dir, f"sheet_{s_idx + 1}.jpg")
    sheet.save(dest, "JPEG", quality=92)
    print(f"[stills] Stitched {dest} ({sw}x{sh})")
`;

try {
  execFileSync("python", ["-c", pyScript], { stdio: "inherit" });
} catch {
  console.warn("[stills] Skipping automatic sheet stitch (Python Pillow unavailable).");
}

console.log("[stills] Done!");
