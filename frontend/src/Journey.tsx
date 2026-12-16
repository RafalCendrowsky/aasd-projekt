import { useState } from "react";
import type { FormEvent } from "react";
import Results from "./Results";
import type { MessageInput, Session, SupportFormat } from "./types";

type Props = {
  session: Session;
  busy: boolean;
  stale: boolean;
  onMessage: (input: MessageInput) => Promise<boolean>;
  onDirection: (direction: string) => Promise<boolean>;
  onFormat: (format: SupportFormat) => Promise<boolean>;
};

const formats: Array<{ value: SupportFormat; label: string; description: string }> = [
  { value: "ROADMAP", label: "Roadmap", description: "A clear sequence of milestones" },
  { value: "STUDY_PLAN", label: "Study plan", description: "A structured learning path" },
  { value: "MATERIAL_LIST", label: "Material list", description: "Ideas for learning resources" },
  { value: "COURSE_RECOMMENDATION", label: "Course recommendation", description: "Ideas for further study" },
];

export default function Journey({ session, busy, stale, onMessage, onDirection, onFormat }: Props) {
  const [target, setTarget] = useState("");
  const [direction, setDirection] = useState("");
  const [message, setMessage] = useState("");
  const disabled = busy || stale;
  const candidates = session.interestReport?.candidateDirections ?? [];
  const planReady = session.recommendation?.status === "COMPLETED" &&
    session.recommendation.profileVersion === session.profileVersion;

  async function submitMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (message.trim() && await onMessage({ message: message.trim() })) setMessage("");
  }

  async function submitTarget(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (target.trim() && await onMessage({
      message: `My target direction is ${target.trim()}.`,
      goalKnown: true,
      targetDirection: target.trim(),
    })) setTarget("");
  }

  async function submitDirection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (direction.trim() && await onDirection(direction.trim())) setDirection("");
  }

  return (
    <section className="panel journey-panel" aria-labelledby="journey-title">
      <div className="section-heading">
        <div>
          <p className="eyebrow">02 / YOUR JOURNEY</p>
          <h2 id="journey-title">Find your next step</h2>
        </div>
        <span className="stage">{session.stage.replaceAll("_", " ").toLowerCase()}</span>
      </div>
      {stale && <div className="notice warning">
        <strong>Your profile has changed.</strong> Previous results may be out of date.
        <button className="text-button" disabled={busy} onClick={() => void onMessage({ message: "" })}>Refresh analysis</button>
      </div>}
      {session.stage === "FAILED" && !stale && <div className="notice error" role="alert">
        <strong>We could not complete this step.</strong> {session.lastError}
        <button className="text-button" disabled={busy} onClick={() => void onMessage({ message: "" })}>Try again</button>
      </div>}
      {!stale && session.stage === "AWAITING_CLARIFICATION" && session.pendingQuestions.length > 0 && <div className="notice info">
        <strong>A little more information</strong>
        <ul>{session.pendingQuestions.map((question) => <li key={question}>{question}</li>)}</ul>
        <p>Update your profile or use the controls below to continue.</p>
      </div>}
      {!stale && (session.stage === "INTAKE" || session.stage === "AWAITING_CLARIFICATION") && (
        <div className="choice-block">
          <h3>Where would you like to start?</h3>
          <p className="muted">Explore possibilities, or tell us a direction you already have in mind.</p>
          <button className="button primary" disabled={disabled} onClick={() => void onMessage({ message: "I want to explore career options.", goalKnown: false })}>
            Explore career options <span aria-hidden="true">→</span>
          </button>
          <form className="inline-form" onSubmit={submitTarget}>
            <label htmlFor="target-direction">I already know my direction</label>
            <div className="input-row">
              <input id="target-direction" disabled={busy} value={target} onChange={(event) => setTarget(event.target.value)} placeholder="e.g. Data engineering" />
              <button className="button secondary" disabled={disabled || !target.trim()}>Continue</button>
            </div>
          </form>
        </div>
      )}
      {!stale && session.stage === "AWAITING_DIRECTION" && (
        <div className="choice-block">
          <h3>Choose a direction</h3>
          <p className="muted">Pick an idea below or enter your own.</p>
          <div className="candidate-list">
            {candidates.map((candidate) => (
              <button className="candidate" key={candidate.name} disabled={disabled} onClick={() => void onDirection(candidate.name)}>
                <span><strong>{candidate.name}</strong><small>{candidate.explanation}</small></span><span aria-hidden="true">↗</span>
              </button>
            ))}
          </div>
          <form onSubmit={submitDirection} className="inline-form">
            <label htmlFor="custom-direction">Or choose another direction</label>
            <div className="input-row">
              <input id="custom-direction" disabled={busy} value={direction} onChange={(event) => setDirection(event.target.value)} placeholder="Your direction" />
              <button className="button secondary" disabled={disabled || !direction.trim()}>Select</button>
            </div>
          </form>
        </div>
      )}
      {!stale && session.stage === "AWAITING_FORMAT" && (
        <div className="choice-block">
          <h3>How would you like support?</h3>
          <p className="muted">For <strong>{session.selectedDirection}</strong>, choose the format that works for you.</p>
          <div className="format-grid">
            {formats.map((format) => (
              <button className="format-card" key={format.value} disabled={disabled} onClick={() => void onFormat(format.value)}>
                <strong>{format.label}</strong><small>{format.description}</small>
              </button>
            ))}
          </div>
        </div>
      )}
      {!stale && session.stage === "COMPLETED" && planReady && <>
        <div className="notice success"><strong>Your plan is ready.</strong> Explore the results below.</div>
        <Results session={session} />
        <details className="change-direction">
          <summary>Explore a different direction</summary>
          <p className="muted">Start discovery again, or enter a new target.</p>
          <button className="button secondary" disabled={disabled} onClick={() => void onMessage({ message: "I want to explore career options.", goalKnown: false })}>Explore career options</button>
          <form onSubmit={submitTarget} className="inline-form">
            <label htmlFor="target-direction">New target direction</label>
            <div className="input-row">
              <input id="target-direction" disabled={busy} value={target} onChange={(event) => setTarget(event.target.value)} />
              <button className="button secondary" disabled={disabled || !target.trim()}>Change direction</button>
            </div>
          </form>
        </details>
      </>}
      {!stale && session.stage === "COMPLETED" && !planReady && <div className="notice warning" role="alert">
        The saved plan is missing or out of date.
        <button className="text-button" disabled={busy} onClick={() => void onMessage({ message: "" })}>Refresh analysis</button>
      </div>}
      <details className="conversation">
        <summary>Conversation {session.conversation.length > 0 && `(${session.conversation.length})`}</summary>
        {session.conversation.length === 0 && <p className="muted">Your conversation will appear here.</p>}
        {session.conversation.length > 0 && <p className="hint">This is a historical record; earlier recommendations may be out of date.</p>}
        <ol className="messages">
          {session.conversation.map((turn, index) => (
            <li className={turn.role === "user" ? "message user" : "message assistant"} key={`${turn.createdAt}-${index}`}>
              <strong>{turn.role === "user" ? "You" : "SkillPath"}</strong>
              <p>{turn.content}</p>
            </li>
          ))}
        </ol>
        <form onSubmit={submitMessage}>
          <label htmlFor="message">Add a message</label>
          <div className="input-row">
            <input id="message" disabled={busy} value={message} onChange={(event) => setMessage(event.target.value)} placeholder="Tell us more..." />
            <button className="button secondary" disabled={disabled || !message.trim()}>Send</button>
          </div>
        </form>
      </details>
    </section>
  );
}
