import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Sparkles, X } from "lucide-react";
import { RELEASE_NOTES } from "../data/release-notes";
import {
  markReleaseSeen,
  pendingReleases,
  readSeenRelease,
  releaseNotesStorageKey,
} from "../lib/release-notes";

const dateFormatter = new Intl.DateTimeFormat("es-AR", { dateStyle: "long" });

function ReleaseNotesDialog({ releases, onDismiss }) {
  const dialogRef = useRef(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    const previousFocus = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialog.showModal();
    return () => {
      dialog.close();
      document.body.style.overflow = previousOverflow;
      if (previousFocus?.isConnected) previousFocus.focus({ preventScroll: true });
    };
  }, []);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="release-notes-title"
      aria-describedby="release-notes-description"
      onCancel={(event) => {
        event.preventDefault();
        onDismiss();
      }}
      className="m-auto w-full max-w-2xl overflow-hidden rounded-2xl border border-slate-200 bg-white p-0 text-slate-900 shadow-2xl backdrop:bg-slate-950/50"
      style={{ maxWidth: "min(42rem, calc(100vw - 2rem))", maxHeight: "90dvh" }}
    >
      <div className="flex max-h-[90dvh] flex-col">
        <div className="relative shrink-0 border-b border-blue-100 bg-blue-50 px-5 py-5 sm:px-7">
          <div className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-blue-700">
            <Sparkles size={16} aria-hidden="true" />
            NEXORA se actualizó
          </div>
          <h2 id="release-notes-title" className="pr-8 text-xl font-semibold sm:text-2xl">
            Novedades de NEXORA
          </h2>
          <p id="release-notes-description" className="mt-2 text-sm text-slate-600">
            Conocé qué cambió y cómo te ayuda en el trabajo de todos los días.
          </p>
          <button
            type="button"
            aria-label="Cerrar novedades"
            onClick={onDismiss}
            className="absolute right-4 top-4 rounded-lg p-2 text-slate-500 hover:bg-blue-100 hover:text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-600"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-7 overflow-y-auto px-5 py-5 sm:px-7">
          {releases.map((release) => (
            <article key={release.id} className="space-y-4">
              <div>
                <div className="mb-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
                  <time dateTime={release.date}>
                    {dateFormatter.format(new Date(`${release.date}T12:00:00`))}
                  </time>
                  <span aria-hidden="true">·</span>
                  <span>Versión {release.id}</span>
                </div>
                <h3 className="text-lg font-semibold text-slate-900">{release.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-600">{release.intro}</p>
              </div>
              {release.sections.map((section) => (
                <section key={section.title} className="rounded-xl border border-slate-200 bg-slate-50/60 p-4">
                  <h4 className="text-sm font-semibold text-slate-900">{section.title}</h4>
                  <ul className="mt-2 list-disc space-y-2 pl-5 text-sm leading-relaxed text-slate-600">
                    {section.items.map((item) => <li key={item}>{item}</li>)}
                  </ul>
                </section>
              ))}
            </article>
          ))}
        </div>

        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-white px-5 py-4 sm:px-7">
          <p className="text-xs text-slate-500">Podés volver a abrir este resumen desde «Novedades».</p>
          <button
            type="button"
            onClick={onDismiss}
            autoFocus
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
          >
            <Check size={16} aria-hidden="true" />
            Entendido
          </button>
        </div>
      </div>
    </dialog>
  );
}

// App monta una instancia por usuario para separar la lectura en equipos compartidos.
export default function ReleaseNotes({ userId, blocked = false }) {
  const [seenId, setSeenId] = useState(() => readSeenRelease(userId, undefined, RELEASE_NOTES));
  const [manualOpen, setManualOpen] = useState(false);
  const pending = pendingReleases(RELEASE_NOTES, seenId);
  const open = !blocked && (manualOpen || pending.length > 0);

  useEffect(() => {
    const onStorage = (event) => {
      if (event.key === null || event.key === releaseNotesStorageKey(userId)) {
        setSeenId(readSeenRelease(userId, undefined, RELEASE_NOTES));
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [userId]);

  const dismiss = useCallback(() => {
    const latestId = RELEASE_NOTES[0]?.id;
    if (latestId) {
      const displayed = manualOpen ? RELEASE_NOTES : pendingReleases(RELEASE_NOTES, seenId);
      for (const release of displayed) markReleaseSeen(userId, release.id);
      // También se cierra en esta sesión si el navegador bloquea el almacenamiento.
      setSeenId(latestId);
    }
    setManualOpen(false);
  }, [userId, seenId, manualOpen]);

  if (!RELEASE_NOTES.length) return null;

  return (
    <>
      <button
        type="button"
        onClick={() => setManualOpen(true)}
        disabled={blocked}
        aria-haspopup="dialog"
        title="Ver novedades de NEXORA"
        className="inline-flex items-center gap-1.5 rounded border border-gray-200 px-2.5 py-1.5 text-xs text-gray-700 hover:bg-gray-50 disabled:opacity-50 md:text-sm"
      >
        <Sparkles size={16} aria-hidden="true" />
        <span className="hidden sm:inline">Novedades</span>
        <span className="sr-only sm:hidden">Novedades</span>
      </button>
      {open && (
        <ReleaseNotesDialog
          releases={manualOpen ? RELEASE_NOTES : pending}
          onDismiss={dismiss}
        />
      )}
    </>
  );
}
