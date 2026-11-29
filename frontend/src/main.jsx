import { Component, StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource/be-vietnam-pro/400.css';
import '@fontsource/be-vietnam-pro/500.css';
import '@fontsource/be-vietnam-pro/600.css';
import '@fontsource/be-vietnam-pro/700.css';
import './colors.css';
import './index.css';
import './App.css';
import App from './App.jsx';
import './design-system.css';

class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    console.error('Lỗi giao diện:', error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div style={{
          minHeight: '100vh',
          display: 'grid',
          placeItems: 'center',
          padding: 24,
          backgroundColor: 'var(--color-background)',
          fontFamily: '-apple-system, BlinkMacSystemFont, "Inter", sans-serif',
          color: 'var(--color-text-primary)',
        }}>
          <div style={{
            maxWidth: 520,
            width: '100%',
            padding: 28,
            borderRadius: 16,
            background: 'var(--color-surface)',
            border: '1.5px solid rgb(var(--color-shadow-rgb) / 0.08)',
            boxShadow: '0 8px 30px rgb(var(--color-shadow-rgb) / 0.08)',
            textAlign: 'center',
          }}>
            <h2 style={{ fontSize: 18, fontWeight: 700, margin: '0 0 10px', color: 'var(--color-text-primary)' }}>
              VinFast AI Sales Enablement
            </h2>
            <p style={{ fontSize: 13.5, color: 'var(--color-text-muted)', lineHeight: 1.5, margin: '0 0 16px' }}>
              Giao diện gặp sự cố tạm thời. Vui lòng bấm nút bên dưới để tải lại trang.
            </p>
            {this.state.error?.message && (
              <pre style={{
                textAlign: 'left',
                background: 'var(--color-background)',
                padding: '10px 14px',
                borderRadius: 8,
                fontSize: 12,
                color: 'var(--color-text-primary)',
                overflowX: 'auto',
                margin: '0 0 18px',
                border: '1px solid var(--color-border)',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
              }}>
                {this.state.error.message}
              </pre>
            )}
            <button
              type="button"
              onClick={() => {
                this.setState({ hasError: false, error: null });
                window.location.reload();
              }}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 8,
                padding: '9px 24px',
                borderRadius: 999,
                background: 'var(--color-primary-soft)',
                border: '1px solid var(--color-border-strong)',
                color: 'var(--color-text-strong)',
                fontWeight: 700,
                fontSize: 14,
                cursor: 'pointer',
              }}
            >
              Tải lại trang
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
);
