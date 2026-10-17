import raw from './icons.json';

const icons = raw.icons as Record<string, string>;

export type IconName = keyof typeof raw.icons;

// Кольцо и три точки: точки пульсируют по очереди (см. .icon--spin в base.css)
const PROGRESS = {
  ring: 'M8 1C11.866 1 15 4.13401 15 8C15 11.866 11.866 15 8 15C4.13401 15 1 11.866 1 8C1 4.13401 4.13401 1 8 1ZM8 2C4.68629 2 2 4.68629 2 8C2 11.3137 4.68629 14 8 14C11.3137 14 14 11.3137 14 8C14 4.68629 11.3137 2 8 2Z',
  dots: [
    { cx: 4, r: 1 },
    { cx: 7, r: 1 },
    { cx: 11, r: 2 },
  ],
};

export function Icon({ name, className }: { name: IconName; className?: string }) {
  if (name === 'InProgressOutline') {
    return (
      <svg className={`icon${className ? ` ${className}` : ''}`} width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
        <path d={PROGRESS.ring} />
        {PROGRESS.dots.map((d, i) => (
          <circle key={i} className="icon__dot" cx={d.cx} cy="8" r={d.r} style={{ animationDelay: `${i * 0.25}s` }} />
        ))}
      </svg>
    );
  }
  return (
    <svg
      className={`icon${className ? ` ${className}` : ''}`}
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="currentColor"
      aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: icons[name] ?? '' }}
    />
  );
}
