// The launch screen, while the server is asked who is logged in. The same drawing as in index.html, which
// shows it (and has its style) before this code is downloaded: nothing moves when React takes over.
export default function Launch() {
  return (
    <div className="launch" role="status" aria-label="FlightWise is loading">
      <svg aria-hidden="true" viewBox="0 0 32 32">
        <defs><linearGradient id="fw" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#3a74c8"/><stop offset="1" stopColor="#102a4c"/></linearGradient></defs>
        <rect width="32" height="32" rx="7.2" fill="url(#fw)"/>
        <g fill="#fff" transform="translate(3.975 4.456) scale(0.74)">
        <path d="M15.2 27C11.6 24.4 7.4 23.6 2.5 24.2V10.4C7.4 9.8 11.6 10.9 15.2 13.8Z"/>
        <path d="M16.8 13.6C20.9 9.7 25.2 6.6 30 4.2C29 8.4 25.3 12.4 16.8 17.4Z"/>
        <path d="M16.8 19.3C21.1 16.1 25.4 14 29.6 12.9C28.3 16.4 24.1 19.5 16.8 22.6Z"/>
        <path d="M16.8 24.6C20.5 22.6 24.4 21.6 28.4 21.4C26.6 24.4 22.6 26.4 16.8 27Z"/>
        </g>
      </svg>
      <span className="launch-line" />
    </div>
  );
}
