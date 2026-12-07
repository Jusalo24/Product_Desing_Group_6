export const INGREDIENT_UNITS = ["g", "kg", "ml", "dl"] as const;

export type IngredientUnit = (typeof INGREDIENT_UNITS)[number];

const UNIT_SET = new Set<string>(INGREDIENT_UNITS);

export function isMassUnit(unit: IngredientUnit): unit is "g" | "kg" {
  return unit === "g" || unit === "kg";
}

export function parseEditableAmount(
  amount: string,
  quantity: number | null,
  unit: "g" | "kg" | null,
): { quantity: string; unit: IngredientUnit } {
  const match = amount.trim().match(/^(\d+(?:[.,]\d+)?)\s*([a-zA-Z]+)$/);
  if (match) {
    const rawUnit = match[2].toLowerCase();
    if (UNIT_SET.has(rawUnit)) {
      return {
        quantity: match[1].replace(",", "."),
        unit: rawUnit as IngredientUnit,
      };
    }
  }
  return {
    quantity: quantity?.toString() ?? "",
    unit: unit === "kg" ? "kg" : "g",
  };
}

export function buildIngredientMeasurePayload(
  quantityText: string,
  unit: IngredientUnit,
  fallbackAmount: string,
  dirty = true,
): {
  amount: string;
  quantity: number | null;
  unit: "g" | "kg" | null;
} {
  const trimmed = quantityText.trim();
  if (!trimmed) {
    return {
      amount: dirty ? "" : fallbackAmount,
      quantity: null,
      unit: null,
    };
  }
  const amount = dirty ? `${trimmed} ${unit}` : fallbackAmount;
  if (isMassUnit(unit)) {
    return {
      amount,
      quantity: Number(trimmed),
      unit,
    };
  }
  return {
    amount,
    quantity: null,
    unit: null,
  };
}
