// Trackers: hand-filled tables saved as you type (the website's public/vendor/tracker.js, in the app's look).
import { useEffect, useRef, useState } from "react";
import { call, ApiError, getToken } from "../../api";
import { useCached } from "../../cache";
import { useLang } from "../../i18n";
import Icon from "../../components/Icon";
import { Card, Confirm, Field, Modal, PageHead, toast } from "../../components/ui";
import { installCountwell, loadScript } from "../../lib/siteScripts";
import { API_BASE } from "../../host";

interface TrackerCard {
  code: string;
  title: string;
  items: number;
  columns: number;
  last_title: string;
  last_total: number;
  last_total_text: string;
}

export default function Trackers({ owner }: { owner: string }) {
  const { t } = useLang();
  const { data, error, reload } = useCached<{ trackers: TrackerCard[]; currency: string; most: number }>(owner, "/trackers");
  const [open, setOpen] = useState<string | null>(null);
  const [making, setMaking] = useState(false);

  if (open) {
    return (
      <TrackerTable
        code={open}
        onBack={() => {
          setOpen(null);
          reload();
        }}
      />
    );
  }
  const list = data?.trackers ?? [];
  return (
    <>
      <PageHead title={t("Trackers")} sub={t("Tables you fill in yourself, e.g. what each branch made (+) or lost (−) each month. Each column is added up.")}>
        <button type="button" className="btn btn-pri btn-big" onClick={() => setMaking(true)} disabled={!data || list.length >= (data?.most ?? 50)}>
          <Icon name="plus" size={16} />
          {t("New tracker")}
        </button>
      </PageHead>
      {error && !data && <div className="alert alert-bad">{error}</div>}
      {data &&
        (list.length ? (
          <div className="tracker-grid">
            {list.map((x) => (
              <button type="button" key={x.code} className="card tracker-card" onClick={() => setOpen(x.code)}>
                <span className="tracker-icon">
                  <Icon name="history" size={20} />
                </span>
                <b>{x.title}</b>
                <span className="muted small">
                  {t(x.items === 1 ? "{n} item" : "{n} items", { n: x.items })} · {t(x.columns === 1 ? "{n} column" : "{n} columns", { n: x.columns })}
                </span>
                {x.last_title && (
                  <span className="tracker-last">
                    <span className="muted small">{x.last_title}</span>
                    <b className={x.last_total > 0 ? "tone-good" : x.last_total < 0 ? "tone-bad" : "faint"}>{x.last_total_text}</b>
                  </span>
                )}
              </button>
            ))}
          </div>
        ) : (
          <Card>
            <div className="empty-big">
              <Icon name="history" size={44} />
              <b>{t("No trackers yet")}</b>
              <p>{t("Make a table for anything the app doesn't count for you: branches, projects, savings, debts …")}</p>
              <button type="button" className="btn btn-pri" onClick={() => setMaking(true)}>
                <Icon name="plus" size={16} />
                {t("New tracker")}
              </button>
            </div>
          </Card>
        ))}
      {making && <NewTracker onClose={() => setMaking(false)} onMade={(code) => { setMaking(false); setOpen(code); }} />}
    </>
  );
}

function NewTracker({ onClose, onMade }: { onClose: () => void; onMade: (code: string) => void }) {
  const { t } = useLang();
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const made = await call<{ code: string }>("/trackers", { method: "POST", body: { title } });
      onMade(made.code);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={t("New tracker")}
      sub={t("Give it a name; you add the items and the columns next")}
      icon="history"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {t("Create")}
          </button>
        </>
      }
    >
      <form onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label={t("Name")} error={error}>
          <input className="input" value={title} maxLength={80} onChange={(e) => setTitle(e.target.value)} placeholder={t("e.g. My businesses 2026")} autoFocus />
        </Field>
      </form>
    </Modal>
  );
}

// The look the website's script draws with (its "theme"): the app's own classes, in app.css (.trk-…).
const THEME = {
  head: "trk-head", line: "var(--c-line)", pinBg: "var(--c-surface)", footBg: "var(--c-subtle)", rowLine: "trk-rowline",
  foot: "trk-foot", grand: "trk-grand", minus: "tone-bad", plus: "tone-good", zero: "faint", warn: "tone-warn",
  cell: "trk-cell", cellBad: "trk-cell-bad", cellMinus: "trk-cell-minus", cellPlain: "trk-cell-plain",
  colTitleView: "trk-coltitle-view", noteEmpty: "trk-note-empty", noteText: "trk-note-text", noteList: "trk-note-list",
  noteNumber: "trk-note-number", btnSave: "btn btn-pri btn-sm", btnPlain: "btn btn-sm", noteSelect: "input",
  composer: "trk-composer", btnAdd: "btn btn-sm", btnDanger: "btn btn-sm btn-danger-ghost", noteMissing: "trk-missing",
  headBg: "var(--c-subtle)", colTitle: "trk-coltitle", label: "trk-label", chip: "trk-chip", chipNote: "trk-chip trk-chip-note",
  resizeLine: "var(--c-line)", notesTitle: "trk-notes-title", notesHint: "trk-notes-hint", notesHead: "trk-notes-head",
  notesName: "trk-notes-name", noteArea: "input trk-note-area", x: "trk-x",
  xIcon: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  savingIcon: "… ", savedIcon: "✓ ",
};

function TrackerTable({ code, onBack }: { code: string; onBack: () => void }) {
  const { t } = useLang();
  const [info, setInfo] = useState<{ title: string; currency: string } | null>(null);
  const [failed, setFailed] = useState("");
  const [deleting, setDeleting] = useState(false);
  const started = useRef(false);

  useEffect(() => {
    const stop = new AbortController();
    installCountwell(t("Cancel"));
    Promise.all([call<{ code: string; title: string; data: unknown; limits: unknown; currency: string }>(`/trackers/${code}`), loadScript("tracker.js")])
      .then(([tr, ok]) => {
        if (stop.signal.aborted) return;
        if (!ok) throw new Error(t("The table couldn't be loaded. Try again."));
        setInfo({ title: tr.title, currency: tr.currency });
        // the DOM it draws into is in place on the next frame
        requestAnimationFrame(() => {
          if (stop.signal.aborted || started.current) return;
          started.current = true;
          const draw = (window as unknown as { CountWellTracker: (cfg: unknown, theme: unknown) => void }).CountWellTracker;
          draw(
            {
              data: tr.data,
              title: tr.title,
              currency: tr.currency,
              code: tr.code,
              limits: tr.limits,
              signal: stop.signal,
              // saving: the API, with the sign-in token (not the website's form address)
              post: (body: unknown) => {
                const token = getToken();
                return fetch(`${API_BASE}/api/v1/trackers/${tr.code}`, {
                  method: "POST",
                  credentials: "omit",
                  headers: { "Content-Type": "application/json", Accept: "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
                  body: JSON.stringify(body),
                });
              },
              words: {
                item: t("Item"), total: t("Total"), itemName: t("e.g. Kigali branch"), column: t("Column"),
                removeRow: t("Remove this item"), removeCol: t("Remove this column"), remove: t("Remove"),
                confirmRow: t("Remove this item and its amounts?"), confirmCol: t("Remove this column and its amounts?"),
                saved: t("Saved"), saving: t("Saving…"), offline: t("Not saved yet: kept on this device, trying again…"),
                restored: t("Changes that were not saved last time were brought back."), notNumber: t("Not a number"),
                tooMany: t("That is the most for one tracker."), seeNote: t("See the explanation"), addNote: t("Add an explanation"),
                resize: t("Drag to resize, double-click for the normal width"),
                notePlaceholder: t("Add an explanation… (what it is, what it contains, where it comes from)"),
                notesTitle: t("Explanations"),
                notesHint: t('What each column and each item means. Letters and numbers never change, so you can refer to them (e.g. "see C").'),
                columns: t("Columns"), items: t("Items"), rename: t("Click to rename"), noNote: t("No explanation yet."),
                save: t("Save"), cancel: t("Cancel"), edit: t("Edit"),
                noteTip: t("Press Enter for a new line: each line is shown as its own numbered line."),
                noteFor: t("Explanation for"), choose: t("Choose a column or an item…"), removeNote: t("Remove explanation"),
                noNotes: t("No explanations yet. Add one for any column or item that needs it."),
              },
            },
            THEME,
          );
        });
      })
      .catch((e) => !stop.signal.aborted && setFailed((e as Error).message));
    return () => stop.abort();
  }, [code]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="tracker-page">
      <div className="tracker-top">
        <button type="button" className="btn btn-sm" onClick={onBack}>
          <Icon name="back" size={15} />
          {t("Trackers")}
        </button>
        <input key={info ? "ready" : "wait"} id="trk-title" className="trk-title" defaultValue={info?.title ?? ""} maxLength={80} aria-label={t("Tracker name")} />
        {info && <span className="pill">{info.currency}</span>}
        <span id="trk-status" className="faint small" aria-live="polite">
          ✓ {t("Saved")}
        </span>
      </div>
      {failed && <div className="alert alert-bad">{failed}</div>}
      <div className="tracker-tools">
        <button type="button" id="trk-add-row" className="btn btn-pri">
          <Icon name="plus" size={15} />
          {t("Item")}
        </button>
        <button type="button" id="trk-add-col" className="btn">
          <Icon name="plus" size={15} />
          {t("Column")}
        </button>
        <button type="button" id="trk-sign" className="btn strong" data-tip={t("Turn the selected amount into a minus (or back)")}>
          + / −
        </button>
        <label className="trk-sort">
          {t("Arrange")}
          <select id="trk-first" className="input input-auto">
            <option value="">{t("as entered")}</option>
            <option value="plus">{t("pluses first")}</option>
            <option value="minus">{t("minuses first")}</option>
          </select>
        </label>
        <label className="trk-sort" id="trk-by-wrap">
          {t("by")}
          <select id="trk-by" className="input input-auto" />
        </label>
        <button type="button" className="btn btn-danger-ghost trk-delete" onClick={() => setDeleting(true)} data-tip={t("Delete")} aria-label={t("Delete")}>
          <Icon name="trash" size={16} />
        </button>
      </div>
      <div className="card trk-card">
        <div className="trk-scroll">
          <table id="trk" className="trk-table" />
        </div>
      </div>
      <p className="hint">
        {t("Use a minus for a loss: -2000. Saved as you type; it doesn't change sales, finance or stock.")} {t("Press Enter in an item's name for a new item below it.")}
      </p>
      <section id="trk-notes" className="card" />
      {deleting && (
        <Confirm
          title={t("Delete {name}?", { name: info?.title ?? "" })}
          text={t("The whole table and its amounts are deleted. This can't be undone.")}
          action={t("Delete")}
          onClose={() => setDeleting(false)}
          onYes={async () => {
            try {
              const res = await call<{ message: string }>(`/trackers/${code}/delete`, { method: "POST" });
              toast(res.message);
              setDeleting(false);
              onBack();
            } catch (e) {
              toast((e as Error).message, "bad");
            }
          }}
        />
      )}
    </div>
  );
}
