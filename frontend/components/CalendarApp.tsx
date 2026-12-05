"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import useSWR from "swr";
import FullCalendar from "@fullcalendar/react";
import timeGridPlugin from "@fullcalendar/timegrid";
import interactionPlugin from "@fullcalendar/interaction";
import type { DatesSetArg, EventClickArg, EventContentArg, EventDropArg } from "@fullcalendar/core";
import type { DateSelectArg } from "@fullcalendar/core";
import type { EventResizeDoneArg } from "@fullcalendar/interaction";
import Link from "next/link";
import { signOut } from "next-auth/react";
import EventModal, { type ModalState } from "./EventModal";
import { ApiError, makeApi } from "@/lib/api";
import type { AppUser, CalEvent } from "@/lib/types";
import { browserTz, initials, toWallClock, tzShort } from "@/lib/time";

const POLL_MS = 5000;

export default function CalendarApp({ token, me }: { token: string; me: AppUser }) {
  const api = useMemo(() => makeApi(token), [token]);
  const calRef = useRef<FullCalendar>(null);
  const [range, setRange] = useState<{ start: string; end: string } | null>(null);
  const [title, setTitle] = useState("");
  const [view, setView] = useState<"timeGridWeek" | "timeGridDay">("timeGridWeek");
  const [modal, setModal] = useState<ModalState | null>(null);
  const [toast, setToast] = useState<{ text: string; kind: "ok" | "err" } | null>(null);
  const [lastSync, setLastSync] = useState<number | null>(null);
  const [syncVersion, setSyncVersion] = useState(0);
  const dragging = useRef(false);
  const [, setTick] = useState(0);
  const tz = useMemo(() => browserTz(), []);

  const {
    data: events,
    error,
    isValidating,
    mutate,
  } = useSWR(range ? ["events", range.start, range.end] : null, () => api.listEvents(range!.start, range!.end), {
    refreshInterval: POLL_MS,
    revalidateOnFocus: true,
    keepPreviousData: true,
    onSuccess: () => {
      setLastSync(Date.now());
      // Re-seed FullCalendar from server truth after every poll so its internal copy
      // (which drag/resize mutates optimistically) can never drift from Google Calendar.
      if (!dragging.current) setSyncVersion((v) => v + 1);
    },
  });
  const { data: users } = useSWR(["users"], () => api.getUsers(), { refreshInterval: 30000 });

  useEffect(() => {
    const i = setInterval(() => setTick((t) => t + 1), 1000);
    return () => clearInterval(i);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 4500);
    return () => clearTimeout(t);
  }, [toast]);

  const authExpired = error instanceof ApiError && error.status === 401;

  const fcEvents = useMemo(
    () =>
      (events ?? []).map((e: CalEvent) => ({
        id: e.id,
        title: e.title,
        start: e.start,
        end: e.end,
        allDay: e.all_day,
        backgroundColor: e.owner_color,
        borderColor: e.owner_color,
        extendedProps: { ev: e, v: syncVersion },
      })),
    [events, syncVersion],
  );

  const onDatesSet = useCallback((arg: DatesSetArg) => {
    setRange({ start: arg.start.toISOString(), end: arg.end.toISOString() });
    setTitle(arg.view.title);
  }, []);

  const onSelect = useCallback((arg: DateSelectArg) => {
    setModal({ kind: "create", start: arg.start, end: arg.end });
    arg.view.calendar.unselect();
  }, []);

  const onEventClick = useCallback((arg: EventClickArg) => {
    arg.jsEvent.preventDefault();
    setModal({ kind: "edit", event: arg.event.extendedProps.ev as CalEvent });
  }, []);

  // Drag/resize = quick reschedule, still guarded by the backend conflict engine.
  const onMove = useCallback(
    async (arg: EventDropArg | EventResizeDoneArg) => {
      const ev = arg.event.extendedProps.ev as CalEvent;
      if (!arg.event.start || !arg.event.end) return arg.revert();
      const zone = ev.timezone || tz;
      try {
        const res = await api.updateEvent(ev.id, {
          start: toWallClock(arg.event.start, zone),
          end: toWallClock(arg.event.end, zone),
          timezone: zone,
        });
        if (!res.ok) {
          // Put it back, then open the editor at the attempted time: it shows who holds the
          // slot plus one-click alternatives (the modal re-runs the conflict check on open).
          const attempted = { start: arg.event.start, end: arg.event.end };
          arg.revert();
          setModal({ kind: "edit", event: ev, ...attempted });
        } else {
          setToast({ text: `Moved “${ev.title}”`, kind: "ok" });
        }
      } catch (err) {
        arg.revert();
        setToast({ text: err instanceof ApiError ? err.message : "Could not move the event.", kind: "err" });
      }
      mutate();
    },
    [api, mutate, tz],
  );

  const renderEvent = useCallback((arg: EventContentArg) => {
    const ev = arg.event.extendedProps.ev as CalEvent;
    return (
      <div className="flex h-full flex-col overflow-hidden px-1 py-0.5 text-[11px] leading-tight text-white">
        <div className="flex items-center gap-1">
          <span
            className="inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-white/25 px-1 text-[9px] font-bold"
            title={ev.owner_name || ev.owner_email || ""}
          >
            {initials(ev.owner_name || ev.owner_email)}
          </span>
          <span className="truncate font-semibold">{arg.event.title}</span>
        </div>
        <div className="truncate opacity-90">{arg.timeText}</div>
        {ev.created_via === "mcp" && <div className="truncate opacity-80">via Claude</div>}
      </div>
    );
  }, []);

  function changeView(v: "timeGridWeek" | "timeGridDay") {
    setView(v);
    calRef.current?.getApi().changeView(v);
  }

  const syncedAgo = lastSync ? Math.max(0, Math.round((Date.now() - lastSync) / 1000)) : null;

  return (
    <div className="flex h-screen flex-col bg-slate-50 text-slate-900">
      {/* Top bar */}
      <header className="flex flex-wrap items-center gap-3 border-b border-slate-200 bg-white px-4 py-3">
        <div className="flex items-center gap-2">
          <span className="text-xl">📅</span>
          <h1 className="text-lg font-semibold">Team Shared Calendar</h1>
        </div>
        <div className="ml-2 flex items-center gap-1">
          <button onClick={() => calRef.current?.getApi().today()} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100">
            Today
          </button>
          <button onClick={() => calRef.current?.getApi().prev()} className="rounded-md px-2 py-1.5 hover:bg-slate-100" aria-label="Previous">
            ‹
          </button>
          <button onClick={() => calRef.current?.getApi().next()} className="rounded-md px-2 py-1.5 hover:bg-slate-100" aria-label="Next">
            ›
          </button>
          <span className="ml-2 font-medium">{title}</span>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <div className="flex overflow-hidden rounded-md border border-slate-300 text-sm">
            {(["timeGridDay", "timeGridWeek"] as const).map((v) => (
              <button
                key={v}
                onClick={() => changeView(v)}
                className={`px-3 py-1.5 ${view === v ? "bg-indigo-600 text-white" : "hover:bg-slate-100"}`}
              >
                {v === "timeGridDay" ? "Day" : "Week"}
              </button>
            ))}
          </div>
          <button
            onClick={() => mutate()}
            className="flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100"
            title="Refresh from Google Calendar now"
          >
            <span className={isValidating ? "inline-block animate-spin" : "inline-block"}>⟳</span> Refresh
          </button>
          <button
            onClick={() => {
              const now = new Date();
              now.setMinutes(now.getMinutes() < 30 ? 30 : 60, 0, 0);
              setModal({ kind: "create", start: now, end: new Date(now.getTime() + 3600000) });
            }}
            className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-700"
          >
            + New event
          </button>
          <Link href="/connect" className="rounded-md px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100">
            Connect Claude
          </Link>
          <div className="flex items-center gap-2 border-l border-slate-200 pl-3">
            <span className="inline-block h-3 w-3 rounded-full" style={{ background: me.color }} />
            <span className="text-sm">{me.name}</span>
            <button onClick={() => signOut({ callbackUrl: "/" })} className="text-xs text-slate-500 underline hover:text-slate-800">
              Sign out
            </button>
          </div>
        </div>
      </header>

      {/* Status strip: legend + sync */}
      <div className="flex flex-wrap items-center gap-4 border-b border-slate-200 bg-white px-4 py-2 text-xs text-slate-600">
        <span className="font-medium text-slate-700">People:</span>
        {(users ?? [me]).map((u) => (
          <span key={u.id} className="flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: u.color }} />
            {u.name}
            {u.id === me.id && " (you)"}
          </span>
        ))}
        <span className="flex items-center gap-1">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-gray-500" /> Others
        </span>
        <span className="ml-auto">
          Times shown in {tz} ({tzShort(tz)}) ·{" "}
          {error && !authExpired ? (
            <span className="text-red-600">Sync error, retrying…</span>
          ) : syncedAgo === null ? (
            "Loading…"
          ) : (
            <span className="text-emerald-700">● Live, synced {syncedAgo}s ago</span>
          )}
        </span>
      </div>

      {authExpired && (
        <div className="flex items-center justify-between bg-amber-50 px-4 py-2 text-sm text-amber-900">
          Your session or Google access has expired.
          <button onClick={() => signOut({ callbackUrl: "/" })} className="rounded-md bg-amber-600 px-3 py-1 text-white">
            Sign in again
          </button>
        </div>
      )}

      <main className="min-h-0 flex-1 p-3">
        <div className="h-full rounded-xl border border-slate-200 bg-white p-2 shadow-sm">
          <FullCalendar
            ref={calRef}
            plugins={[timeGridPlugin, interactionPlugin]}
            initialView="timeGridWeek"
            headerToolbar={false}
            height="100%"
            timeZone="local"
            nowIndicator
            selectable
            selectMirror
            editable
            eventDurationEditable
            allDaySlot
            slotDuration="00:30:00"
            scrollTime="08:00:00"
            businessHours={{ daysOfWeek: [0, 1, 2, 3, 4, 5, 6], startTime: "09:00", endTime: "18:00" }}
            events={fcEvents}
            datesSet={onDatesSet}
            select={onSelect}
            eventClick={onEventClick}
            eventDragStart={() => (dragging.current = true)}
            eventDragStop={() => (dragging.current = false)}
            eventResizeStart={() => (dragging.current = true)}
            eventResizeStop={() => (dragging.current = false)}
            eventDrop={onMove}
            eventResize={onMove}
            eventContent={renderEvent}
          />
        </div>
      </main>

      {modal && (
        <EventModal
          key={modal.kind === "edit" ? modal.event.id : modal.start.toISOString()}
          api={api}
          state={modal}
          onClose={() => setModal(null)}
          onSaved={(text) => {
            setModal(null);
            setToast({ text, kind: "ok" });
            mutate();
          }}
        />
      )}

      {toast && (
        <div
          role="status"
          className={`fixed bottom-5 left-1/2 z-50 max-w-xl -translate-x-1/2 rounded-lg px-4 py-2 text-sm text-white shadow-lg ${
            toast.kind === "ok" ? "bg-slate-900" : "bg-red-600"
          }`}
        >
          {toast.text}
        </div>
      )}
    </div>
  );
}
