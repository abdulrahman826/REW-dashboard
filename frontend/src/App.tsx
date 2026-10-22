import { Component, type ErrorInfo, type ReactNode } from 'react';
import { ErrorState } from './components/ErrorState';
import { AppRoutes } from './routes';

/** A render crash (or a failed page download) shows a message and a reload button instead of a blank screen. */
class Boundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(error, info.componentStack);
  }
  render() {
    if (this.state.error) {
      return (
        <ErrorState
          title="Something went wrong on this page"
          error={this.state.error}
          onRetry={() => window.location.reload()}
        />
      );
    }
    return this.props.children;
  }
}

export default function App() {
  return (
    <Boundary>
      <AppRoutes />
    </Boundary>
  );
}
