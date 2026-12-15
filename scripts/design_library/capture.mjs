// Takes the design library's screenshots: opens each page in headless Chrome, runs the steps a person would
// take, and saves three things for every shot: a picture, the page's text (what a reader sees, as plain text), and
// the page taken apart for the design canvas (canvas_screen.js), as JSON.
//
// Who calls it: scripts/design_library/build.py, which writes the pages and a manifest. Run it by hand only
// to retake pictures from a manifest that is already written:
//   node scripts/design_library/capture.mjs <manifest.json> <output folder>
//
// Decisions a reader would otherwise reverse-engineer:
// - No dependency. Chrome is driven over its DevTools protocol with the WebSocket Node ships with.
// - Each shot starts from a fresh load of its page, so no shot depends on another.
// - A step is {"eval": "<JavaScript run in the page>"} or {"wait": <milliseconds>} or {"click": "<selector>"}
//   or {"scroll": "<selector>"} (bring that element into view). The page's own script is what runs, so a
//   picture shows what a person would see.
// - The manifest's "prelude" is JavaScript run in the page after each load, before the steps: build.py keeps
//   its small helpers there (fill a field, choose an option).
// - Nothing moves while pictures are taken: a small arrow caught partway through turning made the same page give a
//   different picture each time.

import { spawn } from "node:child_process";
import { readFileSync, writeFileSync, mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const CHROME = process.env.GOODALL_CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const [manifestPath, outputFolder] = process.argv.slice(2);
const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
const canvasScreenProgram = readFileSync(new URL("canvas_screen.js", import.meta.url), "utf8");
const HOLD_STILL = `(() => {
  const style = document.createElement("style");
  style.dataset.capture = "";
  style.textContent = "*, *::before, *::after { transition: none !important; animation: none !important; }";
  document.head.append(style);
})()`;
mkdirSync(outputFolder, { recursive: true });

const profile = mkdtempSync(join(tmpdir(), "goodall-design-library-"));
const port = 9300 + Math.floor(Math.random() * 500);
const chrome = spawn(CHROME, [
  "--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  "--no-first-run", "--no-default-browser-check", "--hide-scrollbars", "--force-color-profile=srgb",
  "--allow-file-access-from-files", "about:blank",
], { stdio: "ignore" });

function sleep(milliseconds) { return new Promise((resolve) => setTimeout(resolve, milliseconds)); }

async function pageSocketAddress() {
  for (let attempt = 0; attempt < 100; attempt++) {
    try {
      const listing = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
      const page = listing.find((entry) => entry.type === "page");
      if (page) return page.webSocketDebuggerUrl;
    } catch (error) { /* Chrome is not listening yet */ }
    await sleep(100);
  }
  throw new Error("Chrome did not start. Set GOODALL_CHROME to a Chrome or Chromium program.");
}

const socket = new WebSocket(await pageSocketAddress());
await new Promise((resolve) => socket.addEventListener("open", resolve));
let nextId = 0;
const waiting = new Map();
socket.addEventListener("message", (message) => {
  const reply = JSON.parse(message.data);
  if (reply.id !== undefined && waiting.has(reply.id)) { waiting.get(reply.id)(reply); waiting.delete(reply.id); }
});
function send(method, params = {}) {
  const id = ++nextId;
  socket.send(JSON.stringify({ id, method, params }));
  return new Promise((resolve) => waiting.set(id, resolve));
}
async function evaluate(expression) {
  const reply = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
  if (reply.result && reply.result.exceptionDetails) {
    throw new Error("In the page: " + JSON.stringify(reply.result.exceptionDetails.exception || reply.result.exceptionDetails));
  }
  return reply.result.result.value;
}

await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: manifest.width || 1000, height: manifest.height || 760, deviceScaleFactor: 1, mobile: false });
await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });

let failures = 0;
for (const shot of manifest.shots) {
  try {
    await send("Page.navigate", { url: "file://" + shot.file });
    await sleep(400);
    await evaluate(HOLD_STILL);
    if (manifest.prelude) await evaluate(manifest.prelude);
    for (const step of shot.steps || []) {
      if (step.eval) await evaluate(step.eval);
      else if (step.click) await evaluate(`document.querySelector(${JSON.stringify(step.click)}).click()`);
      else if (step.scroll) await evaluate(`document.querySelector(${JSON.stringify(step.scroll)}).scrollIntoView({block: "start"})`);
      await sleep(step.wait || 150);
    }
    const size = await evaluate("({width: Math.ceil(document.documentElement.scrollWidth), height: Math.ceil(document.documentElement.scrollHeight)})");
    const height = Math.min(size.height, shot.max_height || 4000);
    const picture = await send("Page.captureScreenshot", {
      format: "png", captureBeyondViewport: true,
      clip: { x: 0, y: 0, width: manifest.width || 1000, height, scale: 1 },
    });
    writeFileSync(join(outputFolder, shot.name + ".png"), Buffer.from(picture.result.data, "base64"));
    // Words goodall fills in from a list are named in copy.md, {agent apps: ...}, and put back for the canvas.
    const text = await evaluate(`(() => {
      const filledIn = Array.from(document.querySelectorAll("[data-filled-in]"));
      const before = filledIn.map((element) => element.textContent);
      filledIn.forEach((element) => {
        element.textContent = "{" + element.dataset.filledIn + ": " + element.textContent + "}";
      });
      const words = document.body.innerText;
      filledIn.forEach((element, index) => { element.textContent = before[index]; });
      return words;
    })()`);
    writeFileSync(join(outputFolder, shot.name + ".txt"), text.trim() + "\n");
    await evaluate(`window.canvasScreenWidth = ${shot.canvas_width}`);
    const screen = await evaluate(canvasScreenProgram);
    writeFileSync(join(outputFolder, shot.name + ".json"), JSON.stringify(screen));
    console.log("took", shot.name);
  } catch (error) {
    failures += 1;
    console.error("FAILED", shot.name, String(error));
  }
}
socket.close();
const closed = new Promise((resolve) => chrome.on("exit", resolve));
chrome.kill();
await closed;
rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
process.exit(failures ? 1 : 0);
