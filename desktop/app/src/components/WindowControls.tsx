// Minimize, maximize / restore and close, drawn like Windows 11's (the window has no title bar).
import { useEffect, useState } from "react";
import { IN_WINDOWS_APP, onWindowState, windowAction } from "../host";

export default function WindowControls({ onBar = false }: { onBar?: boolean }) {
  const [maximized, setMaximized] = useState(false);
  useEffect(() => onWindowState(setMaximized), []);
  if (!IN_WINDOWS_APP) return null;
  return (
    <div className={`win-controls${onBar ? " win-on-bar" : ""}`}>
      <button type="button" aria-label="Minimize" title="Minimize" onClick={() => windowAction("minimize")}>
        {""}
      </button>
      <button
        type="button"
        aria-label={maximized ? "Restore" : "Maximize"}
        title={maximized ? "Restore" : "Maximize"}
        onClick={() => windowAction("maximize")}
      >
        {maximized ? "" : ""}
      </button>
      <button type="button" className="win-close" aria-label="Close" title="Close" onClick={() => windowAction("close")}>
        {""}
      </button>
    </div>
  );
}
