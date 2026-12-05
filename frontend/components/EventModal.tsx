"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import ConflictBanner from "./ConflictBanner";
import { ApiError, type Api } from "@/lib/api";
import type { CalEvent, ConflictPayload, EventInput, Slot } from "@/lib/types";
import { addMinutesWall, browserTz, timezoneOptions, toWallClock, tzShort } from "@/lib/time";

export type ModalState =
  | { kind: "create"; start: Date; end: Date }
  // `start`/`end` override the event's own times (used when a drag was rejected for a conflict)
  | { kind: "edit"; event: CalEvent; start?: Date; end?: Date };

export default function EventModal({
  api,
  state,
  onClose,
  onSaved,
}: {
  api: Api;
  state: ModalState;
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const editing = state.kind === "edit" ? state.event : null;
  const initialTz = editing?.timezone || browserTz();

  const [title, setTitle] = useState(editing?.title ?? "");
  const [tz, setTz] = useState(initialTz);
  const [start, setStart] = useState(toWallClock(state.start ?? editing!.start, initialTz));
  const [end, setEnd] = useState(toWallClock(state.end ?? editing!.end, initialTz));
  const [description, setDescription] = useState(editing?.description ?? "");
  const [conflict, setConflict] = useState<ConflictPayload | null>(null);
  const [checking, setChecking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const checkSeq = useRef(0);
  const tzList = useMemo(() => timezoneOptions(), []);

  const rangeInvalid = !start || !end || end <= start;

  // Live conflict check while the user edits the time (debounced).
  useEffect(() => {
    if (rangeInvalid) {
      setConflict(null);
      return;
    }
    const seq = ++checkSeq.current;
    setChecking(true);
    const t = setTimeout(async () => {
      try {
        const res = await api.checkEvent({ title: title || "Untitled", start, end, timezone: tz }, editing?.id);
        if (seq !== checkSeq.current) return;
        setConflict(res.conflict ? (res as unknown as ConflictPayload) : null);
      } catch {
        if (seq === checkSeq.current) setConflict(null);
      } finally {
        if (seq === checkSeq.current) setChecking(false);
      }
    }, 400);
    return () => clearTimeout(t);
    // title is intentionally excluded: it does not affect conflicts
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start, end, tz, rangeInvalid, api, editing?.id]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  function pickSlot(s: Slot) {
    setStart(toWallClock(s.start, tz));
    setEnd(toWallClock(s.end, tz));
  }

  function onStartChange(v: string) {
    // keep the duration when moving the start
    if (start && end && v) {
      const dur = (new Date(end + "Z").getTime() - new Date(start + "Z").getTime()) / 60000;
      setEnd(addMinutesWall(v, dur > 0 ? dur : 60));
    }
    setStart(v);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim()) return setError("Please enter a title.");
    if (rangeInvalid) return setError("End time must be after the start time.");
    setBusy(true);
    setError(null);
    const input: EventInput = { title: title.trim(), start, end, timezone: tz, description };
    try {
      const res = editing ? await api.updateEvent(editing.id, input) : await api.createEvent(input);
      if (!res.ok) {
        setConflict(res.conflict);
        setError(
          res.conflict.suggestions.length
            ? "Not saved: this time overlaps an existing booking. Pick a free alternative above."
            : "Not saved: this time overlaps an existing booking.",
        );
        return;
      }
      onSaved(editing ? `Updated “${res.event.title}”` : `Created “${res.event.title}”`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!editing) return;
    if (!window.confirm(`Delete “${editing.title}”? This removes it from Google Calendar for everyone.`)) return;
    setBusy(true);
    setError(null);
    try {
      await api.deleteEvent(editing.id);
      onSaved(`Deleted “${editing.title}”`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the event.");
      setBusy(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <form
        onSubmit={submit}
        className="w-full max-w-lg space-y-4 rounded-xl bg-white p-6 shadow-2xl"
        aria-labelledby="event-modal-title"
      >
        <div className="flex items-start justify-between">
          <div>
            <h2 id="event-modal-title" className="text-lg font-semibold text-slate-900">
              {editing ? "Edit event" : "New event"}
            </h2>
            {editing && (
              <p className="text-xs text-slate-500">
                Owner: <span style={{ color: editing.owner_color }}>●</span> {editing.owner_name || "unknown"}
                {editing.created_via !== "web" && ` · created via ${editing.created_via === "mcp" ? "Claude (MCP)" : "Google Calendar"}`}
              </p>
            )}
          </div>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-700" aria-label="Close">
            ✕
          </button>
        </div>

        <label className="block text-sm">
          <span className="font-medium text-slate-700">Title</span>
          <input
            autoFocus
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={200}
            required
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
            placeholder="e.g. Design sync"
          />
        </label>

        <div className="grid grid-cols-2 gap-3">
          <label className="block text-sm">
            <span className="font-medium text-slate-700">Start</span>
            <input
              type="datetime-local"
              value={start}
              onChange={(e) => onStartChange(e.target.value)}
              required
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-2"
            />
          </label>
          <label className="block text-sm">
            <span className="font-medium text-slate-700">End</span>
            <input
              type="datetime-local"
              value={end}
              onChange={(e) => setEnd(e.target.value)}
              required
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-2"
            />
          </label>
        </div>

        <label className="block text-sm">
          <span className="font-medium text-slate-700">Time zone</span>
          <select
            value={tz}
            onChange={(e) => setTz(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-2 py-2"
          >
            {tzList.map((z) => (
              <option key={z} value={z}>
                {z} ({tzShort(z)})
              </option>
            ))}
          </select>
        </label>

        <label className="block text-sm">
          <span className="font-medium text-slate-700">Description</span>
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={2}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
          />
        </label>

        {rangeInvalid && start && end && <p className="text-sm text-amber-700">End time must be after the start time.</p>}
        {checking && !conflict && <p className="text-xs text-slate-400">Checking availability…</p>}
        {!checking && !conflict && !rangeInvalid && <p className="text-xs text-emerald-700">✓ This slot is free</p>}
        {conflict && <ConflictBanner conflict={conflict} onPick={pickSlot} />}
        {error && <p className="text-sm font-medium text-red-700">{error}</p>}

        <div className="flex items-center justify-between pt-2">
          {editing ? (
            <button
              type="button"
              onClick={remove}
              disabled={busy}
              className="rounded-md px-3 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-50"
            >
              Delete
            </button>
          ) : (
            <span />
          )}
          <div className="flex gap-2">
            <button type="button" onClick={onClose} className="rounded-md px-4 py-2 text-sm text-slate-700 hover:bg-slate-100">
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy || rangeInvalid}
              className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {busy ? "Saving…" : editing ? "Save changes" : "Create event"}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
