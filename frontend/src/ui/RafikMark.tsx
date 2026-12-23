/** Rafik's face. One place to change it.
 *  There is one picture for now, shown in every mood (the rings and colours around it still show what he is doing).
 *  To give him expressions later: add the pictures to `public/rafik/` and name them in FACES. */
export type RafikMood = "idle" | "listening" | "thinking" | "speaking";

const FACE = "/rafik/rafik.webp";
export const FACES: Record<RafikMood, string> = { idle: FACE, listening: FACE, thinking: FACE, speaking: FACE };

export default function RafikMark({ size = 24, mood = "idle", full = false }: { size?: number; mood?: RafikMood; full?: boolean }) {
  return (
    <span className={`rafik-mark ${full ? "full" : ""}`} style={{ width: size, height: size }} aria-hidden="true">
      <img src={FACES[mood]} alt="" width={size} height={size} draggable={false} />
    </span>
  );
}
