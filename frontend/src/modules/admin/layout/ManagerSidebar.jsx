import { useEffect, useRef, useState } from 'react';
import { ClipboardList, History, LayoutDashboard, LibraryBig, MapPin, Menu, PanelLeftClose, PanelLeftOpen, ShieldCheck, Sparkles, Users, X } from 'lucide-react';
import { AccountMenu } from '../../../shared/components/layout/AccountMenu';
import './managerShell.css';

const groups = [
  { name: 'Điều hành', items: [
    { id: 'dashboard', label: 'Tổng quan', icon: LayoutDashboard },
    { id: 'accounts', label: 'Tài khoản', icon: Users },
    { id: 'showrooms', label: 'Showroom', icon: MapPin },
  ] },
  { name: 'Đào tạo', items: [
    { id: 'assignments', label: 'Giao bài', icon: ClipboardList },
    { id: 'reports', label: 'Lịch sử luyện tập', icon: History },
    { id: 'scenarios', label: 'Kịch bản AI', icon: Sparkles },
  ] },
  { name: 'Hệ thống', items: [
    { id: 'knowledge', label: 'Kho tri thức', icon: LibraryBig },
    { id: 'audit', label: 'Kiểm toán', icon: ShieldCheck },
  ] },
];

function ManagerNavigation({ activeTab, onSelect, pendingCount, collapsed = false }) {
  return <nav className="admin-navigation" aria-label="Điều hướng quản lý">
    {groups.map(group => <div className="admin-nav-group" key={group.name}>
      {!collapsed && <h2>{group.name}</h2>}
      {group.items.map(({ id, label, icon: Icon }) => <button key={id} type="button"
        title={collapsed ? label : undefined}
        aria-label={label} aria-current={id === activeTab ? 'page' : undefined}
        onClick={() => onSelect(id)}>
        <Icon size={19} aria-hidden="true" />
        {!collapsed && <span>{label}</span>}
        {id === 'reports' && pendingCount > 0 && <small aria-label={`${pendingCount} bài chờ duyệt`}>{pendingCount}</small>}
      </button>)}
    </div>)}
  </nav>;
}

function Brand({ onClick, compact }) {
  return <button type="button" className="admin-brand" onClick={onClick} aria-label="VinFast AI Sales · Tổng quan">
    <img src="/vinfast-official-logo.png?v=silver" alt="" />
    {!compact && <span><strong>VinFast AI Sales</strong><small>Cổng quản lý</small></span>}
  </button>;
}

export function ManagerLayout({ activeTab, onTabChange, pendingCount, currentUser, notificationButton, onLogout, children }) {
  const [collapsed, setCollapsed] = useState(false);
  const mobile = useRef(null);
  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 861px)');
    const update = () => { if (desktop.matches) mobile.current?.close(); };
    desktop.addEventListener('change', update);
    return () => desktop.removeEventListener('change', update);
  }, []);
  const current = groups.flatMap(group => group.items).find(item => item.id === activeTab);
  const select = id => { mobile.current?.close(); onTabChange(id); };
  return <div className={`manager-app-layout admin-shell${collapsed ? ' is-collapsed' : ''}`}>
    <aside className="admin-sidebar">
      <Brand onClick={() => select('dashboard')} compact={collapsed} />
      <ManagerNavigation activeTab={activeTab} onSelect={select} pendingCount={pendingCount} collapsed={collapsed} />
      <button type="button" className="admin-collapse" onClick={() => setCollapsed(!collapsed)}
        aria-label={collapsed ? 'Mở rộng thanh điều hướng' : 'Thu gọn thanh điều hướng'}
        title={collapsed ? 'Mở rộng thanh điều hướng' : 'Thu gọn thanh điều hướng'}>
        {collapsed ? <PanelLeftOpen size={19} /> : <><PanelLeftClose size={19} /><span>Thu gọn</span></>}
      </button>
    </aside>
    <div className="admin-main">
      <header className="admin-header">
        <div className="admin-header-context">
          <button className="admin-mobile-trigger" type="button" aria-label="Mở menu quản lý"
            onClick={() => mobile.current?.showModal()}><Menu size={22} /></button>
          <nav className="admin-breadcrumb" aria-label="Vị trí hiện tại">
            <span>Cổng quản lý</span><span aria-hidden="true">/</span><strong aria-current="page">{current?.label}</strong>
          </nav>
        </div>
        <div className="admin-header-actions">
          {notificationButton}
          <AccountMenu name={currentUser?.display_name?.trim() || 'Quản lý'} username={currentUser?.username}
            roleLabel="Quản lý" onLogout={onLogout} />
        </div>
      </header>
      <main className="manager-app-content" id="manager-main-content">{children}</main>
    </div>
    <dialog className="admin-mobile-menu" ref={mobile} aria-label="Menu quản lý">
      <div className="admin-mobile-menu-head"><Brand onClick={() => select('dashboard')} />
        <button type="button" aria-label="Đóng menu quản lý" onClick={() => mobile.current?.close()}><X size={20} /></button>
      </div>
      <ManagerNavigation activeTab={activeTab} onSelect={select} pendingCount={pendingCount} />
    </dialog>
  </div>;
}
