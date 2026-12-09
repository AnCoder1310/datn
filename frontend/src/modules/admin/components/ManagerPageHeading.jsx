export function ManagerPageHeading({ icon: Icon, title, titleId, description, children }) {
  return (
    <header className="manager-page-heading">
      <div className="manager-page-heading-main">
        <span className="manager-page-icon"><Icon size={21} aria-hidden="true" /></span>
        <div>
          <h1 id={titleId}>{title}</h1>
          <p>{description}</p>
        </div>
      </div>
      {children && <div className="manager-page-actions">{children}</div>}
    </header>
  );
}
