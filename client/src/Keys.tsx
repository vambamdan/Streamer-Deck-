// The user's own keys: pages of buttons that each run a list of steps, and the editor to make them.

import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { catalogue, describe, type Group } from "./catalogue.ts";
import { Gestures } from "./gesture.ts";
import type { Taps } from "./Mixer.tsx";
import { HoldButton } from "./ShowBar.tsx";
import type { DeckKey, DeckState, Gesture, KeyColor, Press } from "./state.ts";

const COLORS: KeyColor[] = ["plain", "gold", "red", "green", "blue", "purple"];
const ICONS = ["", "🎬", "🎤", "🔇", "🔊", "🎵", "🎮", "📷", "🔍", "🔥", "💀", "📉", "💼", "☕", "🚽", "👋", "🎉", "⏱️", "⚡", "❤️", "😂", "🚨", "🤝", "💰"];
const GESTURES: [Gesture, string][] = [["tap", "Tap"], ["double", "Double tap"], ["hold", "Hold"]];
const ORDERS: [Press["order"], string][] = [["all", "All, in order"], ["turns", "Take turns"], ["random", "One at random"]];
const WAITS = [0, 250, 500, 1000, 2000, 3000, 5000, 10000, 30000];
const PAGE_KEY = "deck-key-page";

interface Props {
  state: DeckState;
  online: boolean;
  taps: Taps;
}

function columnsFor(count: number): number {
  if (window.innerWidth < 500) return 3;
  const wide = window.innerWidth > window.innerHeight;
  const most = wide ? 9 : 6;
  return Math.min(most, Math.max(wide ? 5 : 4, Math.ceil(Math.sqrt(count * (wide ? 2 : 1)))));
}

export function Keys({ state, online, taps }: Props) {
  const { pages, running, problem } = state.keys;
  const [chosen, setChosen] = useState(() => sessionStorage.getItem(PAGE_KEY));
  const [editing, setEditing] = useState(false);
  const [open, setOpen] = useState<DeckKey | null>(null);
  const [naming, setNaming] = useState<{ page: string | null; name: string } | null>(null);
  const page = pages.find((p) => p.id === chosen) ?? pages[0];

  // A step can fail long after its key was tapped.
  const seen = useRef(problem?.n ?? 0);
  useEffect(() => {
    if (problem && problem.n !== seen.current) taps.fail(`key:${problem.key}`, problem.error);
    seen.current = problem?.n ?? 0;
  }, [problem]);

  if (!page) return <p className="empty">Your keys can't be read. Look at data/keys.json on the PC.</p>;

  const choose = (id: string) => {
    setChosen(id);
    sessionStorage.setItem(PAGE_KEY, id);
  };
  const blank: DeckKey = { id: null, name: "", icon: "", color: "plain", tap: null, double: null, hold: null };
  const count = page.keys.length + (editing ? 1 : 0);

  return (
    <div className={`keys${online ? "" : " dim"}`}>
      <div className="choice" role="group" aria-label="Pages of keys">
        {(pages.length > 1 || editing) && pages.map(({ id, name }) => (
          <button key={id} className={`chip${id === page.id ? " chosen" : ""}`} aria-pressed={id === page.id} onClick={() => choose(id)}>{name}</button>
        ))}
        {editing && (
          <>
            <button className={`chip${taps.mark("page:new")}`} disabled={!online} onClick={() => setNaming({ page: null, name: "" })}>+ Page</button>
            <button className="chip" disabled={!online} onClick={() => setNaming({ page: page.id, name: page.name })}>Rename</button>
            {pages.length > 1 && page.keys.length === 0 && (
              <button className="chip" disabled={!online} onClick={() => taps.tap("page:delete", "page.delete", { page: page.id })}>Remove page</button>
            )}
          </>
        )}
        <button className={`chip edit${editing ? " chosen" : ""}`} aria-pressed={editing} onClick={() => setEditing(!editing)}>{editing ? "Done" : "Edit keys"}</button>
      </div>
      {count === 0 ? (
        <p className="empty">No keys yet. Tap "Edit keys", then the plus, to make your first one.</p>
      ) : (
        <div className="keypad" style={{ "--columns": columnsFor(count) } as CSSProperties}>
          {page.keys.map((key) => (
            <KeyButton key={key.id} item={key} online={online} busy={online && running.includes(key.id!)} mark={taps.mark(`key:${key.id}`)} editing={editing}
              onEdit={() => setOpen(key)} onPress={(how) => taps.tap(`key:${key.id}`, "key.press", { key: key.id, how })} />
          ))}
          {editing && page.keys.length < 36 && (
            <button className="key new" aria-label="New key" disabled={!online} onClick={() => setOpen(blank)}><span className="icon">+</span></button>
          )}
        </div>
      )}
      {open && (
        <Editor
          first={open} state={state} online={online}
          onClose={() => setOpen(null)}
          onSave={(key) => {
            taps.tap(`key:${key.id}`, "key.save", { page: page.id, key });
            setOpen(null);
          }}
          onDelete={() => {
            taps.tap("key:delete", "key.delete", { key: open.id });
            setOpen(null);
          }}
          onMove={(by) => taps.tap(`key:${open.id}`, "key.move", { key: open.id, by })}
        />
      )}
      {naming && (
        <Dialog title={naming.page ? "Rename this page" : "New page"} onClose={() => setNaming(null)} actions={
          <button className="chip main" disabled={!online || !naming.name.trim()} onClick={() => {
            taps.tap("page:new", "page.save", { page: naming.page, name: naming.name.trim() });
            setNaming(null);
          }}>Save</button>
        }>
          <input className="text" aria-label="Name" maxLength={24} value={naming.name} onChange={(event) => setNaming({ ...naming, name: event.target.value })} />
        </Dialog>
      )}
    </div>
  );
}

function KeyButton({ item, online, busy, mark, editing, onEdit, onPress }: {
  item: DeckKey;
  online: boolean;
  busy: boolean;
  mark: string;
  editing: boolean;
  onEdit: () => void;
  onPress: (how: Gesture) => void;
}) {
  const latest = useRef({ item, onPress });
  latest.current = { item, onPress };
  const [gestures] = useState(() => new Gestures(
    () => {
      const { tap, double, hold } = latest.current.item;
      return { tap: tap !== null, double: double !== null, hold: hold !== null };
    },
    (how) => latest.current.onPress(how),
  ));
  useEffect(() => () => gestures.dispose(), [gestures]);
  const extra = [item.double && "2×", item.hold && "hold"].filter(Boolean).join(" · ");
  return (
    <button
      className={`key ${item.color}${busy ? " busy" : ""}${editing ? " editing" : ""}${mark}`}
      disabled={!online}
      onPointerDown={(event) => event.button === 0 && !editing && gestures.press()}
      onPointerUp={() => !editing && gestures.release()}
      onPointerCancel={() => gestures.cancel()}
      onPointerLeave={() => gestures.cancel()}
      onContextMenu={(event) => event.preventDefault()}
      onClick={(event) => {
        if (editing) onEdit();
        else if (event.detail === 0) onPress(item.tap ? "tap" : item.double ? "double" : "hold"); // keyboard
      }}
    >
      {item.icon && <span className="icon" aria-hidden="true">{item.icon}</span>}
      <span className="name">{item.name}</span>
      <span className="extra">{busy ? "Tap to stop" : extra}</span>
    </button>
  );
}

function Dialog({ title, onClose, actions, children }: { title: string; onClose: () => void; actions: ReactNode; children: ReactNode }) {
  return (
    <div className="picker" role="dialog" aria-modal="true" aria-label={title}>
      <div className="panel">
        <h2>{title}</h2>
        {children}
        <div className="actions">
          <button className="chip" onClick={onClose}>Cancel</button>
          {actions}
        </div>
      </div>
    </div>
  );
}

function Editor({ first, state, online, onClose, onSave, onDelete, onMove }: {
  first: DeckKey;
  state: DeckState;
  online: boolean;
  onClose: () => void;
  onSave: (key: DeckKey) => void;
  onDelete: () => void;
  onMove: (by: number) => void;
}) {
  const [key, setKey] = useState(first);
  const [how, setHow] = useState<Gesture>(() => GESTURES.find(([gesture]) => first[gesture])?.[0] ?? "tap");
  const [adding, setAdding] = useState(false);
  const groups = catalogue(state);
  const press = key[how];
  const steps = press?.steps ?? [];
  const setPress = (change: Partial<Press>) => {
    const next = { order: press?.order ?? "all", steps, ...change };
    setKey({ ...key, [how]: next.steps.length > 0 ? next : null });
  };
  const ready = key.name.trim() !== "" && GESTURES.some(([gesture]) => key[gesture]);

  if (adding) {
    return <StepPicker groups={groups} onClose={() => setAdding(false)} onPick={(step) => {
      setPress({ steps: [...steps, step] });
      setAdding(false);
    }} />;
  }
  return (
    <Dialog title={first.id ? "Change this key" : "New key"} onClose={onClose} actions={
      <button className="chip main" disabled={!online || !ready} onClick={() => onSave({ ...key, name: key.name.trim() })}>Save</button>
    }>
      <div className="editor">
        <div className="look">
          <input className="text" aria-label="Name" placeholder="Name" maxLength={24} value={key.name} onChange={(event) => setKey({ ...key, name: event.target.value })} />
          <div className="colors" role="group" aria-label="Color">
            {COLORS.map((color) => (
              <button key={color} className={`swatch ${color}${key.color === color ? " chosen" : ""}`} aria-label={color} aria-pressed={key.color === color} onClick={() => setKey({ ...key, color })} />
            ))}
          </div>
          <div className="icons" role="group" aria-label="Icon">
            {ICONS.map((icon) => (
              <button key={icon} className={`chip${key.icon === icon ? " chosen" : ""}`} aria-label={icon || "No icon"} aria-pressed={key.icon === icon} onClick={() => setKey({ ...key, icon })}>{icon || "–"}</button>
            ))}
          </div>
        </div>
        <div className="choice" role="group" aria-label="Kind of press">
          {GESTURES.map(([gesture, label]) => (
            <button key={gesture} className={`chip${how === gesture ? " chosen" : ""}`} aria-pressed={how === gesture} onClick={() => setHow(gesture)}>
              {label}{key[gesture] ? ` (${key[gesture]!.steps.length})` : ""}
            </button>
          ))}
        </div>
        <ol className="steps">
          {steps.map((step, index) => (
            <li key={index}>
              <select aria-label="Wait before this step" value={step.wait_ms} onChange={(event) => setPress({ steps: steps.map((s, i) => (i === index ? { ...s, wait_ms: Number(event.target.value) } : s)) })}>
                {[...new Set([...WAITS, step.wait_ms])].sort((a, b) => a - b).map((ms) => <option key={ms} value={ms}>{ms ? `wait ${ms / 1000} s` : "at once"}</option>)}
              </select>
              <span>{describe(step, groups)}</span>
              <button className="chip" aria-label="Earlier" disabled={index === 0} onClick={() => setPress({ steps: steps.map((s, i) => (i === index - 1 ? step : i === index ? steps[index - 1] : s)) })}>↑</button>
              <button className="chip" aria-label="Remove step" onClick={() => setPress({ steps: steps.filter((_, i) => i !== index) })}>✕</button>
            </li>
          ))}
        </ol>
        <button className="chip" disabled={steps.length >= 20} onClick={() => setAdding(true)}>+ Add a step</button>
        {steps.length > 1 && (
          <div className="choice" role="group" aria-label="What a press does">
            <span>Each press does</span>
            {ORDERS.map(([order, label]) => (
              <button key={order} className={`chip${press?.order === order ? " chosen" : ""}`} aria-pressed={press?.order === order} onClick={() => setPress({ order })}>{label}</button>
            ))}
          </div>
        )}
        {first.id && (
          <div className="choice">
            <button className="chip" disabled={!online} onClick={() => onMove(-1)}>← Move</button>
            <button className="chip" disabled={!online} onClick={() => onMove(1)}>Move →</button>
            <HoldButton className="chip" onHeld={onDelete}><span>Hold to delete</span></HoldButton>
          </div>
        )}
      </div>
    </Dialog>
  );
}

function StepPicker({ groups, onPick, onClose }: { groups: Group[]; onPick: (step: { action: string; args: DeckKeyArgs; wait_ms: number }) => void; onClose: () => void }) {
  const [title, setTitle] = useState(groups[0]?.title);
  const group = groups.find((g) => g.title === title) ?? groups[0];
  return (
    <Dialog title="What should it do?" onClose={onClose} actions={null}>
      <div className="lists">
        <div className="list groups">
          {groups.map((g) => (
            <button key={g.title} className={`chip pick${g === group ? " chosen" : ""}`} aria-pressed={g === group} onClick={() => setTitle(g.title)}>{g.title}</button>
          ))}
        </div>
        <div className="list">
          {group?.options.map(({ label, action, args }) => (
            <button key={label} className="chip pick" onClick={() => onPick({ action, args, wait_ms: 0 })}>{label}</button>
          ))}
        </div>
      </div>
    </Dialog>
  );
}

type DeckKeyArgs = Press["steps"][number]["args"];
