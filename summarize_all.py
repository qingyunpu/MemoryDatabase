#!/usr/bin/env python3
import re, csv
from pathlib import Path

LOGDIR = Path("logs")

# Accept loose spacing/casing and optional prefixes in keys
TIME_KEYS = {
    "User time (seconds)": "user_s",
    "System time (seconds)": "sys_s",
    "Elapsed (wall clock) time": "wall",
    "Maximum resident set size (kbytes)": "max_rss_kb",
    "File system inputs": "fs_inputs",
    "File system outputs": "fs_outputs",
}

def wall_to_seconds(s: str):
    s = s.strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", s):
        return float(s)
    parts = s.split(":")
    try:
        if len(parts) == 2:
            m, sec = int(parts[0]), float(parts[1]); return m*60 + sec
        if len(parts) == 3:
            h, m, sec = int(parts[0]), int(parts[1]), float(parts[2]); return h*3600 + m*60 + sec
    except: pass
    return None

def parse_time_log(path: Path):
    text = path.read_text(errors="ignore")
    out = {}
    for label, key in TIME_KEYS.items():
        # tolerant regex: allow leading spaces, any casing, not anchored to line-start strictly
        m = re.search(rf"{re.escape(label)}\s*:\s*(.+)$", text, flags=re.I | re.M)
        if not m:
            continue
        val = m.group(1).strip().replace(",", ".")
        if key == "wall":
            sec = wall_to_seconds(val)
            if sec is not None:
                out["wall_s"] = sec
        else:
            # strip any non-number except dot and minus
            num = re.sub(r"[^\d.\-]+", "", val)
            try: out[key] = float(num)
            except: pass
    return out

def parse_pidstat(path: Path):
    # pidstat -dur -p <PID> 1 …  average %usr/%system and kB_rd/s, kB_wr/s
    if not path.exists(): return {}
    text = path.read_text(errors="ignore")
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    # find header line that contains both %usr and kB_rd/s
    hdr_idx = next((i for i,l in enumerate(lines) if "%usr" in l and "kB_rd/s" in l), None)
    if hdr_idx is None: 
        return {}
    rows = []
    for ln in lines[hdr_idx+1:]:
        # extract floats; typical order: ... %usr %system ... kB_rd/s kB_wr/s ...
        fs = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", ln)]
        if len(fs) < 6: 
            continue
        pct_usr = fs[0]
        pct_sys = fs[1]
        # try to pick last two as read/write; some versions include kB_ccwr/s before the last
        kb_wr = fs[-1]
        kb_rd = fs[-2]
        rows.append((pct_usr, pct_sys, kb_rd, kb_wr))
    if not rows:
        return {}
    n = len(rows)
    avg = lambda idx: sum(r[idx] for r in rows)/n
    return {
        "pidstat_usr_pct": avg(0),
        "pidstat_sys_pct": avg(1),
        "pidstat_kB_rd_s": avg(2),
        "pidstat_kB_wr_s": avg(3),
    }

def lang_algo_from_base(base: str):
    parts = base.split("_")
    if len(parts) >= 2:
        return parts[0], "_".join(parts[1:])
    return "unknown", base

def main():
    if not LOGDIR.exists():
        print("logs/ not found. Run from project root where logs/ exists.")
        return

    rows = []
    time_logs = sorted(LOGDIR.glob("*.log"))
    if not time_logs:
        print("No *.log files under logs/. Did bench_all.sh run successfully?")
        return

    for p in time_logs:
        base = p.stem  # e.g., python_bubble
        t = parse_time_log(p)
        if not t:
            # Helpful hint when a file can't be parsed
            print(f"[warn] skip (no time fields parsed): {p.name}")
            continue
        lang, algo = lang_algo_from_base(base)
        ps_path = LOGDIR / f"{base}_pidstat.txt"
        ps = parse_pidstat(ps_path)
        rows.append({
            "Language": lang,
            "Algorithm": algo,
            "User(s)": t.get("user_s", ""),
            "Sys(s)": t.get("sys_s", ""),
            "Wall(s)": t.get("wall_s", ""),
            "MaxRSS(KB)": t.get("max_rss_kb", ""),
            "FS Inputs": t.get("fs_inputs", ""),
            "FS Outputs": t.get("fs_outputs", ""),
            "pidstat %usr": ps.get("pidstat_usr_pct", ""),
            "pidstat %sys": ps.get("pidstat_sys_pct", ""),
            "pidstat kB_rd/s": ps.get("pidstat_kB_rd_s", ""),
            "pidstat kB_wr/s": ps.get("pidstat_kB_wr_s", ""),
            "Source(time)": str(p),
            "Source(pidstat)": str(ps_path) if ps_path.exists() else "",
        })

    if not rows:
        print("no logs parsed")
        return

    rows.sort(key=lambda r: (r["Language"], r["Algorithm"]))
    with open("bench_summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print(f"[OK] wrote bench_summary.csv with {len(rows)} rows")

if __name__ == "__main__":
    main()

