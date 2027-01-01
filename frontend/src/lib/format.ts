export const money = (v: number) =>
  v.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

export const perMile = (v: number) => `$${v.toFixed(2)}`;

export const miles = (v: number) => `${Math.round(v).toLocaleString("en-US")} mi`;

export const words = (v: string) => v.replaceAll("_", " ");

export const capital = (v: string) => v.charAt(0).toUpperCase() + words(v).slice(1);
