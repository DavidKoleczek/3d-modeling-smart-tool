import type { Vector3 } from "three";

const countFormatter = new Intl.NumberFormat();
const tokenFormatter = new Intl.NumberFormat(undefined, {
  notation: "compact",
  maximumFractionDigits: 1,
});

/** A length in meters as the app shows one, such as "0.42 m" or "0.074 m". */
export function meters(value: number): string {
  return `${value >= 1 ? value.toFixed(2) : Number(value.toPrecision(2))} m`;
}

/** A size as width by height by depth, such as "0.42 × 0.61 × 0.38 m". */
export function dimensions(size: Vector3): string {
  const each = [size.x, size.y, size.z].map((value) =>
    meters(value).replace(" m", ""),
  );
  return `${each.join(" × ")} m`;
}

/** A count with its unit, such as "1,248 tris" or "1 mesh". */
export function counted(value: number, one: string, many: string): string {
  return `${countFormatter.format(value)} ${value === 1 ? one : many}`;
}

/** A dollar amount, formatted cleanly for session usage readouts. */
export function dollars(value: number): string {
  return value < 0.01 ? "<$0.01" : `$${value.toFixed(2)}`;
}

/** A compact token count, such as "45.3K tokens". */
export function formatTokens(tokens: number): string {
  return `${tokenFormatter.format(tokens)} tokens`;
}
