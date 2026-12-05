"use client";

import type { ConflictPayload, Slot } from "@/lib/types";

export default function ConflictBanner({
  conflict,
  onPick,
}: {
  conflict: ConflictPayload;
  onPick: (slot: Slot) => void;
}) {
  return (
    <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-900">
      <p className="font-semibold">⚠ Time conflict</p>
      <ul className="mt-1 space-y-0.5">
        {conflict.conflicts.map((c) => (
          <li key={c.id}>
            Booked by <strong>{c.owner_name || c.owner_email || "someone"}</strong>: <em>{c.title}</em>, {c.label}
          </li>
        ))}
      </ul>
      {conflict.suggestions.length > 0 ? (
        <>
          <p className="mt-2 font-medium">Free alternatives (click to use):</p>
          <div className="mt-1 flex flex-wrap gap-2">
            {conflict.suggestions.map((s) => (
              <button
                key={s.start}
                type="button"
                onClick={() => onPick(s)}
                className="rounded-full border border-emerald-400 bg-white px-3 py-1 text-emerald-800 hover:bg-emerald-50 focus:outline-none focus:ring-2 focus:ring-emerald-400"
              >
                {s.label}
              </button>
            ))}
          </div>
        </>
      ) : (
        <p className="mt-2">
          {/past/i.test(conflict.message)
            ? "That day's working hours (9 AM–6 PM) have already passed, so no alternatives can be suggested. Pick a future date."
            : "No free slot of this length is left on that day within working hours (9 AM–6 PM). Try another day or a shorter duration."}
        </p>
      )}
    </div>
  );
}
