import { Component, type ReactNode } from "react";

const RELOADED_KEY = "deck-reloaded-at";
const RELOAD_AGAIN_AFTER_MS = 30_000;
const RETRY_MS = 1000;

/** If the screen itself breaks, reload it: a blank iPad mid-show is worse than a short flash. */
export class ErrorScreen extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false };
  private reloading = false;

  static getDerivedStateFromError() {
    return { broken: true };
  }

  componentDidCatch() {
    // Not twice in a row, or a lasting problem would reload forever.
    if (Date.now() - Number(sessionStorage.getItem(RELOADED_KEY)) < RELOAD_AGAIN_AFTER_MS) return;
    this.reload();
  }

  /** Waits for the PC first: reloading while it is unreachable leaves a dead page. */
  private reload = async () => {
    if (this.reloading) return;
    this.reloading = true;
    while (!(await fetch("/api/health", { cache: "no-store" }).then((r) => r.ok, () => false))) {
      await new Promise((resolve) => setTimeout(resolve, RETRY_MS));
    }
    sessionStorage.setItem(RELOADED_KEY, String(Date.now()));
    location.reload();
  };

  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <div className="trouble" role="alert">
        <h2>The deck screen stopped working</h2>
        <p>Your stream isn't affected. It reloads when the PC can be reached.</p>
        <button className="chip" onClick={this.reload}>Reload</button>
      </div>
    );
  }
}
