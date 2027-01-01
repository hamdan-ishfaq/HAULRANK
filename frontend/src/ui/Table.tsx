import { useRef } from "react";
import type { ReactNode } from "react";
import { useFlip } from "./useFlip";

export type Column<T> = {
  header: string;
  cell: (row: T) => ReactNode;
  numeric?: boolean;
  /** The main cell: full width, no label, on phones. */
  main?: boolean;
};

// A plain table on wide screens; each row becomes a labelled block on phones.
export function Table<T>({ label, columns, rows, rowKey, selected }: {
  label: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string | number;
  selected?: (row: T) => boolean;
}) {
  const body = useRef<HTMLTableSectionElement>(null);
  useFlip(body);
  return (
    <table className="table" aria-label={label}>
      <thead>
        <tr>
          {columns.map((c) => (
            <th key={c.header} scope="col" className={c.numeric ? "num" : undefined}>
              {c.header}
            </th>
          ))}
        </tr>
      </thead>
      <tbody ref={body}>
        {rows.map((row) => (
          <tr key={rowKey(row)} data-key={rowKey(row)} aria-current={selected?.(row) || undefined}>
            {columns.map((c) => (
              <td
                key={c.header}
                data-label={c.header}
                className={[c.numeric && "num", c.main && "main"].filter(Boolean).join(" ") || undefined}
              >
                {c.cell(row)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
