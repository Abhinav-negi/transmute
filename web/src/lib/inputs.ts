// Turning drops and pickers into { file, path } items, folders included.
export interface Item { file: File; path: string }

const hidden = (name: string) => name.startsWith(".");

function readAll(reader: any): Promise<any[]> {
  return new Promise((res, rej) => {
    const all: any[] = [];
    const next = () => reader.readEntries((batch: any[]) => (batch.length ? (all.push(...batch), next()) : res(all)), rej);
    next();
  });
}

async function walk(entry: any, prefix: string, out: Item[]) {
  if (hidden(entry.name)) return;
  if (entry.isFile) {
    const file: File = await new Promise((res, rej) => entry.file(res, rej));
    out.push({ file, path: prefix + file.name });
  } else if (entry.isDirectory) {
    for (const e of await readAll(entry.createReader())) await walk(e, prefix + entry.name + "/", out);
  }
}

export async function fromDataTransfer(dt: DataTransfer): Promise<Item[]> {
  const out: Item[] = [];
  // grab entries synchronously: the DataTransfer is emptied after the first await
  const entries = [...dt.items].map((i) => (i.kind === "file" ? i.webkitGetAsEntry?.() : null));
  const files = [...dt.files];
  for (let i = 0; i < entries.length; i++) {
    if (entries[i]) await walk(entries[i], "", out);
    else if (files[i] && !hidden(files[i].name)) out.push({ file: files[i], path: files[i].name });
  }
  if (!entries.length) for (const f of files) if (!hidden(f.name)) out.push({ file: f, path: f.name });
  return out;
}

export function fromFileList(list: FileList | File[]): Item[] {
  return [...list]
    .map((file) => ({ file, path: (file as any).webkitRelativePath || file.name }))
    .filter((i) => !i.path.split("/").some(hidden));
}
