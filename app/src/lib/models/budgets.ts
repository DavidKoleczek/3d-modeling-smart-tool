import type { ModelRequest } from "@/lib/api";

/** The budgets as typed, each empty to keep the value shown. */
export type TypedBudgets = {
  triangles: string;
  drawCalls: string;
  smallest: string;
  largest: string;
};

export type Budgets = Pick<
  ModelRequest,
  "max_triangles" | "max_draw_calls" | "screen_size"
>;

export const NEW_MODEL_BUDGETS: Required<Budgets> = {
  max_triangles: null,
  max_draw_calls: 1,
  screen_size: null,
};

export const EMPTY_BUDGET_FIELDS: TypedBudgets = {
  triangles: "",
  drawCalls: "",
  smallest: "",
  largest: "",
};

const WHOLE = /^[1-9]\d*$/;
const NONE = /^none$/i;

/** One budget as typed: a number, null for none, undefined when empty, or false when it is none of those. */
function budgetOf(typed: string): number | null | undefined | false {
  const field = typed.trim();
  if (field === "") {
    return undefined;
  }
  if (NONE.test(field)) {
    return null;
  }
  return WHOLE.test(field) ? Number(field) : false;
}

/** The budgets typed, as a request takes them, or what is wrong with them. Empty ones are left out of the request. */
export function checkBudgets(typed: TypedBudgets): Budgets | string {
  const parsed = [
    typed.triangles,
    typed.drawCalls,
    typed.smallest,
    typed.largest,
  ].map(budgetOf);
  if (parsed.some((budget) => budget === false)) {
    return "Budgets are whole numbers of 1 or more, or none.";
  }
  const [triangles, drawCalls, smallest, largest] = parsed as (
    number | null | undefined
  )[];
  let screen: [number, number] | null | undefined;
  if (smallest === null || largest === null) {
    if (typeof smallest === "number" || typeof largest === "number") {
      return "Give both sizes on screen, or none.";
    }
    screen = null;
  } else if (smallest !== undefined && largest !== undefined) {
    if (smallest > largest) {
      return "Give the smallest size on screen first.";
    }
    screen = [smallest, largest];
  } else if (smallest !== largest) {
    return "Give both sizes on screen, or neither.";
  }
  return {
    ...(triangles !== undefined ? { max_triangles: triangles } : {}),
    ...(drawCalls !== undefined ? { max_draw_calls: drawCalls } : {}),
    ...(screen !== undefined ? { screen_size: screen } : {}),
  };
}
