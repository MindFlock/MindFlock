/** The ProgressLine sheet (progress-line.html): each sample route drawn as
 * dots, strip and full, one row each, so the three sizes can be checked
 * against each other (same stops, same count) in both themes. A dev page,
 * not part of the bundle. */
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "../../styles/index.css";
import { Button } from "../ui/Button";
import { ProgressLine } from "./ProgressLine";
import { FAILED, SAMPLES, SAVED } from "./progressLineFixtures";

const CSS = `
  #sheet { width: 100%; }
  body { display: block; height: auto; margin: 0; background: var(--bg); color: var(--text); font: var(--fs-md)/1.4 Inter, system-ui, sans-serif; }
  .pls { width: 100%; box-sizing: border-box; padding: var(--s5) var(--s6); display: grid; gap: var(--s5); max-width: 1100px; }
  .pls h1 { font-size: var(--fs-xl); font-weight: 600; margin: 0; }
  .pls h2 { font-size: var(--fs-sm); font-weight: 600; color: var(--muted); margin: 0 0 var(--s2); }
  .pls-row { display: grid; grid-template-columns: 120px 340px minmax(0, 1fr); gap: var(--s4); align-items: start; padding-bottom: var(--s4); border-bottom: 1px solid var(--hair); }
  .pls-cell { display: grid; gap: var(--s1); min-width: 0; }
  .pls-k { font-size: var(--fs-micro); color: var(--muted); }
  .pls-log { font: var(--fs-sm)/1.55 var(--mono, ui-monospace, monospace); color: var(--muted); }
  .pls-acts { display: flex; gap: var(--s2); flex-wrap: wrap; }
`;

function Page() {
  const q = new URLSearchParams(location.search);
  const light = q.get("theme") === "light";
  const only = q.get("only");
  const [log, setLog] = useState("Click a stop on a full line.");
  useEffect(() => {
    document.documentElement.classList.toggle("light", light);
  }, [light]);
  const say = (what: string) => (stepId: string) => setLog(what + " " + stepId);
  const samples = only !== null ? SAMPLES.filter((_, i) => String(i) === only) : SAMPLES;
  return (
    <div className="pls">
      <style>{CSS}</style>
      <h1>The progress line · {light ? "light" : "dark"}</h1>
      <div className="pls-log">{log}</div>
      {samples.map(({ label, flight }) => (
        <section key={flight.id}>
          <h2>{label}</h2>
          <div className="pls-row">
            <div className="pls-cell">
              <span className="pls-k">dots</span>
              <ProgressLine size="dots" flight={flight} />
            </div>
            <div className="pls-cell">
              <span className="pls-k">strip</span>
              <ProgressLine size="strip" flight={flight} />
            </div>
            <div className="pls-cell">
              <span className="pls-k">full</span>
              <ProgressLine
                size="full"
                flight={flight}
                onRunAgain={say("Run it again")}
                onSkip={say("Skip this stop")}
                onJump={say("Jump here")}
                onOpenCanvas={() => setLog("Open on the canvas")}
                cardSlot={
                  flight === FAILED ? (
                    <div className="pls-acts">
                      <Button variant="primary" size="sm">
                        Please fix it
                      </Button>
                      <Button size="sm">Run it again</Button>
                      <Button size="sm">Skip this stop</Button>
                      <Button size="sm">Stop here…</Button>
                    </div>
                  ) : undefined
                }
              />
            </div>
          </div>
        </section>
      ))}
      {only === null && (
        <section>
          <h2>A saved route (the editor's preview)</h2>
          <div className="pls-row">
            <div className="pls-cell">
              <ProgressLine size="dots" plan={SAVED} />
            </div>
            <div className="pls-cell">
              <ProgressLine size="strip" plan={SAVED} />
            </div>
            <div className="pls-cell">
              <ProgressLine size="full" plan={SAVED} />
            </div>
          </div>
        </section>
      )}
    </div>
  );
}

createRoot(document.getElementById("sheet")!).render(<Page />);
