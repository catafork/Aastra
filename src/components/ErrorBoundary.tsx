import { Component, type ErrorInfo, type ReactNode } from 'react';
import { RefreshCw } from 'lucide-react';

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  public state: ErrorBoundaryState = {
    hasError: false,
    message: '',
  };

  public static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    let readable = 'Something went wrong while loading this view.';
    try {
      const parsed = JSON.parse(error.message) as { error?: string };
      if (parsed?.error) {
        readable = parsed.error.includes('Quota exceeded')
          ? 'Daily cloud database limit reached. Please try again after midnight Pacific.'
          : 'Unable to load your business records right now. Please refresh or sign in again.';
      }
    } catch {
      if (error.message && error.message.length < 180) {
        readable = error.message;
      }
    }
    return { hasError: true, message: readable };
  }

  public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error('Application error:', error, errorInfo);
  }

  private handleReload = () => {
    this.setState({ hasError: false, message: '' });
    window.location.reload();
  };

  public render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-[#f5f7f9] flex items-center justify-center p-6">
          <div className="max-w-md w-full bg-white border border-[#dfe6ec] rounded-xl p-8">
            <h1 className="font-display text-[22px] font-semibold text-[#101b22]">
              We ran into an unexpected problem
            </h1>
            <p className="mt-2.5 text-[14px] leading-[1.6] text-[#4d5f6b]">{this.state.message}</p>
            <button
              type="button"
              onClick={this.handleReload}
              className="mt-6 inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#101b22] text-white text-[14px] font-medium hover:bg-[#1c2f3b] transition-colors cursor-pointer"
            >
              <RefreshCw className="w-4 h-4" />
              Reload page
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
