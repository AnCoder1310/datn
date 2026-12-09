'use client';

/** Shown while the session is being restored, or when the server cannot be reached. */
export function SessionGate({ status, error, onRetry }) {
  return (
    <main className="session-gate" aria-labelledby="session-heading">
      <div>
        <h1 id="session-heading">VinFast AI Sales</h1>
        {status === 'unavailable' ? (
          <>
            <p role="alert">{error}</p>
            <button type="button" className="login-submit" onClick={onRetry}>Thử lại</button>
          </>
        ) : <p role="status">Đang kiểm tra phiên đăng nhập…</p>}
      </div>
    </main>
  );
}
