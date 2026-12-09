import { useEffect, useRef, useState } from 'react';
import { ArrowRight, BookOpen, CircleAlert, Eye, EyeOff, LoaderCircle, LockKeyhole, MessagesSquare, Sparkles, UserRound, X } from 'lucide-react';
import packageInfo from '../../../../package.json';
import './loginView.css';

const benefits = [
  [Sparkles, 'Gợi ý kịch bản tư vấn'],
  [BookOpen, 'Tra cứu thông số xe tức thì'],
  [MessagesSquare, 'Luyện tập với khách hàng ảo'],
];

const info = {
  support: {
    title: 'Hỗ trợ đăng nhập',
    text: 'Nếu bạn không thể đăng nhập hoặc cần cấp lại mật khẩu, hãy liên hệ quản trị viên VinFast AI Sales phụ trách tài khoản của bạn.',
  },
  privacy: {
    title: 'Bảo mật đăng nhập',
    text: 'Trình duyệt dùng cookie phiên để duy trì đăng nhập. Khi chọn Ghi nhớ đăng nhập, cookie có thể được giữ sau khi đóng trình duyệt, trong thời hạn phiên. Hãy đăng xuất sau khi dùng thiết bị chung.',
  },
};

function loginMessage(error, registering) {
  if (error.status === 401 || error.status === 403) return 'Tên đăng nhập hoặc mật khẩu chưa đúng.';
  if (error.status === 409 && registering) return 'Tên đăng nhập này đã được sử dụng.';
  if (error.status === 422) return 'Vui lòng kiểm tra lại thông tin đã nhập.';
  if (error.status === 429) return 'Có quá nhiều lần thử. Vui lòng đợi rồi thử lại.';
  if (!error.status) return 'Không thể kết nối. Vui lòng kiểm tra mạng và thử lại.';
  return registering ? 'Chưa thể tạo tài khoản. Vui lòng thử lại sau.' : 'Chưa thể đăng nhập. Vui lòng thử lại sau.';
}

export function LoginView({ onLogin, onRegisterCustomer }) {
  const [register, setRegister] = useState(false);
  const [displayName, setDisplayName] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [visible, setVisible] = useState(false);
  const [rememberMe, setRememberMe] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [topic, setTopic] = useState(null);
  const pending = useRef(false);
  const firstInput = useRef(null);
  const dialog = useRef(null);

  useEffect(() => {
    if (window.matchMedia('(hover: hover) and (pointer: fine)').matches) firstInput.current?.focus({ preventScroll: true });
  }, [register]);

  useEffect(() => {
    if (topic && !dialog.current.open) dialog.current.showModal();
  }, [topic]);

  async function submit(event) {
    event.preventDefault();
    if (pending.current) return;
    setError('');
    if (!username.trim() || !password || (register && (!displayName.trim() || password.length < 12))) {
      setError(register ? 'Nhập họ tên, tên đăng nhập và mật khẩu từ 12 ký tự.' : 'Nhập tên đăng nhập và mật khẩu.');
      return;
    }
    pending.current = true;
    setLoading(true);
    try {
      if (register) await onRegisterCustomer(username.trim(), displayName.trim(), password);
      else await onLogin(username.trim(), password, rememberMe);
    } catch (cause) {
      setError(loginMessage(cause, register));
    } finally {
      pending.current = false;
      setLoading(false);
    }
  }

  function switchMode() {
    setRegister(!register);
    setError('');
    setPassword('');
    setVisible(false);
  }

  return <main className="auth-entry" data-customer-register={register || undefined}>
    <aside className="auth-entry-image" aria-label="VinFast AI Sales">
      <img src="/login-suv-fog.png" alt="" fetchPriority="high" />
      <div className="auth-entry-caption">
        <h2>{register ? 'Khám phá xe điện VinFast' : 'Trợ lý AI cho tư vấn viên'}</h2>
        {register ? <p>Lưu mẫu xe yêu thích, đặt lịch lái thử và trao đổi với tư vấn viên.</p> : <ul>
          {benefits.map(([Icon, label]) => <li key={label}><Icon size={18} aria-hidden="true" />{label}</li>)}
        </ul>}
      </div>
    </aside>
    <section className="auth-entry-panel" aria-labelledby="auth-entry-title">
      <div className="auth-entry-content">
        <div className="auth-entry-brand">
          <img src="/vinfast-official-logo.png?v=silver" alt="" width="46" height="40" />
          <span>{register ? 'Cổng khách hàng VinFast' : 'VinFast AI Sales'}</span>
        </div>
        <header>
          <h1 id="auth-entry-title">{register ? 'Tạo tài khoản' : 'Đăng nhập'}</h1>
          <p>{register ? 'Tạo tài khoản khách hàng để theo dõi yêu cầu lái thử.' : 'Truy cập nền tảng tư vấn và đào tạo bán hàng VinFast.'}</p>
        </header>
        <form className="auth-entry-form" onSubmit={submit} aria-busy={loading} aria-describedby={error ? 'auth-entry-error' : undefined}>
          {register && <div className="auth-field">
            <label htmlFor="auth-entry-name">Họ và tên</label>
            <input id="auth-entry-name" ref={firstInput} autoComplete="name" value={displayName} maxLength={200} required
              placeholder="Nguyễn Văn An" onChange={event => setDisplayName(event.target.value)} disabled={loading} />
          </div>}
          <div className="auth-field">
            <label htmlFor="auth-entry-username">Email hoặc tên đăng nhập</label>
            <div className="auth-input"><UserRound aria-hidden="true" size={18} />
              <input id="auth-entry-username" ref={!register ? firstInput : undefined} autoComplete="username" autoCapitalize="none" spellCheck={false}
                placeholder="ten@vinfast.vn" value={username} maxLength={120}
                onChange={event => setUsername(event.target.value)} disabled={loading} required />
            </div>
          </div>
          <div className="auth-field">
            <label htmlFor="auth-entry-password">Mật khẩu</label>
            <div className="auth-input"><LockKeyhole aria-hidden="true" size={18} />
              <input id="auth-entry-password" type={visible ? 'text' : 'password'} value={password}
                autoComplete={register ? 'new-password' : 'current-password'} minLength={register ? 12 : undefined}
                aria-describedby={register ? 'auth-entry-password-hint' : undefined}
                placeholder="Nhập mật khẩu" maxLength={1024} required
                onChange={event => setPassword(event.target.value)} disabled={loading} />
              <button type="button" onClick={() => setVisible(!visible)} aria-pressed={visible} disabled={loading}
                aria-controls="auth-entry-password" aria-label={visible ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}>
                {visible ? <EyeOff size={19} aria-hidden="true" /> : <Eye size={19} aria-hidden="true" />}
              </button>
            </div>
            {register && <small id="auth-entry-password-hint">Từ 12 ký tự.</small>}
          </div>
          {!register && <label className="auth-remember">
            <input type="checkbox" checked={rememberMe} onChange={event => setRememberMe(event.target.checked)} disabled={loading} />
            Ghi nhớ đăng nhập
          </label>}
          <button className="auth-primary" type="submit" disabled={loading}>
            {loading ? <><LoaderCircle className="auth-spinner" size={18} aria-hidden="true" />{register ? 'Đang tạo tài khoản…' : 'Đang đăng nhập…'}</>
              : <>{register ? 'Tạo tài khoản' : 'Đăng nhập'}<ArrowRight className="auth-submit-arrow" size={18} aria-hidden="true" /></>}
          </button>
          <div className="auth-feedback">
            {error && <p id="auth-entry-error" role="alert"><CircleAlert size={16} aria-hidden="true" />{error}</p>}
          </div>
        </form>
        {onRegisterCustomer && <p className="auth-account">
          {!register && 'Bạn là khách hàng? '}
          <button className="auth-switch" type="button" disabled={loading} onClick={switchMode}>
            {register ? 'Quay lại đăng nhập' : 'Đăng ký tại đây'}
          </button>
        </p>}
      </div>
      <footer className="auth-entry-footer">
        <span>Phiên bản {packageInfo.version}</span>
        <div>
          <button type="button" onClick={() => setTopic('support')}>Hỗ trợ</button>
          <button type="button" onClick={() => setTopic('privacy')}>Bảo mật đăng nhập</button>
        </div>
      </footer>
    </section>
    <dialog ref={dialog} className="auth-info" aria-labelledby="auth-info-title" onClose={() => setTopic(null)}>
      <header>
        <h2 id="auth-info-title">{info[topic]?.title}</h2>
        <button type="button" aria-label="Đóng" onClick={() => dialog.current.close()}><X size={20} aria-hidden="true" /></button>
      </header>
      <p>{info[topic]?.text}</p>
    </dialog>
  </main>;
}
