"""A 24-project learning journey. All projects are fictional work by the companion."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Project:
    title: str
    chapter: str
    pitch: str
    target: int
    reward: int
    stages: tuple[str, str, str, str]


PROJECTS = (
    Project("tiny CLI", "Small useful things", "One command. One problem solved.", 240, 25,
            ("Parse the first argument", "Write a useful --help", "Handle bad input", "Ship the first binary")),
    Project("task list", "Small useful things", "Keep tomorrow out of your head.", 360, 35,
            ("Add and complete tasks", "Save tasks to disk", "Filter what matters", "Test a fresh restart")),
    Project("log lens", "Small useful things", "Find the signal in noisy logs.", 480, 45,
            ("Read a stream of lines", "Highlight errors", "Add search and filters", "Follow a growing file")),
    Project("pocket notes", "Small useful things", "A home for ideas before they vanish.", 640, 60,
            ("Create a plain-text note", "Link related thoughts", "Search by a phrase", "Make a backup export")),
    Project("focus timer", "Everyday companions", "Small sessions. Room to breathe.", 800, 70,
            ("Count down a session", "Pause without losing time", "Offer a gentle break", "Remember daily sessions")),
    Project("markdown garden", "Everyday companions", "Turn loose notes into a little site.", 960, 85,
            ("Parse headings and links", "Build a page template", "Connect the navigation", "Publish a tiny garden")),
    Project("dotfile keeper", "Everyday companions", "Feel at home on a fresh machine.", 1120, 100,
            ("Discover config files", "Preview the changes", "Back up before linking", "Test a clean restore")),
    Project("terminal quest", "Everyday companions", "A tiny adventure in eighty columns.", 1280, 115,
            ("Draw the first dungeon", "Let the hero explore", "Add treasure and danger", "Balance the final room")),
    Project("editor toolkit", "Make your own tools", "One shortcut that makes work nicer.", 1440, 130,
            ("Register a custom command", "Open a floating panel", "Add useful key mappings", "Write the help page")),
    Project("fuzzy finder", "Make your own tools", "The right file, a few letters away.", 1680, 150,
            ("Walk the project tree", "Score fuzzy matches", "Preview the selection", "Keep large searches fast")),
    Project("syntax painter", "Make your own tools", "Give the code a little color.", 1920, 175,
            ("Tokenize a source file", "Color strings and names", "Recover from broken code", "Build a readable theme")),
    Project("tiny LSP", "Make your own tools", "Make the editor understand a little.", 2240, 200,
            ("Speak JSON-RPC", "Track open documents", "Find symbol definitions", "Send helpful diagnostics")),
    Project("cozy API", "Things that talk", "A small service with clear promises.", 2560, 230,
            ("Define the first route", "Validate incoming data", "Add pagination", "Document the contract")),
    Project("webhook relay", "Things that talk", "Deliver the message, even after a hiccup.", 2880, 260,
            ("Accept signed events", "Queue each delivery", "Retry with backoff", "Reject duplicate events")),
    Project("chat server", "Things that talk", "A room for a few good conversations.", 3200, 290,
            ("Accept a connection", "Broadcast to a room", "Restore recent messages", "Handle a reconnect")),
    Project("sync engine", "Things that talk", "Keep two notebooks on the same page.", 3600, 330,
            ("Track local changes", "Exchange small deltas", "Explain merge conflicts", "Survive an offline day")),
    Project("job queue", "Keep it running", "Quiet workers for the heavy lifting.", 4000, 370,
            ("Enqueue the first job", "Lease work to a runner", "Retry failed attempts", "Drain workers gracefully")),
    Project("search index", "Keep it running", "Make a library of notes searchable.", 4480, 420,
            ("Split documents into terms", "Build an inverted index", "Rank useful matches", "Update without rebuilding")),
    Project("metrics board", "Keep it running", "See a problem before it grows.", 4960, 470,
            ("Collect counters and gauges", "Store time buckets", "Draw useful charts", "Add a quiet alert")),
    Project("deploy pilot", "Keep it running", "A release should be a calm moment.", 5600, 530,
            ("Build a repeatable artifact", "Run the release checks", "Roll out a small canary", "Practice a rollback")),
    Project("bytecode VM", "Under the hood", "A tiny machine made out of code.", 6400, 610,
            ("Define a few opcodes", "Build the execution loop", "Add a call stack", "Trace a running program")),
    Project("little language", "Under the hood", "Teach a computer a new vocabulary.", 7200, 690,
            ("Write a lexer", "Parse an expression tree", "Resolve names and types", "Compile the first program")),
    Project("mini database", "Under the hood", "Give data a reliable place to live.", 8000, 780,
            ("Lay out pages on disk", "Index keys with a tree", "Write ahead of changes", "Recover after a crash")),
    Project("pixel engine", "Under the hood", "Build a world for the next little coder.", 9600, 950,
            ("Draw a sprite atlas", "Animate a tiny character", "Build a room editor", "Ship a playable little world")),
)


@dataclass(frozen=True)
class LongGoal:
    title: str
    target: int
    pitch: str
    stages: tuple[str, ...]


LONG_GOALS = (
    LongGoal("your own OS", 5_000_000, "From the first boot to a system you can actually use.", (
        "Boot in an emulator", "Bring up serial output", "Map virtual memory", "Handle CPU interrupts",
        "Schedule kernel threads", "Load user programs", "Design the syscall ABI", "Mount a filesystem",
        "Write reliable disk drivers", "Build a networking stack", "Isolate user processes", "Create userspace tools",
        "Bring up multiple CPU cores", "Trace resource leaks", "Recover from real failures", "Release a documented OS",
    )),
    LongGoal("native compiler", 1_200_000, "A language toolchain that can build its own compiler.", (
        "Specify language semantics", "Build a recoverable parser", "Resolve names and modules", "Check types and lifetimes",
        "Lower to an intermediate form", "Generate machine code", "Build the runtime library", "Make errors understandable",
        "Add safe optimizations", "Compile the compiler itself", "Build a package ecosystem", "Publish a stable toolchain",
    )),
    LongGoal("browser engine", 3_000_000, "From bytes on a socket to a usable window onto the web.", (
        "Fetch the first document", "Parse streaming HTML", "Build a DOM tree", "Parse stylesheets",
        "Resolve the CSS cascade", "Lay out block elements", "Shape and wrap text", "Paint a display list",
        "Decode image formats", "Run a scripting runtime", "Connect DOM and scripts", "Implement input and forms",
        "Isolate untrusted pages", "Build accessibility trees", "Run compatibility suites", "Ship a usable browser",
    )),
    LongGoal("distributed database", 2_000_000, "A database that remains correct when machines disagree.", (
        "Write a storage engine", "Make transactions durable", "Build indexes and a planner", "Define consistency guarantees",
        "Implement consensus", "Replicate the log", "Recover a failed leader", "Split and move partitions",
        "Test network partitions", "Verify backup and restore", "Run mixed-load benchmarks", "Document operational limits",
    )),
    LongGoal("your own hypervisor", 2_500_000, "Boot guest systems and give each one a reliable machine.", (
        "Map CPU virtualization", "Enter the first guest", "Handle VM exits", "Virtualize memory mappings",
        "Route interrupts safely", "Emulate basic devices", "Boot a real guest kernel", "Schedule virtual CPUs",
        "Isolate guest DMA", "Implement snapshots", "Test hostile guest behavior", "Run long stability trials",
    )),
    LongGoal("3D game engine", 1_500_000, "Build the tools, renderer and runtime for a complete small game.", (
        "Open a graphics context", "Load meshes and materials", "Build the scene graph", "Light the first environment",
        "Animate characters", "Add collision and physics", "Stream world assets", "Create an in-engine editor",
        "Build scripting tools", "Profile CPU and GPU work", "Make a complete demo game", "Ship an engine release",
    )),
    LongGoal("deep research", 500_000, "Turn a difficult question into a reproducible, defensible result.", (
        "Define the research question", "Map prior work", "Keep an annotated bibliography", "List competing hypotheses",
        "Choose a falsifiable method", "Collect a documented dataset", "Reproduce a strong baseline", "Run the first experiment",
        "Study failures and confounders", "Repeat with independent checks", "Write methods and limitations", "Publish a reproducible report",
    )),
    LongGoal("research programme", 2_000_000, "Several linked studies, a shared evidence base, and a final synthesis.", (
        "Choose a long-term question", "Map the entire field", "Define an evidence standard", "Design the first pilot",
        "Build reusable instruments", "Run study one", "Audit the first results", "Revise the hypotheses",
        "Design a harder replication", "Run study two", "Compare contradictory findings", "Seek outside criticism",
        "Run the decisive experiment", "Release data and methods", "Write the full synthesis", "Defend the final conclusions",
    )),
)
