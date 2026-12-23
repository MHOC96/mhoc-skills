import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import path from "node:path";

const outDir = path.resolve("..", "work", "cutaway_proof");
mkdirSync(outDir, { recursive: true });

const jobs = [
  { id: "ProofTeacherClean", file: "01_teacher_clean.jpg", frame: 2 },
  { id: "ProofHookCutaway", file: "02_cutaway_hook.jpg", frame: 0 },
  { id: "ProofSpeedCutaway", file: "03_cutaway_speed.jpg", frame: 0 },
  { id: "ProofThirtyCutaway", file: "04_cutaway_30.jpg", frame: 0 },
];

console.log("[cutaway_proof] Bundling src/cutawayProofIndex.ts...");
const serveUrl = await bundle({
  entryPoint: path.resolve("src", "cutawayProofIndex.ts"),
  publicDir: path.resolve("public"),
});

for (const job of jobs) {
  const composition = await selectComposition({ serveUrl, id: job.id });
  const output = path.join(outDir, job.file);
  await renderStill({
    composition,
    serveUrl,
    output,
    frame: job.frame,
    imageFormat: "jpeg",
    jpegQuality: 94,
  });
  console.log(`[cutaway_proof] Saved ${job.file}`);
}

const pyScript = `
from PIL import Image
import os

out_dir = r"${outDir}"
files = ["01_teacher_clean.jpg", "02_cutaway_hook.jpg", "03_cutaway_speed.jpg", "04_cutaway_30.jpg"]
imgs = [Image.open(os.path.join(out_dir, f)).convert("RGB") for f in files]

tw, th = 540, 960
gap = 18
pad = 24
sheet_w = pad * 2 + tw * 4 + gap * 3
sheet_h = pad * 2 + th
sheet = Image.new("RGB", (sheet_w, sheet_h), (18, 20, 26))

for i, im in enumerate(imgs):
    resized = im.resize((tw, th), Image.Resampling.LANCZOS)
    sheet.paste(resized, (pad + i * (tw + gap), pad))

sheet_path = os.path.join(out_dir, "proof_sheet.jpg")
sheet.save(sheet_path, "JPEG", quality=93)
print(f"[cutaway_proof] Saved {sheet_path} ({sheet_w}x{sheet_h})")
`;

try {
  execFileSync("python", ["-c", pyScript], { stdio: "inherit" });
} catch {
  // Fallback to ffmpeg hstack if Python Pillow is unavailable
  const inputs = jobs.flatMap((j) => ["-i", path.join(outDir, j.file)]);
  const sheetPath = path.join(outDir, "proof_sheet.jpg");
  execFileSync(
    "ffmpeg",
    [
      "-y",
      ...inputs,
      "-filter_complex",
      "[0:v]scale=540:960[v0];[1:v]scale=540:960[v1];[2:v]scale=540:960[v2];[3:v]scale=540:960[v3];[v0][v1][v2][v3]hstack=inputs=4[out]",
      "-map",
      "[out]",
      "-q:v",
      "2",
      sheetPath,
    ],
    { stdio: "inherit" },
  );
  console.log(`[cutaway_proof] Saved ${sheetPath} via ffmpeg`);
}

console.log("[cutaway_proof] Done!");
