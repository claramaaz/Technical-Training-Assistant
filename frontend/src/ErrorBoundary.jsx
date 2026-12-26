import { Component } from "react";

// Pages are downloaded when they are first opened. If that download fails (connection lost, or a new
// version was deployed since this tab was opened), say so instead of leaving a blank screen.
export default class ErrorBoundary extends Component {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="page-error" role="alert">
        <p className="notice notice-error">This page could not be shown. Check your connection, then reload.</p>
        <button type="button" className="btn" onClick={() => window.location.reload()}>Reload</button>
      </div>
    );
  }
}
