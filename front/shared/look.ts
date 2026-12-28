/** Puts on a game's own colours and lettering, from its package, or the platform's own. */
export function wear(game: string | null): void {
  const old = document.getElementById("look");
  if (old?.dataset.game === (game ?? undefined)) return;
  old?.remove();
  if (game === null) return;
  const link = document.createElement("link");
  link.id = "look";
  link.rel = "stylesheet";
  link.dataset.game = game;
  link.href = `/play/look/${encodeURIComponent(game)}/look.css`;
  document.head.append(link);
}
