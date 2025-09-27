# Usage:
#   # Batch mode
#   julia student_memdb.jl <input_csv> <output_csv> <column_name> <algo>
#   <algo> = bubble | insertion
#
#   # REPL mode (old behavior)
#   julia student_memdb.jl <input_csv> <output_csv>

############################
# Data structures
############################

mutable struct Node
    row::Vector{String}
    next::Union{Node,Nothing}
end

mutable struct MemDB
    header::Vector{String}
    head::Union{Node,Nothing}
end
MemDB() = MemDB(String[], nothing)

############################
# CSV helpers
############################

split_smart(line::AbstractString)::Vector{String} =
    occursin('\t', line) ? split(String(line), '\t'; keepempty=true) :
                           split(String(line), ','; keepempty=true)

function join_csv(row::Vector{String})::String
    parts = String[]
    for v in row
        need = occursin(',', v) || occursin('"', v) || occursin('\n', v)
        push!(parts, need ? "\"" * replace(v, "\"" => "\"\"") * "\"" : v)
    end
    return join(parts, ",")
end

############################
# Build / Export (recursive)
############################

function build_recursive(rows::Vector{Vector{String}}, i::Int)::Union{Node,Nothing}
    i > length(rows) && return nothing
    n = Node(rows[i], nothing)
    n.next = build_recursive(rows, i + 1)
    return n
end

function export_recursive(io::IO, cur::Union{Node,Nothing})
    cur === nothing && return
    println(io, join_csv(cur.row))
    export_recursive(io, cur.next)
end

function load_from_csv!(db::MemDB, path::AbstractString)
    open(String(path), "r") do io
        if eof(io)
            db.header = String[]; db.head = nothing; return
        end
        first = readline(io; keep=true)
        db.header = split_smart(chomp(first))
        rows = Vector{Vector{String}}()
        for line in eachline(io)
            push!(rows, split_smart(chomp(line)))
        end
        db.head = build_recursive(rows, 1)
    end
end

function export_to_csv(db::MemDB, outpath::AbstractString)
    open(String(outpath), "w") do io
        !isempty(db.header) && println(io, join_csv(db.header))
        export_recursive(io, db.head)
    end
end

size_recursive(cur::Union{Node,Nothing})::Int =
    cur === nothing ? 0 : 1 + size_recursive(cur.next)

############################
# Sorting utilities
############################

function col_index_and_type(db::MemDB, name::AbstractString)
    lname = lowercase(strip(String(name)))
    m = Dict{String,Int}((lowercase(strip(h)), i) for (i,h) in enumerate(db.header))
    haskey(m, lname) || error("Column not found: $(String(name))")
    j = m[lname]
    # heuristic: sample up to 50 rows to guess numeric vs string
    cur = db.head; total = 0; numeric = 0
    while cur !== nothing && total < 50
        try
            parse(Float64, cur.row[j]); numeric += 1
        catch
        end
        total += 1
        cur = cur.next
    end
    return j, (numeric >= max(1, fld(total, 2)))
end

function less_rows(a::Vector{String}, b::Vector{String}, j::Int, isnum::Bool)::Bool
    if isnum
        try
            return parse(Float64, a[j]) < parse(Float64, b[j])
        catch
            return a[j] < b[j]
        end
    else
        return a[j] < b[j]
    end
end

############################
# Bubble sort (payload swap)
############################

function bubble_sort!(db::MemDB, col::AbstractString)
    db.head === nothing && return
    j, isnum = col_index_and_type(db, col)
    changed = true
    while changed
        changed = false
        cur = db.head
        while cur !== nothing && cur.next !== nothing
            if less_rows(cur.next.row, cur.row, j, isnum)
                cur.row, cur.next.row = cur.next.row, cur.row
                changed = true
            end
            cur = cur.next
        end
    end
end

############################
# Insertion sort (relink)
############################

function insertion_sort!(db::MemDB, col::AbstractString)
    j, isnum = col_index_and_type(db, col)
    dummy = Node(["__DUMMY__"], nothing)
    cur = db.head
    while cur !== nothing
        nxt = cur.next
        prev = dummy
        while prev.next !== nothing && less_rows(prev.next.row, cur.row, j, isnum)
            prev = prev.next
        end
        cur.next = prev.next
        prev.next = cur
        cur = nxt
    end
    db.head = dummy.next
end

############################
# Optional watcher (REPL)
############################

function watch_and_sync!(db::MemDB, path::AbstractString; interval::Float64=1.0)
    last_mtime = stat(String(path)).mtime
    println("[Watcher] Polling changes each $(interval)s ...")
    while true
        sleep(interval)
        cur_mtime = stat(String(path)).mtime
        if cur_mtime != last_mtime
            last_mtime = cur_mtime
            try
                load_from_csv!(db, path)
                println("[Watcher] CSV changed -> synced. Rows = $(size_recursive(db.head))")
            catch e
                @warn "[Watcher] Sync error" exception = e
            end
        end
    end
end

############################
# Main (batch + REPL)
############################

function main()
    # Batch mode: <in> <out> <column> <algo>
    if length(ARGS) >= 4
        inpath, outpath, col, algo = ARGS[1], ARGS[2], ARGS[3], lowercase(ARGS[4])
        db = MemDB(); load_from_csv!(db, inpath)
        if     algo == "bubble"
            bubble_sort!(db, col)
        elseif algo == "insertion"
            insertion_sort!(db, col)
        else
            error("algo must be bubble | insertion")
        end
        export_to_csv(db, outpath)
        println("[OK] $algo sort by '$(String(col))' → $(String(outpath))")
        return
    end

    # REPL mode: <in> <out>
    if length(ARGS) < 2
        println("Usage: julia student_memdb.jl <input_csv> <output_csv> [<column> <algo>]"); return
    end
    inpath, outpath = abspath(ARGS[1]), abspath(ARGS[2])
    db = MemDB(); load_from_csv!(db, inpath)
    println("[Init] Loaded rows: ", size_recursive(db.head))
    @async watch_and_sync!(db, inpath; interval = 1.0)
    println("Commands: rows | export | quit | sort <bubble|insertion> <column>")
    while true
        print("> "); flush(stdout)
        line = try readline(stdin) catch; break; end
        cmd = strip(line)
        if lowercase(cmd) == "rows"
            println("Rows in memory: ", size_recursive(db.head))
        elseif startswith(lowercase(cmd), "sort ")
            parts = split(cmd)
            if length(parts) == 3
                algo = lowercase(parts[2])
                col  = parts[3]                     # keep user text
                algo == "bubble" ? bubble_sort!(db, col) : insertion_sort!(db, col)
                println("Sorted by '$(String(col))' using $algo.")
            else
                println("Usage: sort <bubble|insertion> <column>")
            end
        elseif lowercase(cmd) == "export"
            export_to_csv(db, outpath); println("Exported to: ", outpath)
        elseif lowercase(cmd) == "quit"
            break
        elseif !isempty(cmd)
            println("Try: rows | export | quit | sort <bubble|insertion> <column>")
        end
    end
end

main()

