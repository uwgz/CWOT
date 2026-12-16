// A business's colours ("--c-brand: #f97316; …") over CountWell One's (theme.css).
export function applyBusinessColors(css: string[] | null | undefined): void {
  const id = "cwColors";
  let el = document.getElementById(id) as HTMLStyleElement | null;
  const [light, dark] = css ?? ["", ""];
  if (!light && !dark) {
    el?.remove();
    return;
  }
  if (!el) {
    el = document.createElement("style");
    el.id = id;
    document.head.appendChild(el);
  }
  // only colour declarations, as the server sends them: "--c-name: #abc123;" (anything else is dropped)
  const clean = (text: string) =>
    (text.match(/--c-[a-z0-9-]+:\s*(#[0-9a-fA-F]{3,8}|rgb\([0-9 ./%]+\));/g) ?? []).join(" ");
  el.textContent = `html:root { ${clean(light)} } html:root.dark { ${clean(dark)} }`;
}
