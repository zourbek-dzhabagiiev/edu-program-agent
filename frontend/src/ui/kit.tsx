import { useId } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { Dialog as ShDialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, TextareaHTMLAttributes } from 'react';
import { Icon } from './Icon';
import gigaDesktop from '../assets/logo/gigacowork-desktop.svg';
import acrDesktop from '../assets/logo/acr-desktop.svg';
import type { IconName } from './Icon';
import { PROVENANCE_LABELS } from '../domain/types';
import type { Executor, Provenance, StepState } from '../domain/types';
import { plural } from '../domain/plural';

/* ---------- Button ---------- */
interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary';
  size?: 's';
  icon?: IconName;
  block?: boolean;
}
export function Button({ variant = 'secondary', size, icon, block, className = '', children, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      className={`btn btn--${variant}${size ? ` btn--${size}` : ''}${block ? ' btn--block' : ''} ${className}`}
      {...rest}
    >
      {icon && <Icon name={icon} />}
      {children}
    </button>
  );
}

/* ---------- Badge ---------- */
export type BadgeState =
  | 'pending'
  | 'running'
  | 'decision'
  | 'done'
  | 'error'
  | 'source-confirmed'
  | 'source-unconfirmed'
  | 'source-missing';

const BADGE_ICON: Record<BadgeState, IconName> = {
  pending: 'ClockCircleOutline',
  running: 'InProgressOutline',
  decision: 'HandActionOutline',
  done: 'Done',
  error: 'CloseCircleOutline',
  'source-confirmed': 'ShieldDoneOutline',
  'source-unconfirmed': 'AttentionTriangleOutline',
  'source-missing': 'CloseCircleOutline',
};

/** quiet: спокойный вид для списков программ. attention: янтарный акцент для метки «нужно действие» внутри карточки (только для state=decision). */
export function Badge({ state, children, small, quiet, attention }: { state: BadgeState; children: ReactNode; small?: boolean; quiet?: boolean; attention?: boolean }) {
  return (
    <span className={`badge badge--${state}${small ? ' badge--s' : ''}${quiet ? ' badge--quiet' : ''}${attention && state === 'decision' ? ' badge--attention' : ''}`}>
      <Icon name={BADGE_ICON[state]} className={state === 'running' ? 'icon--spin' : ''} />
      {children}
    </span>
  );
}

/* ---------- TrustBadge: откуда взят элемент и чем проверен ---------- */
const TRUST_ICON: Record<Provenance, IconName> = {
  code: 'Code',
  model: 'RobotOutline',
  model_reviewed: 'ShieldDoneOutline',
  methodist: 'ProfileOutline',
  reference: 'DocumentOutline',
  registry: 'ShieldDoneOutline',
};

export function TrustBadge({ provenance }: { provenance: Provenance | undefined }) {
  if (!provenance) return null;
  return (
    <span className="trust">
      <Icon name={TRUST_ICON[provenance]} />
      {PROVENANCE_LABELS[provenance]}
    </span>
  );
}

/** Сводка автопроверки: зелёная галочка без заливки, если всё пройдено, иначе красная рамка. Нажатие ведёт к пунктам. */
export function AutoCheckBanner({ total, failed, targetId }: { total: number; failed: number; targetId: string }) {
  const ok = failed === 0;
  const jump = () => document.getElementById(targetId)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  return (
    <button type="button" className={`autocheck autocheck--${ok ? 'ok' : 'err'}`} onClick={jump}>
      <Icon name={ok ? 'Done' : 'CloseCircleOutline'} />
      {ok ? `Автопроверка: все ${total} ${plural(total, 'пункт', 'пункта', 'пунктов')} пройдены` : `Автопроверка: ${failed} ${plural(failed, 'замечание', 'замечания', 'замечаний')}`}
    </button>
  );
}

/** Спокойный список пройденных и справочных проверок в одной карточке. */
export function CheckList({ items }: { items: { icon: IconName; title: string; body: ReactNode }[] }) {
  return (
    <div className="checks">
      {items.map((it) => (
        <div key={it.title} className="checks__item">
          <span className="checks__icon">
            <Icon name={it.icon} />
          </span>
          <div className="checks__text">
            <p className="t-strong">{it.title}</p>
            <div className="t-secondary">{it.body}</div>
          </div>
        </div>
      ))}
    </div>
  );
}

/* ---------- Note ---------- */
export function Note({
  kind = 'info',
  title,
  children,
  role,
}: {
  kind?: 'info' | 'ok' | 'warn' | 'err';
  title: string;
  children?: ReactNode;
  role?: 'alert' | 'status';
}) {
  const icon: IconName =
    kind === 'ok' ? 'Done' : kind === 'err' ? 'CloseCircleOutline' : kind === 'warn' ? 'HandActionOutline' : 'InfoCircleOutline';
  return (
    <div className={`note note--${kind}`} role={role}>
      <span className="note__icon">
        <Icon name={icon} />
      </span>
      <div className="note__text">
        <p className="note__title">{title}</p>
        {children && <div className="note__body">{children}</div>}
      </div>
    </div>
  );
}

/* ---------- Field ---------- */
interface FieldShared {
  label: string;
  hint?: string;
  required?: boolean;
  error?: boolean;
}
export function Field({
  label,
  hint,
  required,
  error,
  multiline,
  ...rest
}: FieldShared & { multiline?: boolean } & InputHTMLAttributes<HTMLInputElement> &
  TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const id = useId();
  const common = { id, 'aria-invalid': error || undefined, 'aria-describedby': hint ? `${id}-h` : undefined };
  return (
    <div className="field">
      <label className={`field__label${rest.disabled ? ' field__label--disabled' : ''}`} htmlFor={id}>
        {label}
        {required && <span className="field__req"> *</span>}
      </label>
      {multiline ? (
        <textarea className="input input--area" {...common} {...(rest as TextareaHTMLAttributes<HTMLTextAreaElement>)} />
      ) : (
        <input className="input" {...common} {...(rest as InputHTMLAttributes<HTMLInputElement>)} />
      )}
      {hint && (
        <p className="field__hint" id={`${id}-h`}>
          {hint}
        </p>
      )}
    </div>
  );
}

/* ---------- Step (лента шагов) ---------- */
const EXEC_ICON: Record<Executor, IconName> = { human: 'ProfileOutline', model: 'RobotOutline', code: 'Code' };
const EXEC_LABEL: Record<Executor, string> = { human: 'Человек', model: 'Модель', code: 'Код' };
const STATE_ICON: Partial<Record<StepState, IconName>> = {
  running: 'InProgressOutline',
  decision: 'HandActionOutline',
  error: 'Close',
  done: 'Done',
};

export function Step({
  state,
  number,
  title,
  executor,
  detail,
  current,
  viewing,
  last,
  filled,
  onClick,
}: {
  state: StepState;
  number: number;
  title: string;
  executor: Executor;
  detail?: string;
  /** Текущий этап проекта. */
  current: boolean;
  /** Просматриваемый этап: за ним плавно переезжает белая карточка. */
  viewing: boolean;
  /** Последний шаг: линии вниз нет. */
  last?: boolean;
  /** Линия до следующего шага закрашена (этот шаг пройден). */
  filled?: boolean;
  onClick?: () => void;
}) {
  const clickable = !!onClick && state !== 'pending';
  const iconName = STATE_ICON[state];
  const body = (
    <>
      {!last && <span className={`step__seg${filled ? ' step__seg--filled' : ''}`} aria-hidden="true" />}
      <span className="step__rail">
        <span className={`step__dot step__dot--${state}`}>
          <AnimatePresence mode="popLayout" initial={false}>
            <motion.span
              key={state}
              className="step__glyph"
              initial={{ opacity: 0, transform: 'scale(0.5)' }}
              animate={{ opacity: 1, transform: 'scale(1)' }}
              exit={{ opacity: 0, transform: 'scale(0.5)' }}
              transition={{ duration: 0.45, ease: [0.25, 0.1, 0.25, 1] }}
            >
              {iconName ? <Icon name={iconName} className={state === 'running' ? 'icon--spin' : ''} /> : number}
            </motion.span>
          </AnimatePresence>
        </span>
      </span>
      <span className={`step__row${viewing ? ' step__row--viewing' : ''}`}>
        <span className="step__head">
          <span className={`step__title step__title--${state}`}>{title}</span>
          <span className="step__exec">
            <Icon name={EXEC_ICON[executor]} />
            {current && EXEC_LABEL[executor]}
          </span>
        </span>
        {current && detail && <span className="step__detail">{detail}</span>}
      </span>
    </>
  );
  return clickable ? (
    <button type="button" className="step step--btn" onClick={onClick} aria-current={viewing ? 'step' : undefined}>
      {body}
    </button>
  ) : (
    <div className="step" aria-current={viewing ? 'step' : undefined}>
      {body}
    </div>
  );
}

/* ---------- Dialog ---------- */
export function Dialog({
  open,
  title,
  onClose,
  children,
  actions,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  actions: ReactNode;
}) {
  return (
    <ShDialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="sb-dialog" aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription className="sr-only">{title}</DialogDescription>
        </DialogHeader>
        <div className="dialog__body">{children}</div>
        <div className="dialog__actions">{actions}</div>
      </DialogContent>
    </ShDialog>
  );
}

/* ---------- Логотип: GigaCowork и АЦР, компактный вариант шапки ---------- */
export function Logo() {
  return (
    <a className="logo" href="#/" aria-label="Агент для образовательных программ, на главную">
      <img className="logo__giga" src={gigaDesktop} alt="GigaCowork" />
      <span className="logo__div" aria-hidden="true" />
      <img className="logo__acr" src={acrDesktop} alt="Академия цифрового развития" />
    </a>
  );
}
