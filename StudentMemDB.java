/*
 * Usage:
 *   # Batch mode
 *   javac StudentMemDB.java
 *   java StudentMemDB <input_csv> <output_csv> <column_name> <algo>
 *   <algo> = bubble | insertion
 *
 *   # REPL mode (old behavior)
 *   java StudentMemDB <input_csv> <output_csv>
 */

import java.io.*;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

public class StudentMemDB {

    static class Node {
        String[] row; Node next;
        Node(String[] row) { this.row = row; }
    }

    static class MemDB {
        String[] header; Node head;

        // ---------- load ----------
        private static String[] splitSmart(String line){
            if(line.indexOf('\t')>=0) return line.split("\t",-1);
            return line.split(",",-1);
        }
        public void loadFromCsv(Path csvPath) throws IOException {
            try (BufferedReader br = Files.newBufferedReader(csvPath, StandardCharsets.UTF_8)) {
                String first = br.readLine();
                if (first == null) { header = new String[0]; head = null; return; }
                header = splitSmart(first);
                Node h=null,t=null;
                for(String ln; (ln=br.readLine())!=null; ){
                    Node n = new Node(splitSmart(ln));
                    if(h==null){ h=t=n; } else { t.next=n; t=n; }
                }
                head = h;
            }
        }

        // ---------- recursive export ----------
        private static String joinCsv(String[] arr){
            StringBuilder sb=new StringBuilder();
            for(int i=0;i<arr.length;i++){
                String v = arr[i]==null? "": arr[i];
                boolean q = v.contains(",")||v.contains("\"")||v.contains("\n");
                if(q) sb.append('"').append(v.replace("\"","\"\"")).append('"'); else sb.append(v);
                if(i+1<arr.length) sb.append(',');
            }
            return sb.toString();
        }
        private void exportRecursive(BufferedWriter bw, Node cur) throws IOException{
            if(cur==null) return;
            bw.write(joinCsv(cur.row)); bw.newLine();
            exportRecursive(bw, cur.next);
        }
        public void exportToCsv(Path out) throws IOException{
            try(BufferedWriter bw=Files.newBufferedWriter(out, StandardCharsets.UTF_8)){
                if(header!=null && header.length>0){ bw.write(joinCsv(header)); bw.newLine(); }
                exportRecursive(bw, head);
            }
        }

        // ---------- utilities for sorting ----------
        private int colIndex(String name){
            String key = name.trim().toLowerCase(java.util.Locale.ROOT);
            Map<String,Integer> m = new HashMap<>();
            for (int i = 0; i < header.length; i++) {
                m.put(header[i].trim().toLowerCase(java.util.Locale.ROOT), i);
            }
            Integer idx = m.get(key);
            if (idx == null) throw new IllegalArgumentException("Column not found: " + name);
            return idx;
        }

        private boolean isNumericColumn(int j){
            int total=0,num=0;
            for(Node c=head; c!=null && total<50; c=c.next, total++){
                try{ Double.parseDouble(c.row[j]); num++; }catch(Exception ignored){}
            }
            return num >= Math.max(1,total/2);
        }
        private int cmp(String[] a, String[] b, int j, boolean isnum){
            if(isnum){
                try{ return Double.compare(Double.parseDouble(a[j]), Double.parseDouble(b[j])); }
                catch(Exception e){ return a[j].compareTo(b[j]); }
            }
            return a[j].compareTo(b[j]);
        }

        // ---------- bubble sort (swap payloads) ----------
        public void bubbleSort(String col){
            if(head==null) return;
            int j = colIndex(col); boolean isnum = isNumericColumn(j);
            boolean changed=true;
            while(changed){
                changed=false;
                for(Node c=head; c!=null && c.next!=null; c=c.next){
                    if(cmp(c.row, c.next.row, j, isnum) > 0){
                        String[] tmp=c.row; c.row=c.next.row; c.next.row=tmp;
                        changed=true;
                    }
                }
            }
        }

        // ---------- insertion sort (relink nodes) ----------
        public void insertionSort(String col){
            int j=colIndex(col); boolean isnum=isNumericColumn(j);
            Node dummy=new Node(new String[]{"__DUMMY__"});
            Node cur=head;
            while(cur!=null){
                Node nxt=cur.next;
                Node prev=dummy;
                while(prev.next!=null && cmp(prev.next.row, cur.row, j, isnum) < 0){
                    prev=prev.next;
                }
                cur.next = prev.next;
                prev.next = cur;
                cur = nxt;
            }
            head = dummy.next;
        }

        // size (recursive)
        public int size(){ return sizeRec(head); }
        private int sizeRec(Node n){ return n==null?0:1+sizeRec(n.next); }
    }

    // Watcher (kept for REPL mode)
    static class CsvWatcher implements Runnable {
        private final Path csvPath; private final MemDB db;
        CsvWatcher(Path csvPath, MemDB db){ this.csvPath=csvPath.toAbsolutePath().normalize(); this.db=db; }
        @Override public void run(){
            Path dir = csvPath.getParent();
            try(WatchService ws = FileSystems.getDefault().newWatchService()){
                dir.register(ws, StandardWatchEventKinds.ENTRY_MODIFY, StandardWatchEventKinds.ENTRY_CREATE, StandardWatchEventKinds.ENTRY_DELETE);
                String targetName = csvPath.getFileName().toString();
                while(true){
                    WatchKey key = ws.take(); boolean relevant=false;
                    for(WatchEvent<?> ev: key.pollEvents()){
                        if(ev.kind()==StandardWatchEventKinds.OVERFLOW) continue;
                        Path rel=(Path)ev.context();
                        if(rel!=null && targetName.equals(rel.getFileName().toString())) relevant=true;
                    }
                    if(relevant){
                        try{ Thread.sleep(150); }catch(InterruptedException ignored){}
                        try{ db.loadFromCsv(csvPath); System.out.println("[Watcher] CSV changed → synced. Rows = "+db.size()); }
                        catch(IOException e){ System.err.println("[Watcher] Sync error: "+e.getMessage()); }
                    }
                    if(!key.reset()) break;
                }
            }catch(Exception e){ System.err.println("[Watcher] Error: "+e.getMessage()); }
        }
    }

    public static void main(String[] args) throws Exception {
        // ---- batch mode: load->sort->export ----
        if(args.length >= 4){
            Path in=Paths.get(args[0]), out=Paths.get(args[1]); String col=args[2]; String algo=args[3].toLowerCase();
            MemDB db=new MemDB(); db.loadFromCsv(in);
            if("bubble".equals(algo)) db.bubbleSort(col);
            else if("insertion".equals(algo)) db.insertionSort(col);
            else throw new IllegalArgumentException("algo must be bubble | insertion");
            db.exportToCsv(out);
            System.out.println("[OK] "+algo+" sort by '"+col+"' → "+out.toAbsolutePath());
            return;
        }

        // ---- REPL mode (old behavior) ----
        if(args.length < 2){
            System.out.println("Usage: java StudentMemDB <input_csv> <output_csv> [<column> <algo>]"); return;
        }
        Path in=Paths.get(args[0]).toAbsolutePath(); Path out=Paths.get(args[1]).toAbsolutePath();
        MemDB db=new MemDB(); db.loadFromCsv(in);
        System.out.println("[Init] Loaded rows: "+db.size());
        Thread watcher=new Thread(new CsvWatcher(in, db),"csv-watcher"); watcher.setDaemon(true); watcher.start();
        System.out.println("Commands: rows | export | quit | sort <bubble|insertion> <column>");
        try(BufferedReader stdin=new BufferedReader(new InputStreamReader(System.in))){
            String line;
            while((line=stdin.readLine())!=null){
                line=line.trim().toLowerCase();
                if(line.equals("rows")) System.out.println("Rows in memory: "+db.size());
                else if(line.startsWith("sort ")){
                    String[] p=line.split("\\s+",3); if(p.length==3){
                        if(p[1].equals("bubble")) db.bubbleSort(p[2]); else db.insertionSort(p[2]);
                        System.out.println("Sorted by '"+p[2]+"' using "+p[1]+".");
                    } else System.out.println("Usage: sort <bubble|insertion> <column>");
                }
                else if(line.equals("export")) { db.exportToCsv(out); System.out.println("Exported to: "+out); }
                else if(line.equals("quit")) break;
                else if(!line.isEmpty()) System.out.println("Try: rows | export | quit | sort <bubble|insertion> <column>");
            }
        }
    }
}

