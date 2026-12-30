// Title, purpose and (optional) actions on one line at the top of an admin page.
export default function PageHead({ page, children }) {
  return (
    <header className="dash-head">
      <div>
        <h1>{page.title}</h1>
        <p>{page.purpose}</p>
      </div>
      {children && <div className="dash-actions">{children}</div>}
    </header>
  );
}
