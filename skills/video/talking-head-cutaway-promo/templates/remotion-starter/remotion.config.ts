import { Config } from "@remotion/cli/config";

// One tab keeps a small laptop usable. Raise it with --concurrency on a bigger machine.
Config.setConcurrency(1);
// Draws with the graphics chip. Blur-heavy transitions render about 3-5 times faster.
Config.setChromiumOpenGlRenderer("angle");
Config.setVideoImageFormat("jpeg");
Config.setJpegQuality(92);
Config.setCodec("h264");
Config.setCrf(17);
Config.setPixelFormat("yuv420p");
Config.setColorSpace("bt709");
Config.setOverwriteOutput(true);
