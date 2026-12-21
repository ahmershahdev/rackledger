function unavailable() {
    return new Response("Service unavailable", {
        status: 503,
        headers: {"cache-control": "no-store", "x-robots-tag": "noindex, nofollow"},
    });
}

export default {
    async fetch(request, env) {
        let origin;
        try {
            origin = new URL(env.UPSTREAM_ORIGIN);
            if (origin.protocol !== "https:" || !origin.hostname.endsWith(".vercel.app") ||
                origin.username || origin.password || origin.pathname !== "/" ||
                origin.search || origin.hash) {
                throw new Error("Invalid upstream origin");
            }
        } catch {
            return unavailable();
        }
        const incoming = new URL(request.url);
        const target = new URL(origin);
        target.pathname = incoming.pathname;
        target.search = incoming.search;
        const headers = new Headers(request.headers);
        headers.delete("host");
        headers.delete("x-forwarded-host");
        headers.delete("x-forwarded-proto");
        headers.delete("x-forwarded-for");
        headers.delete("forwarded");
        const indexable = request.method === "GET" || request.method === "HEAD";
        const anonymousPage = indexable && ["/", "/about"].includes(incoming.pathname) &&
            !request.headers.has("cookie") && !request.headers.has("authorization") &&
            !request.headers.has("x-auth-token");
        const publicAsset = incoming.pathname.startsWith("/static/") ||
            ["/robots.txt", "/sitemap.xml", "/llms.txt", "/llms-full.txt",
                "/offline", "/service-worker.js"].includes(incoming.pathname);
        if (!anonymousPage && !publicAsset) {
            headers.set("accept-encoding", "identity");
        }
        const upstream = new Request(target, request);
        let response;
        try {
            response = await fetch(new Request(upstream, { headers }), { redirect: "manual" });
        } catch {
            return unavailable();
        }
        const result = new Headers(response.headers);
        if (incoming.pathname.startsWith("/static/") && response.status < 400 &&
            !result.get("cache-control")?.includes("immutable")) {
            result.set("cache-control", "no-store");
        }
        if (anonymousPage && response.ok && !incoming.search &&
            result.get("content-type")?.startsWith("text/html")) {
            result.set("x-robots-tag", "index, follow");
        } else if (result.get("content-type")?.startsWith("text/html")) {
            result.set("x-robots-tag", "noindex, nofollow");
        }
        const location = result.get("location");
        if (location) {
            const redirection = new URL(location, origin);
            if (redirection.origin === origin.origin) {
                redirection.protocol = incoming.protocol;
                redirection.host = incoming.host;
                result.set("location", redirection.href);
            }
        }
        return new Response(response.body, { status: response.status, statusText: response.statusText, headers: result });
    },
};
