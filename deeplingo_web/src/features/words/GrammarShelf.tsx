import { useState, type CSSProperties, type ReactNode } from "react";
import { Mascot } from "../../design/Mascot";
import { T, useT } from "../../i18n/i18n";
import { GrammarQuestion, useGrammarPractice, type GrammarCatalog } from "../learningSession/GrammarReview";

type Point = GrammarCatalog["points"][number];

const tried = (point: Point) => point.correct_count + point.incorrect_count;

// The notebook's Grammar tab, laid out like the shelf: the level and progress on the left, the grammar
// points grouped by topic on the right. A point's lesson and the practice both open in the right column;
// the server grades every answer.
export function GrammarShelf({ toggle }: { toggle: ReactNode }) {
  const t = useT();
  const practice = useGrammarPractice("notebook");
  const { catalog, level, setLevel, batch, start, leave, practised } = practice;
  const [open, setOpen] = useState<Point | null>(null);
  const data = catalog.data;
  const points = data?.points ?? [];
  const correct = points.reduce((sum, point) => sum + point.correct_count, 0);
  const wrong = points.reduce((sum, point) => sum + point.incorrect_count, 0);
  const share = points.length ? practised / points.length : 0;
  const practising = batch ? points.find(point => batch.questions.every(question => question.grammar_key === point.key)) : undefined;

  function practise(point?: Point) {
    setOpen(null);
    start.mutate(point?.key);
  }
  function backToPoints() {
    leave();
    setOpen(null);
  }

  const back = <button type="button" className="shelf-more" onClick={backToPoints}><T>Back to grammar points</T></button>;

  return <div className="shelf-grid">
    <div className="shelf-col">
      {toggle}
      <section className="shelf-card gram-summary" aria-labelledby="gram-title">
        <div className="shelf-chart-head">
          <h2 id="gram-title" className="shelf-chart-title"><T>Grammar</T>{level ? <> <em>{level}</em></> : null}</h2>
        </div>
        {data?.levels.length ? <div className="gram-levels" role="group" aria-label={t("Level")}>
          {data.levels.map(value => <button key={value} type="button" aria-pressed={level === value} onClick={() => { backToPoints(); setLevel(value); }}>{value}</button>)}
        </div> : null}
        <div className="shelf-donut">
          <div className="shelf-ring" style={{ background: `conic-gradient(var(--blue-strong) 0 ${share * 360}deg, var(--nb-tile) ${share * 360}deg 360deg)` }}>
            <div>{practised}/{points.length}<small><T>points</T></small></div>
          </div>
          <div className="shelf-legend">
            <div><b data-tone="can-use">{correct}</b>{t("Correct answers")}</div>
            <div><b data-tone="learning">{wrong}</b>{t("Wrong answers")}</div>
            <div><b data-tone="known">{points.length - practised}</b>{t("Not practised yet")}</div>
          </div>
        </div>
        <button type="button" className="shelf-due" disabled={!points.length || start.isPending} onClick={() => practise()}>
          <T>Practise now</T>
          <Mascot state="happy" />
        </button>
        {start.isError ? <p className="error" role="alert"><T>The questions could not be loaded. Please try again.</T></p> : null}
      </section>
    </div>

    <div className="shelf-col">
      {catalog.isPending ? <p role="status"><T>Loading…</T></p> : null}
      {catalog.isError ? <div role="alert" className="shelf-card">
        <p className="error"><T>The practice could not be loaded.</T></p>
        <button type="button" className="nb-btn" onClick={() => void catalog.refetch()}><T>Retry</T></button>
      </div> : null}
      {data && data.levels.length === 0 ? <div className="shelf-card shelf-empty"><Mascot state="listen" /><p><T>Content for your language is being prepared.</T></p></div> : null}

      {batch ? <section className="shelf-card shelf-sec gram-practice" aria-label={t("Grammar review")}>
        <div className="shelf-sec-head">
          <h2 className="shelf-title">{practising ? practising.title : <><T>Practice</T> · {level}</>}</h2>
          {back}
        </div>
        <GrammarQuestion practice={practice} leaveButton={false} />
      </section> : open ? <section className="shelf-card shelf-sec gram-lesson" aria-labelledby="gram-lesson-title">
        <div className="shelf-sec-head">
          <h2 id="gram-lesson-title" className="shelf-title">{open.title}</h2>
          {back}
        </div>
        {open.lesson ? <>
          <p>{open.lesson.summary}</p>
          <h3><T>Rules</T></h3>
          <ul>{open.lesson.rules.map(rule => <li key={rule}>{rule}</li>)}</ul>
          <h3><T>Examples</T></h3>
          <ul className="gram-examples">{open.lesson.examples.map(example => <li key={example.text}><b>{example.text}</b><span>{example.meaning}</span></li>)}</ul>
          {open.lesson.mistakes?.length ? <>
            <h3><T>Common mistakes</T></h3>
            <ul>{open.lesson.mistakes.map(mistake => <li key={mistake.wrong}><s>{mistake.wrong}</s> → <strong>{mistake.right}</strong> <span className="shelf-muted">{mistake.why}</span></li>)}</ul>
          </> : null}
        </> : <p className="shelf-muted"><T>This point has no lesson yet.</T></p>}
        <div><button type="button" className="nb-btn main" disabled={start.isPending} onClick={() => practise(open)}><T>Practise this point</T></button></div>
      </section> : (data?.topics ?? []).map(topic => {
        const inTopic = points.filter(point => point.topic_key === topic.key);
        if (!inTopic.length) return null;
        return <section key={topic.key} className="shelf-card shelf-sec" aria-labelledby={`gram-${topic.key}`}>
          <div className="shelf-sec-head">
            <h2 id={`gram-${topic.key}`} className="shelf-title">{topic.title}</h2>
            <span className="gram-count">{inTopic.filter(point => tried(point) > 0).length}/{inTopic.length}</span>
          </div>
          <ul className="gram-tiles">
            {inTopic.map(point => <li key={point.key}>
              <button type="button" className={`shelf-tile gram-tile${tried(point) ? " done" : ""}`} onClick={() => setOpen(point)}>
                <strong>{point.title}</strong>
                <small>{tried(point) ? t("{correct} correct, {wrong} wrong", { correct: point.correct_count, wrong: point.incorrect_count }) : t("Not practised yet")}</small>
                <i aria-hidden="true" style={{ "--gram-right": tried(point) ? point.correct_count / tried(point) : 0 } as CSSProperties} />
              </button>
            </li>)}
          </ul>
        </section>;
      })}
    </div>
  </div>;
}
