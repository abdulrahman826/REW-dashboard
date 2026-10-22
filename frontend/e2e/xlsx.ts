import { unzipSync, strFromU8 } from 'fflate';
import fs from 'node:fs';

export interface Cell {
  ref: string;
  /** shared/inline string, or the number as text */
  value: string;
  /** formula text without the leading '=' */
  formula?: string;
}

const decode = (s: string) =>
  s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&amp;/g, '&');

/** Reads the first worksheet of an .xlsx into rows of cells (just enough XML for headers, values and totals). */
export function readXlsx(file: string): Cell[][] {
  const zip = unzipSync(new Uint8Array(fs.readFileSync(file)));
  const text = (name: string) => (zip[name] ? strFromU8(zip[name]) : '');
  const strings = [...text('xl/sharedStrings.xml').matchAll(/<si>([\s\S]*?)<\/si>/g)].map((m) =>
    decode([...(m[1] ?? '').matchAll(/<t[^>]*>([\s\S]*?)<\/t>/g)].map((t) => t[1]).join('')),
  );
  const sheetName = Object.keys(zip).find((n) => /^xl\/worksheets\/sheet\d+\.xml$/.test(n));
  if (!sheetName) throw new Error('no worksheet in the xlsx');
  const rows: Cell[][] = [];
  for (const row of text(sheetName).matchAll(/<row[^>]*>([\s\S]*?)<\/row>/g)) {
    const cells: Cell[] = [];
    for (const c of (row[1] ?? '').matchAll(/<c ([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g)) {
      const attrs = c[1] ?? '';
      const body = c[2] ?? '';
      const ref = /r="([A-Z]+\d+)"/.exec(attrs)?.[1] ?? '';
      const type = /t="(\w+)"/.exec(attrs)?.[1];
      const v = /<v>([\s\S]*?)<\/v>/.exec(body)?.[1];
      const inline = /<is>[\s\S]*?<t[^>]*>([\s\S]*?)<\/t>/.exec(body)?.[1];
      const formula = /<f[^>]*>([\s\S]*?)<\/f>/.exec(body)?.[1];
      let value = '';
      if (type === 's' && v !== undefined) value = strings[Number(v)] ?? '';
      else if (inline !== undefined) value = decode(inline);
      else if (v !== undefined) value = decode(v);
      cells.push({ ref, value, formula: formula === undefined ? undefined : decode(formula) });
    }
    rows.push(cells);
  }
  return rows;
}
