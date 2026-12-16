// Going to an app page, including the website links "Chat about this" sends (/onetransport/sales/?q=S-INV-212#find=…):
// they open the app's own page with the search filled in; pages the app lacks open on the website.

// app page -> its address on the website (after /<business>/)
const WEB_PATH: Record<string, string> = {
    dashboard: "dashboard/", sales: "sales/", partners: "partners/", stock: "stock/", manufacture: "manufacture/",
    finance: "finance/", insights: "ai", reports: "reports/", employees: "employees/", org: "org-chart/",
    documents: "documents/", surveys: "surveys/", notes: "notes/", settings: "settings/", messages: "messages/",
};

let opener: ((page: string) => boolean) | null = null;
let pending: { page: string; find: string } | null = null;
let place = { business: "", page: "" };

/** The frame says how to change page, which business and which page is on screen. */
export function setNavigator(open: ((page: string) => boolean) | null, business = "", page = ""): void {
    opener = open;
    place = { business, page };
}

/** Open a page of the app, with its search filled in (false: the app doesn't have that page). */
export function openPage(page: string, find = ""): boolean {
    if (!opener) return false;
    pending = find ? { page, find } : null;
    const done = opener(page);
    if (!done) pending = null;
    return done;
}

/** What a page should search for when it opens (once), e.g. the order a chat message is about. */
export function takeFind(page: string): string {
    if (pending && pending.page === page) {
        const find = pending.find;
        pending = null;
        return find;
    }
    return "";
}

/** The link a "Chat about this" message carries: the website's page for the line on screen. */
export function chatLink(find: string, withSearch: boolean): string {
    const path = WEB_PATH[place.page];
    if (!place.business || path === undefined) return "";
    const q = withSearch && find ? `?q=${encodeURIComponent(find)}` : "";
    return `/${place.business}/${path}${q}#find=${encodeURIComponent(find)}`;
}

/** The app page and search a website link points to (from a message), or null when it isn't a page of this business. */
export function pageOfLink(url: string): { page: string; find: string } | null {
    let u: URL;
    try {
        u = new URL(url, "https://countwell.one");
    } catch {
        return null;
    }
    const parts = u.pathname.split("/").filter(Boolean);
    if (parts.length < 2 || parts[0] !== place.business) return null;
    const segment = parts[1];
    const page = Object.keys(WEB_PATH).find((key) => WEB_PATH[key].replace(/\/$/, "") === segment);
    if (!page) return null;
    const hash = new URLSearchParams(u.hash.replace(/^#/, ""));
    return { page, find: u.searchParams.get("q") || hash.get("find") || "" };
}
