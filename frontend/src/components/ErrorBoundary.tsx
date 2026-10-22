import { Component, type ErrorInfo, type ReactNode } from 'react';

/** A render crash (or a page file that failed to download) shows a plain message and Reload, never a blank screen. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(error, info.componentStack);
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="state-box state-error" role="alert">
        <h2>Something went wrong</h2>
        <p>
          This page could not be shown. Your saved work is safe. Reload the page to try again; if it keeps
          happening, tell the owner.
        </p>
        <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
          Reload
        </button>
      </div>
    );
  }
}
