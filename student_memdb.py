"""
Usage:
  # Batch mode (load -> sort -> export -> exit)
  python3 student_memdb.py <input_csv> <output_csv> <column_name> <algo>
  <algo> = bubble | insertion

  # REPL mode
  python3 student_memdb.py <input_csv> <output_csv>
  > rows | export | quit | sort <bubble|insertion> <column>
"""

from __future__ import annotations
import csv, os, sys, threading, time
from dataclasses import dataclass
from typing import List, Optional, Tuple

# ---------------- Linked list node ----------------
@dataclass
class Node:
    row: List[str]
    next: Optional["Node"] = None

class MemDB:
    def __init__(self) -> None:
        self.header: List[str] = []
        self.head: Optional[Node] = None

    # ---------- recursive builders/traversal ----------
    def _build_recursive(self, rows: List[List[str]], i: int) -> Optional[Node]:
        if i >= len(rows): return None
        n = Node(rows[i])
        n.next = self._build_recursive(rows, i + 1)
        return n

    def _export_recursive(self, writer: csv.writer, cur: Optional[Node]) -> None:
        if cur is None: return
        writer.writerow(cur.row)
        self._export_recursive(writer, cur.next)

    # ---------- load (auto-detect delimiter) / export ----------
    def load_from_csv(self, path: str) -> None:
        rows: List[List[str]] = []
        with open(path, "r", newline="", encoding="utf-8") as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=[",", "\t", ";", "|"])
            except Exception:
                # simple heuristic: tab-present header → TSV
                first_line = f.readline()
                f.seek(0)
                dialect = csv.excel_tab if ("\t" in first_line) else csv.excel
            reader = csv.reader(f, dialect)
            self.header = next(reader, [])
            for r in reader:
                rows.append(list(r))
        self.head = self._build_recursive(rows, 0)

    def export_to_csv(self, path: str) -> None:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if self.header: w.writerow(self.header)
            self._export_recursive(w, self.head)

    # ---------- utilities for sorting (case-insensitive column lookup) ----------
    def _col_index_and_type(self, name: str) -> Tuple[int, bool]:
        key = name.strip().lower()
        idx = {h.strip().lower(): i for i, h in enumerate(self.header)}
        if key not in idx:
            raise ValueError(f"Column not found: {name}")
        j = idx[key]
        cur, numeric, total = self.head, 0, 0
        while cur and total < 50:  # sample a few rows to guess numeric
            try:
                float(cur.row[j]); numeric += 1
            except Exception:
                pass
            total += 1
            cur = cur.next
        return j, (numeric >= max(1, total // 2))

    def _less(self, a: List[str], b: List[str], j: int, numeric: bool) -> bool:
        if numeric:
            try:
                return float(a[j]) < float(b[j])
            except Exception:
                return a[j] < b[j]
        return a[j] < b[j]

    # ---------- bubble sort (swap payloads) ----------
    def bubble_sort(self, col: str) -> None:
        if self.head is None: return
        j, isnum = self._col_index_and_type(col)
        changed = True
        while changed:
            changed = False
            cur = self.head
            while cur and cur.next:
                if self._less(cur.next.row, cur.row, j, isnum):
                    cur.row, cur.next.row = cur.next.row, cur.row
                    changed = True
                cur = cur.next

    # ---------- insertion sort (relink nodes) ----------
    def insertion_sort(self, col: str) -> None:
        j, isnum = self._col_index_and_type(col)
        dummy = Node(["__DUMMY__"])
        cur = self.head
        while cur:
            nxt = cur.next
            prev = dummy
            while prev.next and self._less(prev.next.row, cur.row, j, isnum):
                prev = prev.next
            cur.next = prev.next
            prev.next = cur
            cur = nxt
        self.head = dummy.next

    # size (recursive)
    def _size_rec(self, n: Optional[Node]) -> int:
        return 0 if n is None else 1 + self._size_rec(n.next)
    def size(self) -> int: return self._size_rec(self.head)

# ---------------- Watcher (for REPL mode) ----------------
def watch_and_sync(db: MemDB, path: str, interval: float = 1.0) -> None:
    try: last_mtime = os.stat(path).st_mtime
    except FileNotFoundError: last_mtime = 0.0
    print(f"[Watcher] Polling changes every {interval:.1f}s ...")
    while True:
        time.sleep(interval)
        try: cur_mtime = os.stat(path).st_mtime
        except FileNotFoundError: cur_mtime = 0.0
        if cur_mtime != last_mtime:
            last_mtime = cur_mtime
            try:
                db.load_from_csv(path)
                print(f"[Watcher] CSV changed -> synced. Rows = {db.size()}")
            except Exception as e:
                print(f"[Watcher] Sync error: {e}")

# ---------------- Main ----------------
def main() -> None:
    # batch mode
    if len(sys.argv) >= 5:
        in_csv, out_csv, col, algo = sys.argv[1:5]
        db = MemDB(); db.load_from_csv(in_csv)
        if   algo.lower() == "bubble":    db.bubble_sort(col)
        elif algo.lower() == "insertion": db.insertion_sort(col)
        else: raise SystemExit("algo must be bubble | insertion")
        db.export_to_csv(out_csv)
        print(f"[OK] {algo} sort by '{col}' → {out_csv}")
        return

    # REPL mode
    if len(sys.argv) < 3:
        print("Usage: python3 student_memdb.py <input_csv> <output_csv> [<column> <algo>]")
        return
    inpath, outpath = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    db = MemDB(); db.load_from_csv(inpath)
    print(f"[Init] Loaded rows: {db.size()}")
    t = threading.Thread(target=watch_and_sync, args=(db, inpath, 1.0), daemon=True); t.start()
    print("Commands: rows | export | quit | sort <bubble|insertion> <column>")
    try:
        while True:
            raw = input("> ").strip()
            low = raw.lower()
            if   low == "rows":
                print(f"Rows in memory: {db.size()}")
            elif low.startswith("sort "):
                parts = raw.split(maxsplit=2)  # keep original case in column name
                if len(parts) == 3:
                    _, algo, col = parts
                    algo = algo.lower()
                    (db.bubble_sort if algo == "bubble" else db.insertion_sort)(col)
                    print(f"Sorted by '{col}' using {algo}.")
                else:
                    print("Usage: sort <bubble|insertion> <column>")
            elif low == "export":
                db.export_to_csv(outpath); print(f"Exported to: {outpath}")
            elif low == "quit":
                break
            elif raw:
                print("Try: rows | export | quit | sort <bubble|insertion> <column>")
    except (EOFError, KeyboardInterrupt):
        pass

if __name__ == "__main__":
    main()

