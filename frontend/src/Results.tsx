import type { Session } from "./types";

function safeUrl(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch {
    return null;
  }
}

export default function Results({ session }: { session: Session }) {
  const plan = session.recommendation;
  const competency = session.competencyReport;
  if (!plan || plan.status !== "COMPLETED" || session.stage !== "COMPLETED" ||
      plan.profileVersion !== session.profileVersion) return null;
  return (
    <section className="results" aria-labelledby="results-title">
      <div className="results-heading">
        <div>
          <p className="eyebrow">03 / YOUR PLAN</p>
          <h3 id="results-title">A path toward {session.selectedDirection}</h3>
          <p className="muted">Your {session.supportFormat?.replaceAll("_", " ").toLowerCase()} · Profile v{plan.profileVersion}</p>
        </div>
        <span className="result-spark" aria-hidden="true">✳</span>
      </div>
      <ol className="roadmap">
        {[...plan.roadmap].sort((a, b) => a.order - b.order).map((step, index) => (
          <li key={`${step.order}-${index}`}>
            <span className="step-number">{String(index + 1).padStart(2, "0")}</span>
            <div>
              <h4>{step.title}</h4>
              <p>{step.description}</p>
              {(step.estimatedEffort || step.skills.length > 0) && <p className="step-meta">
                {step.estimatedEffort}{step.estimatedEffort && step.skills.length > 0 && " · "}{step.skills.join(", ")}
              </p>}
            </div>
          </li>
        ))}
      </ol>
      {plan.rationale && <div className="rationale"><strong>Why this path?</strong><p>{plan.rationale}</p></div>}
      {competency && <div className="report-section">
        <h4>Your competency analysis</h4>
        {competency.declaredSkills.length > 0 && <p className="report-label">Declared skills</p>}
        <ul className="skill-list">{competency.declaredSkills.map((skill, index) => <li key={`${skill.name}-${index}`}>{skill.name}{skill.level && ` · ${skill.level}`} <span>{skill.evidence.replaceAll("_", " ").toLowerCase()}</span></li>)}</ul>
        {competency.transferableSkills.length > 0 && <p className="report-label">Transferable skills</p>}
        <ul className="skill-list">{competency.transferableSkills.map((skill, index) => <li key={`${skill.name}-${index}`}>{skill.name}{skill.level && ` · ${skill.level}`} <span>{skill.evidence.replaceAll("_", " ").toLowerCase()}</span></li>)}</ul>
        {competency.potentialGaps.length > 0 && <>
          <p className="report-label">Potential gaps</p>
          <ul className="gap-list">{competency.potentialGaps.map((gap, index) => <li key={`${gap.skill}-${index}`}><strong>{gap.skill}</strong>{gap.recommendedAction && <p>{gap.recommendedAction}</p>}</li>)}</ul>
        </>}
      </div>}
      {plan.sources.length > 0 && <div className="report-section">
        <h4>Suggested sources</h4>
        <ul className="source-list">{plan.sources.map((source, index) => {
          const url = safeUrl(source.url);
          return <li key={`${source.title}-${index}`}>
            {url ? <a href={url} target="_blank" rel="noopener noreferrer">{source.title}</a> : source.title}
            {" "}<span>({source.verified ? "marked verified by model; not independently verified" : "not verified"})</span>
          </li>;
        })}</ul>
      </div>}
    </section>
  );
}
