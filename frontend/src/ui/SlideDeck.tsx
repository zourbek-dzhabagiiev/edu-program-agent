import type { Slide } from '../domain/types';

const LABELS: Record<string, string> = { summary: 'Итоги', question: 'Вопрос для обсуждения' };

/** Макет повторяет правила выгрузки .pptx: backend/app/export/pptx.py, _content_slide. */
function layoutOf(s: Slide, variant: number): string {
  if (s.kind === 'question' || s.kind === 'summary') return s.kind;
  if (s.kind === 'code' && s.code.trim()) return 'code';
  if (variant % 3 === 1) return 'split';
  const short = s.bullets.every((b) => b.length <= 90);
  return variant % 3 === 2 && s.bullets.length >= 3 && s.bullets.length <= 5 && short ? 'steps' : 'cards';
}

export function SlideDeck({ slides }: { slides: Slide[] }) {
  return (
    <ol className="deck">
      {slides.map((s, i) => {
        const layout = layoutOf(s, slides.slice(0, i).filter((x) => x.kind === 'content').length);
        const columns = s.bullets.length === 4 ? 2 : Math.min(s.bullets.length, 3);
        return (
          <li key={i} className="deck__item">
            <div className={`slide slide--${layout}`}>
              <div className="slide__head">
                {LABELS[s.kind] && <p className="slide__label">{LABELS[s.kind]}</p>}
                <p className="slide__title">{s.title}</p>
              </div>
              {s.code && <pre className="slide__code">{s.code}</pre>}
              {s.bullets.length > 0 && (
                <ul className="slide__points" style={{ '--cols': columns } as React.CSSProperties}>
                  {s.bullets.map((b, k) => (
                    <li key={k}>
                      <span className="slide__dot" aria-hidden="true">
                        {layout === 'summary' ? '✓' : k + 1}
                      </span>
                      <span>{b}</span>
                    </li>
                  ))}
                </ul>
              )}
              <span className="slide__num">
                {i + 1} / {slides.length}
              </span>
            </div>
            {s.notes && <p className="t-caption t-secondary">Заметки докладчика: {s.notes}</p>}
          </li>
        );
      })}
    </ol>
  );
}
