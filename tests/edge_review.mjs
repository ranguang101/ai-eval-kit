// Usage: node tests/edge_review.mjs <edge-pages directory> <evidence directory>
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { mkdir, mkdtemp, readFile, readdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { pathToFileURL } from "node:url";

const [pagesArgument, evidenceArgument] = process.argv.slice(2);
assert(pagesArgument && evidenceArgument, "Specify the page and evidence directories");
const pages = path.resolve(pagesArgument);
const evidenceRoot = path.resolve(evidenceArgument);
const manifest = JSON.parse(await readFile(path.join(pages, "manifest.json"), "utf8"));
await mkdir(evidenceRoot, { recursive: true });
const work = await mkdtemp(path.join(evidenceRoot, "edge-"));
const profile = path.join(work, "profile");
const downloads = path.join(work, "downloads");
await mkdir(downloads);
const edge = spawn(process.env.EDGE_PATH ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", [
    "--headless=new", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",
    "--disable-background-networking", "--disable-sync", "--disable-component-update",
    "--no-first-run", "--no-default-browser-check", `--user-data-dir=${profile}`, "about:blank",
], { windowsHide: true, stdio: "ignore" });
const result = { work, browser: null, pages: [], errors: [], externalRequests: [], replay: null };
let socket;
let spawnError;
edge.on("error", error => { spawnError = error; });

async function until(label, poll, timeout = 10000) {
    const deadline = Date.now() + timeout;
    while (Date.now() < deadline) {
        const value = await poll();
        if (value) return value;
        await delay(100);
    }
    throw new Error(`Timed out waiting for ${label}`);
}

try {
    const port = await until("Edge DevTools port", async () => {
        if (spawnError) throw spawnError;
        if (edge.exitCode !== null) throw new Error(`Edge exited with ${edge.exitCode}`);
        try {
            return (await readFile(path.join(profile, "DevToolsActivePort"), "utf8")).split(/\r?\n/)[0];
        } catch (error) {
            if (error.code !== "ENOENT") throw error;
            return null;
        }
    });
    assert.match(port, /^\d+$/);
    const endpoint = `http://127.0.0.1:${port}`;
    const version = await (await fetch(`${endpoint}/json/version`, { signal: AbortSignal.timeout(5000) })).json();
    assert.match(version.Browser, /Edg\//);
    result.browser = version.Browser;
    const targets = await (await fetch(`${endpoint}/json/list`, { signal: AbortSignal.timeout(5000) })).json();
    const target = new URL(targets.find(item => item.type === "page").webSocketDebuggerUrl);
    assert.equal(target.hostname, "127.0.0.1");
    socket = new WebSocket(target);
    await until("CDP connection", () => {
        if (socket.readyState === WebSocket.CLOSED) throw new Error("CDP socket closed");
        return socket.readyState === WebSocket.OPEN;
    });

    const pending = new Map();
    let nextId = 0;
    let currentPage = "about:blank";
    socket.addEventListener("message", event => {
        const message = JSON.parse(event.data);
        const callback = pending.get(message.id);
        if (callback) callback(message);
        if (message.method === "Runtime.exceptionThrown" ||
            (message.method === "Runtime.consoleAPICalled" && message.params.type === "error") ||
            (message.method === "Log.entryAdded" && message.params.entry.level === "error")) {
            result.errors.push({ page: currentPage, details: message.params });
        }
        if (message.method === "Network.requestWillBeSent" && /^https?:/i.test(message.params.request.url)) {
            result.externalRequests.push({ page: currentPage, url: message.params.request.url });
        }
    });
    function send(method, params = {}) {
        return new Promise((resolve, reject) => {
            const id = ++nextId;
            const timer = setTimeout(() => {
                pending.delete(id);
                reject(new Error(`CDP timeout: ${method}`));
            }, 10000);
            pending.set(id, message => {
                clearTimeout(timer);
                pending.delete(id);
                if (message.error) reject(new Error(`${method}: ${message.error.message}`));
                else resolve(message.result);
            });
            socket.send(JSON.stringify({ id, method, params }));
        });
    }
    async function evaluate(expression) {
        const response = await send("Runtime.evaluate", { expression, returnByValue: true });
        if (response.exceptionDetails) throw new Error(response.exceptionDetails.text);
        return response.result.value;
    }
    async function navigate(name) {
        currentPage = name;
        const url = pathToFileURL(path.join(pages, `${name}.html`)).href;
        const navigation = await send("Page.navigate", { url });
        assert(!navigation.errorText, navigation.errorText);
        await until(`page ${name}`, () => evaluate(
            `location.href === ${JSON.stringify(url)} && document.readyState === "complete"`
        ));
    }

    for (const domain of ["Page", "Runtime", "Network", "Log"]) await send(`${domain}.enable`);
    await send("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: downloads });
    const expectations = {
        pass: "PASS", fail: "FAIL", inconclusive: "INCONCLUSIVE",
        "no-applicable": "NO_APPLICABLE_CHECKS", "all-na": "NO_APPLICABLE_CHECKS",
        conflict: "PASS", injection: "PASS",
    };
    for (const width of [1440, 390]) {
        await send("Emulation.setDeviceMetricsOverride", {
            width, height: width === 390 ? 844 : 1000, deviceScaleFactor: 1, mobile: width === 390,
        });
        for (const [name, expected] of Object.entries(expectations)) {
            await navigate(name);
            const observed = await evaluate(`(() => {
                for (const panel of document.querySelectorAll('details')) panel.open = true;
                return {
                    windowWidth: window.innerWidth,
                    viewport: document.documentElement.clientWidth,
                    content: document.documentElement.scrollWidth,
                    badge: document.querySelector('.record .pill').textContent,
                    green: document.querySelectorAll('.pill.pass').length,
                    first: document.querySelector('#execution-differences li')?.dataset.kind,
                    imageCount: document.images.length,
                    injected: globalThis.injected === 1,
                };
            })()`);
            assert.equal(observed.windowWidth, width);
            assert.equal(observed.content, observed.viewport, `${name}: horizontal overflow at ${width}`);
            assert.equal(observed.badge, expected);
            assert.equal(observed.green > 0, expected === "PASS");
            if (name === "conflict") assert.equal(observed.first, "conflict");
            if (name === "injection") {
                assert.equal(observed.injected, false);
                assert.equal(observed.imageCount, 0);
            }
            const screenshot = path.join(work, `${name}-${width}.png`);
            const shot = await send("Page.captureScreenshot", { format: "png" });
            await writeFile(screenshot, Buffer.from(shot.data, "base64"));
            result.pages.push({ name, width, screenshot, ...observed });
        }
    }

    await navigate("pass");
    const button = await evaluate(`(() => {
        const form = document.querySelector("[data-review-form]");
        const verdict = form.querySelector("[data-verdict]");
        verdict.closest("details").open = true;
        verdict.value = "confirm";
        form.elements.namedItem("reason-" + verdict.dataset.verdict).value = "已核查原始证据";
        form.elements.reviewer.value = "Edge CDP";
        const button = form.querySelector("button");
        button.scrollIntoView({ block: "center" });
        const rect = button.getBoundingClientRect();
        return { x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 };
    })()`);
    for (const type of ["mousePressed", "mouseReleased"]) {
        await send("Input.dispatchMouseEvent", { ...button, type, button: "left", clickCount: 1 });
    }
    const downloaded = await until("downloaded draft", async () =>
        (await readdir(downloads)).find(name => /^review-draft-v2.*\.json$/.test(name))
    );
    const draft = path.join(downloads, downloaded);
    const rerun = path.join(work, "replay");
    const python = process.env.EVALKIT_PYTHON ?? path.resolve(".venv", "Scripts", "python.exe");
    const replay = spawnSync(python, [
        "-X", "utf8", "-m", "evalkit", "replay", "--draft", draft, "--run-dir", rerun, "--spec", manifest.spec,
    ], { encoding: "utf8", timeout: 120000, windowsHide: true });
    result.replay = { draft, rerun, exitCode: replay.status, stdout: replay.stdout, stderr: replay.stderr };
    assert.equal(replay.status, 0, replay.stderr ?? String(replay.error));
    const run = JSON.parse(await readFile(path.join(rerun, "run.json"), "utf8"));
    const origin = JSON.parse(JSON.parse(await readFile(draft, "utf8")).payload_json);
    assert.equal(run.parent_run_id, origin.run_id);
    assert.equal(run.actors.find(actor => actor.role === "driver").execution_mode, "replay");
    assert.equal(JSON.parse(replay.stdout).overall_status, "PASS");
    assert.deepEqual(result.errors, []);
    assert.deepEqual(result.externalRequests, []);
} finally {
    await writeFile(path.join(work, "edge-verification.json"), JSON.stringify(result, null, 2) + "\n", "utf8");
    socket?.close();
    edge.kill();
}
console.log(JSON.stringify({ work, browser: result.browser, pages: result.pages.length, replay: result.replay.exitCode }));
