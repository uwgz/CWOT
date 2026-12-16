// A website file: shown in the app when possible (pictures, PDFs, text), else downloaded.
import { useEffect, useState } from "react";
import { webFile } from "../api";
import { useLang } from "../i18n";
import Icon from "./Icon";
import { download, Modal, toast } from "./ui";

export type FileKind = "image" | "pdf" | "text" | "other";

export function kindOf(mime: string, name = ""): FileKind {
  if (mime.startsWith("image/")) return "image";
  if (mime === "application/pdf" || name.toLowerCase().endsWith(".pdf")) return "pdf";
  if (mime === "text/plain") return "text";
  return "other";
}

/** Save a file of the website to the computer (Downloads). */
export async function saveFile(path: string, name: string, done: string): Promise<void> {
  const { url, error } = await webFile(path);
  if (!url) {
    toast(error ?? "That file couldn't be opened.", "bad");
    return;
  }
  download(url, name);
  toast(done);
}

export default function FileViewer({ path, name, mime, sub, onClose }: { path: string; name: string; mime: string; sub?: string; onClose: () => void }) {
  const { t } = useLang();
  const kind = kindOf(mime, name);
  const [url, setUrl] = useState<string | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [failed, setFailed] = useState("");

  useEffect(() => {
    let made: string | null = null;
    let alive = true;
    webFile(path).then(async ({ url: u, error }) => {
      if (!alive) {
        if (u) URL.revokeObjectURL(u);
        return;
      }
      if (!u) {
        setFailed(error ?? t("That file couldn't be opened."));
        return;
      }
      made = u;
      if (kind === "text") {
        try {
          setText(await (await fetch(u)).text());
        } catch {
          setFailed(t("That file couldn't be opened."));
        }
      }
      setUrl(u);
    });
    return () => {
      alive = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [path]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Modal
      title={name}
      sub={sub}
      icon={kind === "image" ? "camera" : "file"}
      wide
      onClose={onClose}
      foot={
        <>
          <button
            type="button"
            className="btn"
            disabled={!url}
            onClick={() => {
              if (!url) return;
              const a = document.createElement("a");
              a.href = url;
              a.download = name;
              document.body.appendChild(a);
              a.click();
              a.remove();
              toast(t("Saved in your Downloads folder."));
            }}
          >
            <Icon name="download" size={16} />
            {t("Download")}
          </button>
          <button type="button" className="btn btn-pri" onClick={onClose}>
            {t("Close")}
          </button>
        </>
      }
    >
      {failed ? (
        <div className="alert alert-bad">{failed}</div>
      ) : !url ? (
        <p className="muted">{t("Loading…")}</p>
      ) : kind === "image" ? (
        <img className="file-image" src={url} alt={name} />
      ) : kind === "pdf" ? (
        <iframe className="file-pdf" src={url} title={name} />
      ) : kind === "text" ? (
        <pre className="file-text">{text}</pre>
      ) : (
        <p className="muted">{t("This file can't be shown here. Download it to open it.")}</p>
      )}
    </Modal>
  );
}
