// The user's picture, or their initials on the brand colour when there is none.
export default function Avatar({ session, size = 36 }) {
  const style = { width: size, height: size, fontSize: Math.round(size * 0.4) };
  if (session.avatar_version) {
    // The version changes with the picture, so a new one is not hidden by the browser cache.
    return <img className="avatar" style={style} src={`/me/avatar?v=${session.avatar_version}`} alt="" />;
  }
  return <span className="avatar" style={style} aria-hidden="true">{initials(session.name || session.email)}</span>;
}

function initials(text) {
  const words = text.split("@")[0].split(/[\s._-]+/).filter(Boolean);
  const letters = words.length > 1 ? [words[0], words[words.length - 1]] : words;
  return letters.map((w) => [...w][0]).join("").toUpperCase() || "?";
}
