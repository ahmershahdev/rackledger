import { test } from "node:test";
import assert from "node:assert/strict";
import proxy from "./proxy.mjs";

test("preserves paths, query strings, and origin response headers", async () => {
    const originalFetch = globalThis.fetch;
    globalThis.fetch = async (request, options) => {
        assert.equal(request.url, "https://rackledger-demo.vercel.app/deployments?id=1");
        assert.equal(options.redirect, "manual");
        assert.equal(request.headers.get("x-forwarded-host"), null);
        return new Response(null, {
            status: 302,
            headers: {location: "/login", "cache-control": "no-store"},
        });
    };
    try {
        const result = await proxy.fetch(
            new Request("https://rackledger.ahmershah.dev/deployments?id=1", {
                headers: {"x-forwarded-host": "untrusted.example"},
            }),
            {UPSTREAM_ORIGIN: "https://rackledger-demo.vercel.app"},
        );
        assert.equal(result.headers.get("location"), "https://rackledger.ahmershah.dev/login");
        assert.equal(result.headers.get("cache-control"), "no-store");
    } finally {
        globalThis.fetch = originalFetch;
    }
});

test("rejects an absent or unsupported origin", async () => {
    assert.equal((await proxy.fetch(new Request("https://rackledger.ahmershah.dev"), {})).status, 503);
    assert.equal((await proxy.fetch(new Request("https://rackledger.ahmershah.dev"), {
        UPSTREAM_ORIGIN: "http://untrusted.example",
    })).status, 503);
});

test("indexes only anonymous public HTML pages on the canonical host", async () => {
    const originalFetch = globalThis.fetch;
    globalThis.fetch = async () => new Response("<html></html>", {
        headers: {"content-type": "text/html", "x-robots-tag": "noindex"},
    });
    const env = {UPSTREAM_ORIGIN: "https://rackledger-demo.vercel.app"};
    try {
        const publicPage = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/"), env);
        assert.equal(publicPage.headers.get("x-robots-tag"), "index, follow");
        const privatePage = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/", {
            headers: {cookie: "session=fixture"},
        }), env);
        assert.equal(privatePage.headers.get("x-robots-tag"), "noindex");
        const deployment = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/deployments/fixture"), env);
        assert.equal(deployment.headers.get("x-robots-tag"), "noindex");
    } finally {
        globalThis.fetch = originalFetch;
    }
});
