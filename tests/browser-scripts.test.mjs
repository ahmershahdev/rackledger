import assert from "node:assert/strict";
import {mkdir, readFile, writeFile} from "node:fs/promises";
import {test} from "node:test";

const origin = "https://fixture.example";

async function executeScript(t, source, filename, globals) {
    const directory = new URL("../audit-results/js/", import.meta.url);
    await mkdir(directory, {recursive: true});
    const file = new URL(filename, directory);
    await writeFile(file, source);
    const descriptors = Object.fromEntries(Object.keys(globals).map(key =>
        [key, Object.getOwnPropertyDescriptor(globalThis, key)]));
    for (const [key, value] of Object.entries(globals)) {
        Object.defineProperty(globalThis, key, {value, configurable: true, writable: true});
    }
    t.after(() => {
        for (const [key, descriptor] of Object.entries(descriptors)) {
            if (descriptor) Object.defineProperty(globalThis, key, descriptor);
            else delete globalThis[key];
        }
    });
    await import(file.href);
}

test("offline worker caches only public fallback and stylesheet, then removes stale owned caches", async t => {
    const template = await readFile(new URL("../rackledger/templates/service-worker.js", import.meta.url), "utf8");
    const script = template.replace("{{ revision }}", "current")
        .replace("{{ asset('app.css')|tojson }}", '"/static/app.css?v=current"');
    const listeners = {};
    const deleted = [];
    const cached = new Map();
    let claimed = false;
    let skipped = false;
    let networkAvailable = true;
    const cache = {
        async addAll(requests) {
            for (const request of requests) {
                assert.equal(request.credentials, "omit");
                const url = new URL(request.url);
                cached.set(url.pathname + url.search, new Response(url.pathname));
            }
        },
        async match(path) { return cached.get(path); },
    };
    await executeScript(t, script, "service-worker.mjs", {
        self: {
            location: {origin},
            addEventListener(name, callback) { listeners[name] = callback; },
            async skipWaiting() { skipped = true; },
            clients: {async claim() { claimed = true; }},
        },
        Request: class extends Request {
            constructor(path, options) { super(new URL(path, origin), options); }
        },
        Response, URL,
        caches: {
            async open(name) { assert.equal(name, "rackledger-offline-current"); return cache; },
            async keys() { return ["rackledger-offline-old", "rackledger-offline-current", "other-app"]; },
            async delete(name) { deleted.push(name); },
        },
        async fetch() {
            if (!networkAvailable) throw new Error("Offline");
            return new Response("Network");
        },
    });
    const lifecycle = async name => {
        let pending;
        listeners[name]({waitUntil(promise) { pending = promise; }});
        await pending;
    };
    const request = async (path, mode = "navigate", method = "GET") => {
        let pending;
        listeners.fetch({
            request: {url: new URL(path, origin).href, method, mode},
            respondWith(promise) { pending = promise; },
        });
        return pending ? await pending : undefined;
    };
    await lifecycle("install");
    assert.equal(skipped, true);
    assert.deepEqual([...cached.keys()], ["/offline", "/static/app.css?v=current"]);
    await lifecycle("activate");
    assert.equal(claimed, true);
    assert.deepEqual(deleted, ["rackledger-offline-old"]);
    assert.equal(await (await request("/")).text(), "Network");
    assert.equal(await request("/v1/servers"), undefined);
    assert.equal(await request("/login", "navigate", "POST"), undefined);
    assert.equal(await request("https://other.example/"), undefined);
    assert.equal(await request("/static/mark.svg", "cors"), undefined);
    assert.equal(await (await request("/static/app.css?v=current", "cors")).text(), "/static/app.css");
    networkAvailable = false;
    assert.equal(await (await request("/deployment/private")).text(), "/offline");
    cached.delete("/offline");
    assert.equal((await request("/about")).type, "error");
    cached.delete("/static/app.css?v=current");
    networkAvailable = true;
    assert.equal(await (await request("/static/app.css?v=current", "cors")).text(), "Network");
});

test("browser network status updates and offline retry returns to the requested route", async t => {
    const base = await readFile(new URL("../rackledger/templates/base.html", import.meta.url), "utf8");
    const offline = await readFile(new URL("../rackledger/templates/offline.html", import.meta.url), "utf8");
    const source = template => [...template.matchAll(/<script nonce="{{ nonce }}">([\s\S]*?)<\/script>/g)][0][1];
    const listeners = {};
    const status = {hidden: true};
    const navigator = {onLine: true};
    let registered = false;
    await executeScript(t, source(base), "base-network.mjs", {
        navigator, document: {
            addEventListener(name, callback) { listeners[name] = callback; },
            getElementById() { return status; },
        },
        addEventListener(name, callback) { listeners[name] = callback; },
    });
    listeners.DOMContentLoaded();
    navigator.serviceWorker = {async register(path) { assert.equal(path, "/service-worker.js"); registered = true; }};
    listeners.DOMContentLoaded();
    assert.equal(registered, true);
    navigator.serviceWorker.register = async () => { throw new Error("fixture"); };
    listeners.DOMContentLoaded();
    await new Promise(resolve => setImmediate(resolve));
    navigator.onLine = false;
    listeners.offline();
    assert.equal(status.hidden, false);
    navigator.onLine = true;
    listeners.online();
    assert.equal(status.hidden, true);
    const elements = {
        "offline-title": {}, "offline-message": {},
        retry: {addEventListener(name, callback) { listeners[name] = callback; }},
    };
    let reloaded = false;
    let assigned;
    let fetchMode = "ok";
    let scheduled;
    const location = {
        pathname: "/offline", reload() { reloaded = true; }, assign(path) { assigned = path; },
    };
    await executeScript(t, source(offline), "offline-network.mjs", {
        navigator, location, document: {getElementById(id) { return elements[id]; }},
        addEventListener(name, callback) { listeners[name] = callback; },
        async fetch() {
            if (fetchMode === "error") throw new Error("Unavailable");
            if (fetchMode === "disconnected") navigator.onLine = false;
            return {ok: fetchMode !== "unavailable"};
        },
        setTimeout(callback) { scheduled = callback; return 1; },
        clearTimeout() { scheduled = undefined; },
    });
    assert.equal(elements["offline-title"].textContent, "Connection restored");
    listeners.click();
    assert.equal(assigned, "/");
    navigator.onLine = false;
    listeners.offline();
    assert.equal(elements["offline-title"].textContent, "You're offline.");
    navigator.onLine = true;
    listeners.online();
    assert.equal(reloaded, false);
    location.pathname = "/about";
    fetchMode = "unavailable";
    listeners.online();
    listeners.online();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(typeof scheduled, "function");
    fetchMode = "error";
    await scheduled();
    assert.equal(typeof scheduled, "function");
    fetchMode = "disconnected";
    await scheduled();
    assert.equal(navigator.onLine, false);
    navigator.onLine = true;
    fetchMode = "ok";
    listeners.online();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(reloaded, true);
});
