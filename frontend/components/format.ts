// Amounts arrive as decimal strings; formatting only, never arithmetic.
export const money = (value: string | number) =>
  new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" }).format(value as number);
export const day = (value: string) => new Date(value).toLocaleDateString("en-IN", { dateStyle: "medium" });
