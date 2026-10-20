import raw from './icons.json';

const icons = raw.icons as Record<string, string>;

export type IconName = keyof typeof raw.icons;

// Спиннер: дуга на светлом кольце, вращается (см. .icon--spin в base.css)
export function Icon({ name, className }: { name: IconName; className?: string }) {
  if (name === 'InProgressOutline') {
    return (
      <svg className={`icon icon--spinner${className ? ` ${className}` : ''}`} width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
        <circle cx="8" cy="8" r="6.25" stroke="var(--color-border-default)" strokeWidth="1.5" />
        <path className="icon__arc" d="M8 1.75a6.25 6.25 0 0 1 6.25 6.25" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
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
