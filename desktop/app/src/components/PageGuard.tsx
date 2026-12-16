// A page that breaks shows a message with Try again; the rest of the window stays.
import { Component, type ReactNode } from "react";
import Icon from "./Icon";

interface Props {
  children: ReactNode;
  title: string;
  text: string;
  again: string;
  onWeb?: () => void;
  webLabel?: string;
}

export default class PageGuard extends Component<Props, { failed: string | null }> {
  state = { failed: null as string | null };

  static getDerivedStateFromError(e: unknown) {
    return { failed: e instanceof Error ? e.message : String(e) };
  }

  componentDidCatch(e: unknown) {
    console.error("[CountWell] page error", e);
  }

  render() {
    if (this.state.failed === null) return this.props.children;
    return (
      <div className="page">
        <div className="page-broken">
          <Icon name="warn" size={40} />
          <h2>{this.props.title}</h2>
          <p className="muted">{this.props.text}</p>
          <small className="muted mono">{this.state.failed}</small>
          <div className="btn-row">
            <button
              type="button"
              className="btn btn-pri"
              onClick={() => {
                try {
                  Object.keys(localStorage)
                    .filter((k) => k.startsWith("cw.cache."))
                    .forEach((k) => localStorage.removeItem(k));
                } catch {
                  /* nothing kept */
                }
                this.setState({ failed: null });
              }}
            >
              <Icon name="refresh" size={16} />
              {this.props.again}
            </button>
            {this.props.onWeb && (
              <button type="button" className="btn" onClick={this.props.onWeb}>
                <Icon name="external" size={15} />
                {this.props.webLabel}
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }
}
