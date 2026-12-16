// Notes: every page and term with formulas, trees and examples; search; quotes; the loss numbers for administrators.
import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { FinancePage, Me } from "../api";
import { useCached } from "../cache";
import { useLang } from "../i18n";
import Icon from "../components/Icon";
import { act, Card, Confirm, Field, Modal, PageHead, Stale, toast } from "../components/ui";
import { LossNumbers } from "./finance/Actions";
import { takeFind } from "../shell/nav";

interface TreeNode {
  f: string;
  say: string;
  mark: string | null;
  kids: TreeNode[];
}
interface Term {
  id: string;
  term: string;
  text: string;
  formula: string[];
  where: { symbol: string; meaning: string }[];
  example: string;
  tree: { root: TreeNode; after: string[] } | null;
}
interface Section {
  id: string;
  title: string;
  icon: string;
  intro: string;
  terms: Term[];
}
interface NotesPage {
  sections: Section[];
  marks: Record<string, { sign: string; text: string }>;
  tree_titles: Record<string, string>;
  quote: { text: string; author: string } | null;
  quotes: { id: number; text: string; author: string; by: string; at: string | null }[];
  max_quotes: number;
  can_edit_quotes: boolean;
  capacity: FinancePage["capacity"] | null;
  currency: string;
}

// The words of a formula without its HTML, for the search
const plain = (html: string) => html.replace(/<[^>]+>/g, " ");
const words = (n: TreeNode): string => [plain(n.f), n.say, ...n.kids.map(words)].join(" ");

/** Formulas are drawn and escaped on the server (app/utils/mathfmt.py). */
function Math({ html }: { html: string }) {
  return <span dangerouslySetInnerHTML={{ __html: html }} />;
}

export default function Notes({ me, onCrumb }: { me: Me; onCrumb: (text: string) => void }) {
  const { t, lang } = useLang();
  const { data, stale, error, loading, reload } = useCached<NotesPage>(`${me.user.id}@${me.business.username}`, `/notes?lang=${lang}`);
  const [find, setFind] = useState(() => takeFind("notes"));
  const [on, setOn] = useState("");
  const [allQuotes, setAllQuotes] = useState(false);
  const [quote, setQuote] = useState<NotesPage["quotes"][number] | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<NotesPage["quotes"][number] | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => onCrumb(t("How CountWell One works")), [onCrumb, t]);

  const q = find.trim().toLowerCase();
  const sections = useMemo(() => {
    if (!data) return [];
    if (!q) return data.sections;
    return data.sections
      .map((s) => ({
        ...s,
        terms: s.terms.filter((x) =>
          [x.term, x.text, x.example, ...x.formula.map(plain), ...x.where.map((w) => `${plain(w.symbol)} ${w.meaning}`), x.tree ? words(x.tree.root) : ""]
            .join(" ")
            .toLowerCase()
            .includes(q),
        ),
      }))
      .filter((s) => s.terms.length || s.title.toLowerCase().includes(q));
  }, [data, q]);

  // Which section is on screen: lit in the contents
  useEffect(() => {
    const scroller = box.current?.closest(".content");
    if (!scroller) return;
    const spy = () => {
      const heads = [...(box.current?.querySelectorAll<HTMLElement>("[data-section]") ?? [])];
      const top = scroller.getBoundingClientRect().top + 90;
      const current = heads.filter((h) => h.getBoundingClientRect().top <= top).pop() ?? heads[0];
      setOn(current?.id ?? "");
    };
    scroller.addEventListener("scroll", spy, { passive: true });
    spy();
    return () => scroller.removeEventListener("scroll", spy);
  }, [sections]);

  const jump = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  const tree = (n: TreeNode, key: string): ReactNode => {
    const kind = n.mark?.split(":")[0];
    const mark = kind ? data?.marks[kind] : undefined;
    const see = n.mark?.startsWith("see:") ? n.mark.slice(4) : "";
    return (
      <li key={key}>
        <div className="tree-line">
          <Math html={n.f} />
          <span className="muted small">{n.say}</span>
          {mark && (
            <button
              type="button"
              className={`tree-mark tree-${kind}`}
              data-tip={mark.text}
              onClick={() => see && jump(see)}
              disabled={!see}
            >
              {mark.sign}
              {see ? ` ${data?.tree_titles[see] ?? ""}` : ""}
            </button>
          )}
        </div>
        {n.kids.length > 0 && <ul>{n.kids.map((k, i) => tree(k, `${key}.${i}`))}</ul>}
      </li>
    );
  };

  const shownQuotes = data ? (allQuotes ? data.quotes : data.quotes.slice(0, 5)) : [];

  return (
    <div className="page notes-page" ref={box}>
      {data?.quote && (
        <figure className="card quote-card">
          <span className="quote-icon">
            <Icon name="sparkle" size={19} />
          </span>
          <div>
            <div className="sub-head">{t("Quote of the day")}</div>
            <blockquote>“{data.quote.text}”</blockquote>
            {data.quote.author && <figcaption className="muted">— {data.quote.author}</figcaption>}
          </div>
        </figure>
      )}
      {data && (data.quotes.length > 0 || data.can_edit_quotes) && (
        <Card
          className="quotes-card"
          title={`${t("Our quotes")}${data.quotes.length ? ` · ${data.quotes.length}` : ""}`}
          extra={
            data.can_edit_quotes && (
              <button type="button" className="btn btn-sm btn-pri" onClick={() => setQuote(null)} disabled={data.quotes.length >= data.max_quotes}>
                <Icon name="plus" size={14} />
                {t("Add quote")}
              </button>
            )
          }
        >
          {data.quotes.length ? (
            <>
              {shownQuotes.map((x) => (
                <div className="quote-row" key={x.id}>
                  <div>
                    <div className="quote-text">“{x.text}”</div>
                    <div className="faint small">
                      {x.author ? `— ${x.author} · ` : ""}
                      {t("added by {name}", { name: x.by || "—" })}
                      {x.at ? `, ${new Date(x.at).toLocaleDateString(lang, { month: "short", day: "numeric", year: "numeric" })}` : ""}
                    </div>
                  </div>
                  {data.can_edit_quotes && (
                    <div className="row-actions">
                      <button type="button" className="icon-btn" onClick={() => setQuote(x)} aria-label={t("Edit")} data-tip={t("Edit")}>
                        <Icon name="edit" size={16} />
                      </button>
                      <button type="button" className="icon-btn danger" onClick={() => setDeleting(x)} aria-label={t("Delete")} data-tip={t("Delete")}>
                        <Icon name="trash" size={16} />
                      </button>
                    </div>
                  )}
                </div>
              ))}
              {data.quotes.length > 5 && (
                <button type="button" className="link small" onClick={() => setAllQuotes((x) => !x)}>
                  {allQuotes ? t("Show fewer") : t("Show all {n}", { n: data.quotes.length })}
                </button>
              )}
            </>
          ) : (
            <p className="hint">{t("Add your own quotes: each day one of them is the quote of the day, for everyone in the business, by notification and email.")}</p>
          )}
        </Card>
      )}

      <PageHead
        title={t("Notes")}
        sub={
          <>
            {t("What every page and term means")}
            <Stale stale={stale} loading={loading} />
          </>
        }
      >
        <button type="button" className="btn" onClick={() => window.print()} data-tip={t("Print, or choose “Save as PDF” as the printer")}>
          <Icon name="print" size={16} />
          {t("Print / PDF")}
        </button>
        <label className="search">
          <Icon name="search" size={17} />
          <input value={find} onChange={(e) => setFind(e.target.value)} placeholder={t("Search a term, e.g. burn rate")} aria-label={t("Search notes")} />
          {find && (
            <button type="button" onClick={() => setFind("")} aria-label={t("Clear")}>
              <Icon name="x" size={15} />
            </button>
          )}
        </label>
      </PageHead>
      {error && !data && <div className="alert alert-bad">{error}</div>}
      {data && (
        <div className="notes-layout">
          <nav className="card notes-toc" aria-label={t("Contents")}>
            {data.sections.map((s) => (
              <button key={s.id} type="button" className={on === s.id ? "on" : ""} onClick={() => jump(s.id)}>
                <Icon name={s.icon} size={16} />
                {s.title}
              </button>
            ))}
            <button type="button" className="notes-refresh" onClick={() => reload()}>
              <Icon name="refresh" size={14} />
              {t("Refresh")}
            </button>
          </nav>
          <div className="notes-body">
            {sections.map((s) => (
              <section key={s.id} id={s.id} data-section className="card note-section">
                <div className="note-head">
                  <span className="note-section-icon">
                    <Icon name={s.icon} size={18} />
                  </span>
                  <h3>{s.title}</h3>
                </div>
                <p className="muted">{s.intro}</p>
                {s.id === "loss-capacity" && data.capacity && (
                  <LossNumbers page={{ currency: data.currency, capacity: data.capacity }} />
                )}
                <dl>
                  {s.terms.map((x) => (
                    <div key={x.id} id={x.id} className="guide-term">
                      <dt>{x.term}</dt>
                      {x.text && <dd>{x.text}</dd>}
                      {x.tree && (
                        <dd className="guide-formula formula-tree">
                          <ul className="ftree">{tree(x.tree.root, x.id)}</ul>
                          {x.tree.after.length > 0 && (
                            <div className="tree-after">
                              {x.tree.after.map((f, i) => (
                                <div key={i}>
                                  <Math html={f} />
                                </div>
                              ))}
                            </div>
                          )}
                        </dd>
                      )}
                      {x.formula.length > 0 && (
                        <dd className="guide-formula">
                          {x.formula.map((f, i) => (
                            <div key={i}>
                              <Math html={f} />
                            </div>
                          ))}
                          {x.where.length > 0 && (
                            <div className="guide-where">
                              <div className="guide-where-head">{t("where")}</div>
                              <dl>
                                {x.where.map((w, i) => (
                                  <Fragment key={i}>
                                    <div>
                                      <dt>
                                        <Math html={w.symbol} />
                                      </dt>
                                      <dd>{w.meaning}</dd>
                                    </div>
                                  </Fragment>
                                ))}
                              </dl>
                            </div>
                          )}
                        </dd>
                      )}
                      {x.example && (
                        <dd className="guide-example">
                          <b>{t("Example:")}</b> {x.example}
                        </dd>
                      )}
                    </div>
                  ))}
                </dl>
              </section>
            ))}
            {!sections.length && <p className="card empty">{t("Nothing matches “{q}”.", { q: find })}</p>}
          </div>
        </div>
      )}

      {quote !== undefined && (
        <QuoteModal
          quote={quote}
          onClose={() => setQuote(undefined)}
          onSaved={() => {
            setQuote(undefined);
            reload();
          }}
        />
      )}
      {deleting && (
        <Confirm
          title={t("Delete this quote?")}
          text={t("It won't be the quote of the day any more.")}
          action={t("Delete")}
          onClose={() => setDeleting(null)}
          onYes={async () => {
            const res = await act(`notes/quotes/${deleting.id}/delete`);
            setDeleting(null);
            if (res.ok) reload();
          }}
        />
      )}
    </div>
  );
}

function QuoteModal({ quote, onClose, onSaved }: { quote: NotesPage["quotes"][number] | null; onClose: () => void; onSaved: () => void }) {
  const { t } = useLang();
  const [text, setText] = useState(quote?.text ?? "");
  const [author, setAuthor] = useState(quote?.author ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    const res = await act(quote ? `notes/quotes/${quote.id}/edit` : "notes/quotes", { text, author }, { quiet: true });
    setBusy(false);
    if (res.ok) {
      res.messages.forEach((m) => toast(m.text, m.tone));
      onSaved();
    } else setError(res.error ?? "");
  };
  return (
    <Modal
      title={quote ? t("Edit quote") : t("Add quote")}
      sub={t("Each day one of your quotes is the quote of the day, for everyone in the business")}
      icon="sparkle"
      color="#f59e0b"
      onClose={onClose}
      foot={
        <>
          <button type="button" className="btn" onClick={onClose}>
            {t("Cancel")}
          </button>
          <button type="button" className="btn btn-pri" onClick={save} disabled={busy}>
            <Icon name="check" size={16} />
            {quote ? t("Save") : t("Add quote")}
          </button>
        </>
      }
    >
      <Field label={t("Quote")} error={error}>
        <textarea className="input textarea" maxLength={400} value={text} onChange={(e) => setText(e.target.value)} placeholder={t("e.g. Serve every customer as if they were the only one.")} autoFocus />
      </Field>
      <Field label={t("Who said it (optional)")}>
        <input className="input" maxLength={120} value={author} onChange={(e) => setAuthor(e.target.value)} placeholder={t("e.g. Our founder, or a proverb")} />
      </Field>
    </Modal>
  );
}
