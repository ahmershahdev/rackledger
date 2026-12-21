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
    for (const origin of ["https://untrusted.example", "https://user@demo.vercel.app",
        "https://user:pass@demo.vercel.app", "https://demo.vercel.app/path",
        "https://demo.vercel.app/?q=1", "https://demo.vercel.app/#fragment"]) {
        assert.equal((await proxy.fetch(new Request("https://rackledger.ahmershah.dev"), {
            UPSTREAM_ORIGIN: origin,
        })).status, 503);
    }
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
        assert.equal(privatePage.headers.get("x-robots-tag"), "noindex, nofollow");
        const deployment = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/deployments/fixture"), env);
        assert.equal(deployment.headers.get("x-robots-tag"), "noindex, nofollow");
        const filtered = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/?state=failed"), env);
        assert.equal(filtered.headers.get("x-robots-tag"), "noindex, nofollow");
        for (const headers of [{authorization: "Bearer fixture"}, {"x-auth-token": "fixture"}]) {
            const response = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/", {headers}), env);
            assert.equal(response.headers.get("x-robots-tag"), "noindex, nofollow");
        }
        const head = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/about", {method: "HEAD"}), env);
        assert.equal(head.headers.get("x-robots-tag"), "index, follow");
        const post = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/", {method: "POST"}), env);
        assert.equal(post.headers.get("x-robots-tag"), "noindex, nofollow");
    } finally {
        globalThis.fetch = originalFetch;
    }
});

test("handles an unavailable origin and leaves external redirects intact", async () => {
    const originalFetch = globalThis.fetch;
    const env = {UPSTREAM_ORIGIN: "https://rackledger-demo.vercel.app"};
    try {
        globalThis.fetch = async () => { throw new Error("fixture"); };
        const failed = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/"), env);
        assert.equal(failed.status, 503);
        assert.equal(failed.headers.get("cache-control"), "no-store");
        globalThis.fetch = async () => new Response(null, {status: 302, headers: {
            location: "https://example.org/",
        }});
        const redirect = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/"), env);
        assert.equal(redirect.headers.get("location"), "https://example.org/");
    } finally {
        globalThis.fetch = originalFetch;
    }
});

test("requests identity encoding from the origin for pages with credentials or CSRF tokens", async () => {
    const originalFetch = globalThis.fetch;
    const env = {UPSTREAM_ORIGIN: "https://rackledger-demo.vercel.app"};
    let encoding;
    globalThis.fetch = async request => {
        encoding = request.headers.get("accept-encoding");
        return new Response("fixture");
    };
    try {
        for (const [path, headers, method] of [
            ["/login", {}, "GET"],
            ["/", {cookie: "session=fixture"}, "GET"],
            ["/about", {authorization: "Bearer fixture"}, "GET"],
            ["/v1/servers", {"x-auth-token": "fixture"}, "GET"],
            ["/logout", {}, "POST"],
            ["/deployments/fixture", {}, "GET"],
        ]) {
            await proxy.fetch(new Request("https://rackledger.ahmershah.dev" + path, {
                method, headers: {"accept-encoding": "br, gzip", ...headers},
            }), env);
            assert.equal(encoding, "identity");
        }
        for (const path of ["/", "/about", "/?state=failed", "/static/app.css", "/llms.txt", "/offline"]) {
            await proxy.fetch(new Request("https://rackledger.ahmershah.dev" + path, {
                headers: {"accept-encoding": "br, gzip"},
            }), env);
            assert.equal(encoding, "br, gzip");
        }
    } finally {
        globalThis.fetch = originalFetch;
    }
});

test("does not cache stale or unversioned static assets at the edge", async () => {
    const originalFetch = globalThis.fetch;
    const env = {UPSTREAM_ORIGIN: "https://rackledger-demo.vercel.app"};
    try {
        for (const [cache, status, expected] of [
            ["public, max-age=0, must-revalidate", 200, "no-store"],
            ["public, max-age=31536000, immutable", 200, "public, max-age=31536000, immutable"],
            ["public, max-age=0, must-revalidate", 304, "no-store"],
            ["no-store, no-transform", 404, "no-store, no-transform"],
        ]) {
            globalThis.fetch = async () => new Response(null, {
                status, headers: {"cache-control": cache},
            });
            const result = await proxy.fetch(new Request("https://rackledger.ahmershah.dev/static/app.css"), env);
            assert.equal(result.headers.get("cache-control"), expected);
        }
    } finally {
        globalThis.fetch = originalFetch;
    }
});
