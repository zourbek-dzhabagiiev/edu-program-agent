import { useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../api';
import { Button, Field } from '../ui/kit';
import { PageShell } from './Layout';

export function Login({ onDone }: { onDone: () => void }) {
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!token.trim()) {
      setFailure('Введите ключ доступа.');
      return;
    }
    setBusy(true);
    setFailure(null);
    try {
      await api.login(token.trim());
      onDone();
    } catch (err) {
      setFailure(err instanceof Error ? err.message : 'Не удалось войти.');
      setBusy(false);
    }
  };

  return (
    <PageShell>
      <main className="home home--top">
        <form className="home__col" onSubmit={(e) => void submit(e)}>
          <h1 className="t-h2">Вход</h1>
          <p>Стенд закрыт ключом доступа. Введите ключ, который выдал администратор.</p>
          <Field label="Ключ доступа" type="password" autoComplete="current-password" value={token} error={!!failure}
            onChange={(e) => setToken(e.target.value)} />
          {failure && <p className="err-text" role="alert">{failure}</p>}
          <div>
            <Button variant="primary" type="submit" disabled={busy}>
              Войти
            </Button>
          </div>
        </form>
      </main>
    </PageShell>
  );
}
