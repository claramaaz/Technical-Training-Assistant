import { LogoMark, Wordmark } from "../Logo.jsx";
import ThemeToggle from "../ThemeToggle.jsx";
import FlightScene from "./FlightScene.jsx";
import "./public.css";

// Public landing page (Clara's design brief: short landing + ONE login page; no sign-up, because
// accounts and roles are created by an Admin with ingestion/create_user.py).
export default function Landing() {
  return (
    <div className="public">
      <div className="hero-stage">
        <FlightScene />
        <header className="public-top">
          <Wordmark />
          <div className="public-actions">
            <ThemeToggle />
            <a className="btn" href="#/login">Log in</a>
          </div>
        </header>

        <main className="hero">
          <div className="hero-copy">
            <h1>Ask the handbook. Get&nbsp;the&nbsp;diagram.</h1>
            <p className="hero-lead">
              FlightWise answers technical questions from the FAA training handbooks with the
              explanation, the actual figure and the handbook page it comes from, so you can always
              check the original.
            </p>
            <a className="btn hero-cta" href="#/login">Log in to ask a question</a>
            <p className="hero-note">Accounts are created by your instructor.</p>
          </div>
        </main>
      </div>

      <section className="facts" aria-label="What FlightWise does">
        <div>
          <h2>The real figure</h2>
          <p>The diagram is cut from the handbook page itself, with its own caption, never redrawn or described.</p>
        </div>
        <div>
          <h2>Every sentence cited</h2>
          <p>Each sentence of an answer links to the passage it comes from, with the handbook and printed page.</p>
        </div>
        <div>
          <h2>Built for a phone</h2>
          <p>The text arrives first and the figures follow, so it stays usable on a slow connection.</p>
        </div>
      </section>

      <footer className="public-foot">
        <LogoMark size={20} />
        <p>
          A training tool: answers are not operational aviation guidance. FAA handbooks are public-domain
          works of the United States Government. ESIB, Université Saint-Joseph, project P7.
        </p>
      </footer>
    </div>
  );
}
