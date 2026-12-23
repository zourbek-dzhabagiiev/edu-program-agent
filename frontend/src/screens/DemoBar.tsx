import { Button } from '../ui/kit';

const REPO_URL = import.meta.env.VITE_REPO_URL;

export function DemoBar({ onReset }: { onReset: () => void }) {
  return (
    <div className="demobar">
      <p>Демо на записанном результате агента. Модель не вызывается.</p>
      {REPO_URL && (
        <a href={REPO_URL} target="_blank" rel="noreferrer">
          Репозиторий
        </a>
      )}
      <Button size="s" onClick={onReset}>
        Начать заново
      </Button>
    </div>
  );
}
