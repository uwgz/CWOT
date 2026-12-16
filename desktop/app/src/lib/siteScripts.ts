// The website's scripts reused here (public/vendor/*.js: the tracker table) call window.Countwell.toast / .ask.
import { toast } from "../components/ui";

const loaded = new Map<string, Promise<boolean>>();

/** Load one of the app's own scripts (public/vendor/…) once. */
export function loadScript(name: string): Promise<boolean> {
  let p = loaded.get(name);
  if (!p) {
    p = new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = `${import.meta.env.BASE_URL ?? "/"}vendor/${name}`;
      s.onload = () => resolve(true);
      s.onerror = () => {
        loaded.delete(name);
        resolve(false);
      };
      document.head.appendChild(s);
    });
    loaded.set(name, p);
  }
  return p;
}

let cancelWord = "Cancel";

function ask(opts: { title: string; text?: string; ok?: string; tone?: string }): Promise<boolean> {
  return new Promise((resolve) => {
    const bg = document.createElement("div");
    bg.className = "modal-bg";
    const box = document.createElement("div");
    box.className = "modal";
    box.setAttribute("role", "dialog");
    const head = document.createElement("div");
    head.className = "modal-head";
    const h = document.createElement("h3");
    h.textContent = opts.title;
    head.appendChild(h);
    const body = document.createElement("div");
    body.className = "modal-body";
    if (opts.text) {
      const p = document.createElement("p");
      p.className = "confirm-text";
      p.textContent = opts.text;
      body.appendChild(p);
    }
    const foot = document.createElement("div");
    foot.className = "modal-foot";
    const no = document.createElement("button");
    no.className = "btn";
    no.textContent = cancelWord;
    const yes = document.createElement("button");
    yes.className = `btn ${opts.tone === "danger" ? "btn-danger" : "btn-pri"}`;
    yes.textContent = opts.ok ?? "OK";
    foot.append(no, yes);
    box.append(head, body, foot);
    bg.appendChild(box);
    const done = (v: boolean) => {
      bg.remove();
      document.removeEventListener("keydown", esc);
      resolve(v);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && done(false);
    no.onclick = () => done(false);
    yes.onclick = () => done(true);
    bg.onmousedown = (e) => e.target === bg && done(false);
    document.addEventListener("keydown", esc);
    document.body.appendChild(bg);
    yes.focus();
  });
}

export function installCountwell(cancel: string): void {
  cancelWord = cancel;
  (window as unknown as { Countwell: unknown }).Countwell = {
    toast: (msg: string, tone?: string) => toast(msg, tone === "error" ? "bad" : tone === "info" ? "info" : "good"),
    ask,
  };
}
